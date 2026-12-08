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
use hex::encode as hex_encode;
use serde_json::Value;
use sha2::{Digest, Sha256};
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

const MAKER_KEY: &str = "dev-admin-key";
const CHECKER_KEY: &str = "dev-checker-key";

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
            "admin-backend-escrowapi-{}-{seq}-{name}",
            std::process::id()
        ));
        fs::copy(workspace_root.join(source), &target).expect("copy real DB");
        paths.push(target);
    }
    // Second active handler so maker-checker (A8) can be exercised.
    let digest = hex_encode(Sha256::digest(CHECKER_KEY.as_bytes()));
    let conn = rusqlite::Connection::open(&paths[1]).expect("open tracking copy");
    conn.execute(
        "INSERT OR IGNORE INTO handlers (id, name, role, api_key_hash, active, created_at)
         VALUES ('hnd_api_checker', 'api-checker', 'admin', ?1, 1, '2026-12-07T00:00:00+00:00')",
        [&digest],
    )
    .expect("seed checker handler");
    drop(conn);

    let cfg = Config {
        aggregator_path: paths[0].clone(),
        tracking_path: paths[1].clone(),
        inventory_path: paths[2].clone(),
        bind: "127.0.0.1:0".to_string(),
        admin_api_key: MAKER_KEY.to_string(),
    };
    let state = AppState {
        registry: Arc::new(Registry::from_config(&cfg)),
        audit_path: cfg.tracking_path.clone(),
        liabilities_by_currency: std::collections::HashMap::new(),
        custodian_balances_by_currency: std::collections::HashMap::new(),
        identified_surplus_by_currency: std::collections::HashMap::new(),
    };
    let dbs = TestDbs { paths };
    (admin_backend::build_router(state), dbs)
}

async fn send(
    app: &axum::Router,
    method: &str,
    uri: &str,
    key: Option<&str>,
    body: Option<Value>,
) -> (StatusCode, Value) {
    let mut headers: Vec<(&str, &str)> = Vec::new();
    if let Some(key) = key {
        headers.push(("x-api-key", key));
    }
    send_headers(app, method, uri, &headers, body).await
}

async fn send_headers(
    app: &axum::Router,
    method: &str,
    uri: &str,
    headers: &[(&str, &str)],
    body: Option<Value>,
) -> (StatusCode, Value) {
    let mut builder = Request::builder().method(method).uri(uri);
    for (name, value) in headers {
        builder = builder.header(*name, *value);
    }
    let payload = body.unwrap_or(Value::Null);
    builder = builder.header("content-type", "application/json");
    let body_bytes = serde_json::to_vec(&payload).expect("serialize body");
    let response = app
        .clone()
        .oneshot(builder.body(Body::from(body_bytes)).expect("request"))
        .await
        .expect("router responds");
    let status = response.status();
    let bytes = to_bytes(response.into_body(), usize::MAX)
        .await
        .expect("body read");
    let json: Value = serde_json::from_slice(&bytes).unwrap_or(Value::Null);
    (status, json)
}

async fn new_obligation(app: &axum::Router, package: &str) -> String {
    let (status, body) = send(
        app,
        "POST",
        "/api/escrow/obligations",
        Some(MAKER_KEY),
        Some(serde_json::json!({
            "package_id": package,
            "amount_minor": 100000,
            "currency": "MVR"
        })),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "body: {body}");
    body["obligation"]["id"].as_str().expect("obligation id").to_string()
}

async fn transition(app: &axum::Router, id: &str, key: &str, to: &str) -> (StatusCode, Value) {
    let uri = format!("/api/escrow/obligations/{id}/transition");
    send(
        app,
        "POST",
        &uri,
        Some(key),
        Some(serde_json::json!({ "status": to })),
    )
    .await
}

#[tokio::test]
async fn delivered_scan_leaves_obligation_pending_acceptance() {
    let (app, dbs) = test_app();
    // scan_events has a FK to packages — use a real package from the copy.
    let conn = rusqlite::Connection::open(&dbs.paths[1]).expect("open copy");
    let package_id: String = conn
        .query_row("SELECT id FROM packages LIMIT 1", [], |row| row.get(0))
        .expect("packages fixture present");
    drop(conn);
    let id = new_obligation(&app, &package_id).await;

    // Physical delivery arrives — it must NOT release the obligation (A7).
    let (status, body) = send(
        &app,
        "POST",
        "/api/admin/scans",
        Some(MAKER_KEY),
        Some(serde_json::json!({
            "package_id": package_id,
            "client_event_id": "a7-delivered-1",
            "handler_id": "hnd_ecb317fb0a284be8b31c",
            "event_type": "DELIVERED",
            "device_time": "2026-12-07T00:00:00+00:00"
        })),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "scan body: {body}");

    let (status, body) = send(
        &app,
        "GET",
        &format!("/api/escrow/obligations/{id}"),
        Some(MAKER_KEY),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK, "body: {body}");
    assert_eq!(
        body["obligation"]["status"], "pending_acceptance",
        "A7: DELIVERED must leave the obligation pending, not released: {body}"
    );
}

