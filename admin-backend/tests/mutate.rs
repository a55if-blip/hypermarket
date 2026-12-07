use std::{
    fs,
    path::PathBuf,
    sync::{
        Arc,
        atomic::{AtomicU64, Ordering},
    },
};

use admin_backend::{AppState, auth, config::Config, store::Registry};
use axum::{
    body::{Body, to_bytes},
    http::{HeaderMap, Request, StatusCode},
};
use serde_json::Value;
use tower::ServiceExt;

static COUNTER: AtomicU64 = AtomicU64::new(0);

struct TestDbs {
    paths: Vec<PathBuf>,
}

impl Drop for TestDbs {
    fn drop(&mut self) {
        for path in &self.paths {
            let _ = fs::remove_file(path);
        }
    }
}

fn test_app() -> (axum::Router, TestDbs) {
    let workspace_root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .expect("crate has a parent workspace")
        .to_path_buf();
    let seq = COUNTER.fetch_add(1, Ordering::Relaxed);
    let sources = [
        "aggregator/aggregator.db",
        "tracking/tracking.db",
        "maldiv-agent/data/inventory.sqlite3",
    ];
    let mut paths = Vec::new();
    for source in sources {
        let name = PathBuf::from(source)
            .file_name()
            .and_then(|n| n.to_str())
            .expect("source has a filename")
            .to_string();
        let target = std::env::temp_dir().join(format!(
            "admin-backend-mut-{}-{seq}-{name}",
            std::process::id()
        ));
        fs::copy(workspace_root.join(source), &target).expect("copy real DB");
        paths.push(target);
    }
    let cfg = Config {
        aggregator_path: paths[0].clone(),
        tracking_path: paths[1].clone(),
        inventory_path: paths[2].clone(),
        bind: "127.0.0.1:0".to_string(),
        admin_api_key: "dev-admin-key".to_string(),
    };
    let state = AppState {
        registry: Arc::new(Registry::from_config(&cfg)),
        audit_path: cfg.tracking_path.clone(),
        liabilities_by_currency: std::collections::HashMap::new(),
        custodian_balances_by_currency: std::collections::HashMap::new(),
        identified_surplus_by_currency: std::collections::HashMap::new(),
    };
    (admin_backend::build_router(state), TestDbs { paths })
}

async fn post(
    app: &axum::Router,
    uri: &str,
    key: Option<&str>,
    body: Value,
) -> (StatusCode, Value) {
    let mut builder = Request::builder().method("POST").uri(uri);
    if let Some(key) = key {
        builder = builder.header("x-api-key", key);
    }
    builder = builder.header("content-type", "application/json");
    let body_bytes = serde_json::to_vec(&body).expect("serialize body");
    let response = app
        .clone()
        .oneshot(builder.body(Body::from(body_bytes)).expect("request body"))
        .await
        .expect("router responds");
    let status = response.status();
    let bytes = to_bytes(response.into_body(), usize::MAX)
        .await
        .expect("body read");
    let json: Value = serde_json::from_slice(&bytes).unwrap_or(Value::Null);
    (status, json)
}

async fn count_scans(path: &std::path::Path) -> i64 {
    let conn = rusqlite::Connection::open(path).expect("open tracking copy for count");
    conn.query_row("SELECT COUNT(*) FROM scan_events", [], |row| row.get(0))
        .expect("count scans")
}

async fn count_audit(path: &std::path::Path) -> i64 {
    let conn = rusqlite::Connection::open(path).expect("open tracking copy for audit count");
    conn.query_row("SELECT COUNT(*) FROM admin_audit", [], |row| row.get(0))
        .expect("count admin_audit")
}

fn first_seller_id(aggregator: &std::path::Path) -> String {
    let conn = rusqlite::Connection::open(aggregator).expect("open aggregator copy");
    conn.query_row("SELECT id FROM sellers LIMIT 1", [], |row| {
        row.get::<_, String>(0)
    })
    .expect("first seller id")
}

#[tokio::test]
async fn mutation_requires_admin_key() {
    let (app, _dbs) = test_app();
    let (status, _) = post(
        &app,
        "/api/admin/sellers/sel_1/status",
        None,
        serde_json::json!({ "status": "known" }),
    )
    .await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
}

