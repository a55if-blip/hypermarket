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

const KEY: &str = "dev-admin-key";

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
            "admin-backend-psprecon-{}-{seq}-{name}",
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
        admin_api_key: KEY.to_string(),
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
    let mut builder = Request::builder().method(method).uri(uri);
    if let Some(key) = key {
        builder = builder.header("x-api-key", key);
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

/// Seed an internal client-liability subledger of `amount` minor units:
/// DR custodian asset / CR client_liability (A6-safe class pairing).
async fn seed_liability(app: &axum::Router, amount: i64) {
    for (id, kind, class) in [
        ("rcv_bank", "asset", "custodian"),
        ("rcv_clients", "liability", "client_liability"),
    ] {
        let (status, body) = send(
            app,
            "POST",
            "/api/ledger/accounts",
            Some(KEY),
            Some(serde_json::json!({
                "id": id, "legal_entity": "mal_dev",
                "kind": kind, "class": class, "currency": "MVR"
            })),
        )
        .await;
        assert_eq!(status, StatusCode::OK, "account {id}: {body}");
    }
    let (status, body) = send(
        app,
        "POST",
        "/api/ledger/journals",
        Some(KEY),
        Some(serde_json::json!({"legs": [
            {"account_id": "rcv_bank", "direction": "debit", "amount_minor": amount},
            {"account_id": "rcv_clients", "direction": "credit", "amount_minor": amount}
        ]})),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "journal: {body}");
}

async fn import_stmt(app: &axum::Router, date: &str, balance: i64) -> (StatusCode, Value) {
    send(
        app,
        "POST",
        "/api/psp/statements",
        Some(KEY),
        Some(serde_json::json!({
            "provider": "bank_x", "statement_date": date,
            "currency": "MVR", "balance_minor": balance
        })),
    )
    .await
}

async fn reconcile_day(app: &axum::Router, date: &str) -> (StatusCode, Value) {
    send(
        app,
        "POST",
        "/api/psp/statements/reconcile",
        Some(KEY),
        Some(serde_json::json!({ "statement_date": date })),
    )
    .await
}

#[tokio::test]
async fn exact_statement_reconciles_with_zero_drift() {
    let (app, _dbs) = test_app();
    seed_liability(&app, 100000).await;
    let (status, body) = import_stmt(&app, "2026-12-07", 100000).await;
    assert_eq!(status, StatusCode::OK, "import: {body}");
    let (status, body) = reconcile_day(&app, "2026-12-07").await;
    assert_eq!(status, StatusCode::OK, "reconcile: {body}");
    assert_eq!(body["count"], 1);
    let rec = &body["results"][0]["reconciliation"];
    assert_eq!(rec["status"], "reconciled", "body: {body}");
    assert_eq!(rec["drift_minor"], 0);
    assert_eq!(rec["internal_liabilities_minor"], 100000);
}

#[tokio::test]
async fn shortfall_and_surplus_are_flagged_not_absorbed() {
    let (app, _dbs) = test_app();
    seed_liability(&app, 100000).await;

    import_stmt(&app, "2026-12-06", 90000).await;
    let (_, body) = reconcile_day(&app, "2026-12-06").await;
    let rec = &body["results"][0]["reconciliation"];
    assert_eq!(rec["status"], "shortfall_critical_alert", "body: {body}");
    assert_eq!(rec["drift_minor"], -10000);

    import_stmt(&app, "2026-12-05", 120000).await;
    let (_, body) = reconcile_day(&app, "2026-12-05").await;
    let rec = &body["results"][0]["reconciliation"];
    assert_eq!(rec["status"], "unexplained_surplus", "body: {body}");
    assert_eq!(rec["drift_minor"], 20000);
}

#[tokio::test]
async fn duplicate_import_and_missing_auth_are_rejected() {
    let (app, _dbs) = test_app();
    let (status, _) = import_stmt(&app, "2026-12-07", 1).await;
    assert_eq!(status, StatusCode::OK);
    let (status, body) = import_stmt(&app, "2026-12-07", 2).await;
    assert_eq!(status, StatusCode::BAD_REQUEST, "body: {body}");

    let (status, _) = send(
        &app,
        "POST",
        "/api/psp/statements",
        None,
        Some(serde_json::json!({
            "provider": "p", "statement_date": "2026-01-01",
            "currency": "MVR", "balance_minor": 0
        })),
    )
    .await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
}