#[tokio::test]
async fn single_actor_release_is_rejected() {
    let (app, _dbs) = test_app();
    let id = new_obligation(&app, "pkg_a8").await;

    let (status, _) = transition(&app, &id, MAKER_KEY, "accepted").await;
    assert_eq!(status, StatusCode::OK);

    // Same actor tries to approve their own release (A8).
    let (status, body) = transition(&app, &id, MAKER_KEY, "checker_approved").await;
    assert_eq!(status, StatusCode::BAD_REQUEST, "body: {body}");
    assert!(
        body["error"]
            .as_str()
            .unwrap_or_default()
            .contains("maker_checker_required"),
        "body: {body}"
    );

    // A different actor approves.
    let (status, body) = transition(&app, &id, CHECKER_KEY, "checker_approved").await;
    assert_eq!(status, StatusCode::OK, "body: {body}");
    assert_eq!(body["status"], "checker_approved");
}

#[tokio::test]
async fn happy_path_settles_and_illegal_moves_are_rejected() {
    let (app, _dbs) = test_app();
    let id = new_obligation(&app, "pkg_happy").await;

    for (key, to) in [
        (MAKER_KEY, "accepted"),
        (CHECKER_KEY, "checker_approved"),
        (CHECKER_KEY, "instruction_sent"),
        (CHECKER_KEY, "settled"),
    ] {
        let (status, body) = transition(&app, &id, key, to).await;
        assert_eq!(status, StatusCode::OK, "to {to}: {body}");
    }

    // Terminal state: no move out of settled (forward-only, FR-012).
    let (status, _) = transition(&app, &id, CHECKER_KEY, "accepted").await;
    assert_eq!(status, StatusCode::BAD_REQUEST);

    // Skipping stages is impossible (pending -> settled is not an edge).
    let id2 = new_obligation(&app, "pkg_skip").await;
    let (status, _) = transition(&app, &id2, MAKER_KEY, "settled").await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
}

#[tokio::test]
async fn dispute_to_refund_is_allowed_and_terminal() {
    let (app, _dbs) = test_app();
    let id = new_obligation(&app, "pkg_dispute_refund").await;

    // Open dispute -> accepted stage + orthogonal dispute flag.
    let (status, _) = transition(&app, &id, MAKER_KEY, "disputed").await;
    assert_eq!(status, StatusCode::OK);

    // Dispute resolves as a refund (slice-1 scope: disputed -> refunded).
    let (status, body) = transition(&app, &id, CHECKER_KEY, "refunded").await;
    assert_eq!(status, StatusCode::OK, "refund body: {body}");
    assert_eq!(body["status"], "refunded");

    // Terminal state: no move out of refunded (forward-only, FR-012).
    let (status, _) = transition(&app, &id, CHECKER_KEY, "accepted").await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
}

#[tokio::test]
async fn idempotency_key_replays_and_conflicts_on_a_different_body() {
    let (app, dbs) = test_app();
    let body = |amount: i64| Some(serde_json::json!({
        "package_id": "pkg_idem",
        "amount_minor": amount,
        "currency": "MVR"
    }));

    let (s1, b1) = send_headers(&app, "POST", "/api/escrow/obligations",
        &[("x-api-key", MAKER_KEY), ("idempotency-key", "key-1")], body(1000)).await;
    let (s2, b2) = send_headers(&app, "POST", "/api/escrow/obligations",
        &[("x-api-key", MAKER_KEY), ("idempotency-key", "key-1")], body(1000)).await;
    assert_eq!(s1, StatusCode::OK, "body: {b1}");
    assert_eq!(s2, StatusCode::OK, "body: {b2}");
    let id1 = b1["obligation"]["id"].as_str().expect("id").to_string();
    assert_eq!(b2["obligation"]["id"], id1, "same key + body must replay");

    let (s3, b3) = send_headers(&app, "POST", "/api/escrow/obligations",
        &[("x-api-key", MAKER_KEY), ("idempotency-key", "key-1")], body(2000)).await;
    assert_eq!(s3, StatusCode::CONFLICT, "body: {b3}");

    let (s4, b4) = send_headers(&app, "POST", "/api/escrow/obligations",
        &[("x-api-key", MAKER_KEY), ("idempotency-key", "key-2")], body(1000)).await;
    assert_eq!(s4, StatusCode::OK, "body: {b4}");
    assert_ne!(b4["obligation"]["id"], id1, "a new key opens a new obligation");

    let conn = rusqlite::Connection::open(&dbs.paths[1]).expect("open tracking copy");
    let obligations: i64 = conn
        .query_row("SELECT COUNT(*) FROM escrow_obligations", [], |r| r.get(0))
        .expect("count obligations");
    let keys: i64 = conn
        .query_row("SELECT COUNT(*) FROM escrow_idempotency", [], |r| r.get(0))
        .expect("count keys");
    assert_eq!((obligations, keys), (2, 2));
}