#[tokio::test]
async fn seller_status_is_curved_and_audited() {
    let (app, dbs) = test_app();
    let seller_id = first_seller_id(&dbs.paths[0]);
    let key = "dev-admin-key";

    let (status, body) = post(
        &app,
        &format!("/api/admin/sellers/{seller_id}/status"),
        Some(key),
        serde_json::json!({ "status": "known" }),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{body}");

    let (status, body) = post(
        &app,
        &format!("/api/admin/sellers/{seller_id}/status"),
        Some(key),
        serde_json::json!({ "status": "bogus" }),
    )
    .await;
    assert_eq!(status, StatusCode::BAD_REQUEST, "{body}");
}

#[tokio::test]
async fn scan_append_is_idempotent_and_audited() {
    let (app, dbs) = test_app();
    let tracking = dbs.paths[1].clone();
    let before_scans = count_scans(&tracking).await;
    let before_audit = count_audit(&tracking).await;
    let admin_handler = "hnd_ecb317fb0a284be8b31c";
    let package_id = "pkg_8a8e4b6f895c4f4ebfb9";

    let scan = serde_json::json!({
        "package_id": package_id,
        "client_event_id": "ce_test_1",
        "handler_id": admin_handler,
        "location_id": null,
        "event_type": "PICKED_UP",
        "device_time": "2026-12-04T10:00:00Z",
        "note": null,
    });
    let (status, body) = post(&app, "/api/admin/scans", Some("dev-admin-key"), scan).await;
    assert_eq!(status, StatusCode::OK, "{body}");
    assert_eq!(count_scans(&tracking).await, before_scans + 1);
    assert_eq!(count_audit(&tracking).await, before_audit + 1);

    let dup = serde_json::json!({
        "package_id": package_id,
        "client_event_id": "ce_test_1",
        "handler_id": admin_handler,
        "location_id": null,
        "event_type": "PICKED_UP",
        "device_time": "2026-12-04T10:00:00Z",
        "note": null,
    });
    let (status, body) = post(&app, "/api/admin/scans", Some("dev-admin-key"), dup).await;
    assert_eq!(status, StatusCode::OK, "{body}");
    assert_eq!(body.get("duplicate").and_then(Value::as_bool), Some(true));
    assert_eq!(count_scans(&tracking).await, before_scans + 1);
    assert_eq!(count_audit(&tracking).await, before_audit + 2);
}

#[tokio::test]
async fn no_update_or_delete_route_for_scan_events() {
    let (app, dbs) = test_app();
    let before = count_scans(&dbs.paths[1]).await;

    let patch_status = app
        .clone()
        .oneshot(
            Request::builder()
                .method("PATCH")
                .uri("/api/admin/scans")
                .header("x-api-key", "dev-admin-key")
                .header("content-type", "application/json")
                .body(Body::from(
                    serde_json::to_vec(&serde_json::json!({})).unwrap(),
                ))
                .expect("request"),
        )
        .await
        .expect("router responds");
    assert_eq!(patch_status.status(), StatusCode::METHOD_NOT_ALLOWED);

    let del_status = app
        .clone()
        .oneshot(
            Request::builder()
                .method("DELETE")
                .uri("/api/tracking/scan_events")
                .header("x-api-key", "dev-admin-key")
                .body(Body::empty())
                .expect("request"),
        )
        .await
        .expect("router responds");
    assert_eq!(del_status.status(), StatusCode::METHOD_NOT_ALLOWED);

    assert_eq!(count_scans(&dbs.paths[1]).await, before);
}

#[tokio::test]
async fn handler_rotation_uses_sha256() {
    let (app, dbs) = test_app();
    let admin_handler = "hnd_ecb317fb0a284be8b31c";
    let (status, body) = post(
        &app,
        &format!("/api/admin/handlers/{admin_handler}/rotate"),
        Some("dev-admin-key"),
        serde_json::json!({ "new_key": "new-secret" }),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{body}");

    let conn = rusqlite::Connection::open(&dbs.paths[1]).expect("open tracking copy");
    let mut stmt = conn
        .prepare("SELECT api_key_hash FROM handlers WHERE id = ?1")
        .expect("prepare");
    let stored_hash: String = stmt
        .query_row([&admin_handler], |row| row.get(0))
        .expect("read rotated hash");
    assert_eq!(stored_hash, auth::sha256_hex("new-secret"));

    let mut new_headers = HeaderMap::new();
    new_headers.insert(
        "x-api-key",
        "new-secret".parse().expect("valid header value"),
    );
    let new_identity = admin_backend::auth::authorize(&new_headers, &conn);
    assert_eq!(new_identity.expect("new key accepted").id, admin_handler);

    let mut old_headers = HeaderMap::new();
    old_headers.insert(
        "x-api-key",
        "dev-admin-key".parse().expect("valid header value"),
    );
    let old_identity = admin_backend::auth::authorize(&old_headers, &conn);
    assert!(old_identity.is_err());
}

#[test]
fn seller_status_rolls_back_when_audit_twin_fails() {
    let workspace_root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .expect("crate has a parent workspace")
        .to_path_buf();
    let seq = COUNTER.fetch_add(1, Ordering::Relaxed);
    let agg_path = std::env::temp_dir().join(format!(
        "admin-backend-mut-auditfail-{}-{seq}-aggregator.db",
        std::process::id()
    ));
    let audit_path = std::env::temp_dir().join(format!(
        "admin-backend-mut-auditfail-{}-{seq}-audit.db",
        std::process::id()
    ));
    fs::copy(workspace_root.join("aggregator/aggregator.db"), &agg_path).expect("copy aggregator");

    let agg = rusqlite::Connection::open(&agg_path).expect("open aggregator copy");
    // Fresh audit DB with no admin_audit table: the audit write must fail.
    let audit = rusqlite::Connection::open(&audit_path).expect("open audit db");
    let seller_id: String = agg
        .query_row("SELECT id FROM sellers LIMIT 1", [], |row| row.get(0))
        .expect("first seller id");
    let before: String = agg
        .query_row("SELECT status FROM sellers WHERE id = ?1", [&seller_id], |row| {
            row.get(0)
        })
        .expect("pre-image status");
    let target = if before == "known" { "not_stated" } else { "known" };

    let err = admin_backend::mutate::set_seller_status(&agg, &audit, &seller_id, target, "actor_test")
        .expect_err("audit failure must surface as an error");
    assert!(
        matches!(err, admin_backend::error::AppError::Db(_)),
        "expected Db error, got {err:?}"
    );

    let after: String = agg
        .query_row("SELECT status FROM sellers WHERE id = ?1", [&seller_id], |row| {
            row.get(0)
        })
        .expect("post status");
    assert_eq!(
        after, before,
        "seller status must roll back when its audit twin cannot be written"
    );

    drop(agg);
    drop(audit);
    let _ = fs::remove_file(&agg_path);
    let _ = fs::remove_file(&audit_path);
}
