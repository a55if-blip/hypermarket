use std::{
    fs,
    path::PathBuf,
    sync::{
        Arc,
        atomic::{AtomicU64, Ordering},
    },
};

use admin_backend::{AppState, config::Config, store::Registry};
use axum::{
    body::{Body, to_bytes},
    http::{Request, StatusCode},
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
            "admin-backend-reg-{}-{seq}-{name}",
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

async fn send_json(
    app: &axum::Router,
    method: &str,
    uri: &str,
    key: Option<&str>,
    body: Option<Value>,
) -> (StatusCode, Value) {
    let mut builder = Request::builder().method(method).uri(uri);
    if let Some(key) = key {
        builder = builder.header("x-api-key", key);
    }
    let req = if let Some(b) = body {
        builder = builder.header("content-type", "application/json");
        builder
            .body(Body::from(serde_json::to_vec(&b).expect("serialize")))
            .expect("req")
    } else {
        builder.body(Body::empty()).expect("req")
    };
    let response = app.clone().oneshot(req).await.expect("response");
    let status = response.status();
    let bytes = to_bytes(response.into_body(), usize::MAX)
        .await
        .expect("bytes");
    let json: Value = serde_json::from_slice(&bytes).unwrap_or(Value::Null);
    (status, json)
}

#[tokio::test]
async fn logistics_registry_requires_admin_key_for_mutations() {
    let (app, _dbs) = test_app();
    let (status, _) = send_json(
        &app,
        "POST",
        "/api/admin/godowns",
        None,
        Some(serde_json::json!({
            "id": "gd_male_1",
            "name": "Male North Hub",
            "atoll_code": "Greater_Male",
            "island": "Male",
            "capacity_units": 500
        })),
    )
    .await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
}

#[tokio::test]
async fn godown_and_shipping_line_registration_is_audited_and_readable() {
    let (app, dbs) = test_app();
    let key = "dev-admin-key";

    let (status, body) = send_json(
        &app,
        "POST",
        "/api/admin/godowns",
        Some(key),
        Some(serde_json::json!({
            "id": "gd_male_1",
            "name": "Male North Hub",
            "atoll_code": "Greater_Male",
            "island": "Male",
            "capacity_units": 500
        })),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{body}");

    let (status, body) = send_json(
        &app,
        "POST",
        "/api/admin/shipping-lines",
        Some(key),
        Some(serde_json::json!({
            "id": "sl_k_ferry",
            "name": "Kaafu Cargo Line",
            "mode": "cargo_boat",
            "route_corridor": "Male-Maafushi-Gulhi"
        })),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{body}");

    let (bad_status, _) = send_json(
        &app,
        "POST",
        "/api/admin/shipping-lines",
        Some(key),
        Some(serde_json::json!({
            "id": "sl_bad",
            "name": "Bad Line",
            "mode": "teleport",
            "route_corridor": "X"
        })),
    )
    .await;
    assert_eq!(bad_status, StatusCode::BAD_REQUEST);

    let (list_status, list_body) =
        send_json(&app, "GET", "/api/admin/godowns", Some(key), None).await;
    assert_eq!(list_status, StatusCode::OK);
    assert_eq!(list_body["godowns"].as_array().map(Vec::len), Some(1));
    assert_eq!(
        list_body["shipping_lines"].as_array().map(Vec::len),
        Some(1)
    );

    let conn = rusqlite::Connection::open(&dbs.paths[1]).expect("open tracking db");
    let audit_count: i64 = conn
        .query_row(
            "SELECT COUNT(*) FROM admin_audit WHERE action IN ('register_godown', 'register_shipping_line')",
            [],
            |r| r.get(0),
        )
        .expect("audit count");
    assert_eq!(audit_count, 3);
}

#[test]
fn godown_registration_rolls_back_when_audit_write_fails() {
    let workspace_root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .expect("crate has a parent workspace")
        .to_path_buf();
    let seq = COUNTER.fetch_add(1, Ordering::Relaxed);
    let tracking_path = std::env::temp_dir().join(format!(
        "admin-backend-reg-auditfail-{}-{seq}-tracking.db",
        std::process::id()
    ));
    fs::copy(workspace_root.join("tracking/tracking.db"), &tracking_path)
        .expect("copy tracking db");

    let conn = rusqlite::Connection::open(&tracking_path).expect("open tracking copy");
    // Remove the audit table so the audit twin write must fail inside the transaction.
    conn.execute("DROP TABLE IF EXISTS admin_audit", [])
        .expect("drop admin_audit");
    admin_backend::registry::ensure_logistics_registry_tables(&conn)
        .expect("ensure registry tables");

    let req = admin_backend::registry::RegisterGodownRequest {
        id: "gd_rollback_test".to_string(),
        name: "Rollback Hub".to_string(),
        atoll_code: "Vaavu".to_string(),
        island: "Felidhoo".to_string(),
        capacity_units: Some(10),
    };
    let err = admin_backend::registry::register_godown(&conn, &req, "actor_test")
        .expect_err("audit failure must surface as an error");
    assert!(
        matches!(err, admin_backend::error::AppError::Db(_)),
        "expected Db error, got {err:?}"
    );

    let count: i64 = conn
        .query_row(
            "SELECT COUNT(*) FROM godowns WHERE id = 'gd_rollback_test'",
            [],
            |r| r.get(0),
        )
        .expect("godown count");
    assert_eq!(
        count, 0,
        "godown row must roll back when its audit twin cannot be written"
    );

    drop(conn);
    let _ = fs::remove_file(&tracking_path);
}
