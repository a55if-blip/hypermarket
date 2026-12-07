use std::{
    fs,
    path::PathBuf,
    sync::{Arc, atomic::{AtomicU64, Ordering}},
};

use admin_backend::{AppState, config::Config, store::Registry};
use axum::{body::{Body, to_bytes}, http::{Request, StatusCode}};
use serde_json::Value;
use tower::ServiceExt;

static COUNTER: AtomicU64 = AtomicU64::new(0);
struct TestDbs { paths: Vec<PathBuf> }
impl Drop for TestDbs { fn drop(&mut self) { for p in &self.paths { let _ = fs::remove_file(p); } } }

fn test_app() -> (axum::Router, TestDbs) {
    let workspace_root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).parent().expect("workspace").to_path_buf();
    let seq = COUNTER.fetch_add(1, Ordering::Relaxed);
    let sources = ["aggregator/aggregator.db", "tracking/tracking.db", "maldiv-agent/data/inventory.sqlite3"];
    let mut paths = Vec::new();
    for source in sources {
        let name = PathBuf::from(source).file_name().and_then(|n| n.to_str()).unwrap().to_string();
        let target = std::env::temp_dir().join(format!("admin-backend-splitapi-{}-{seq}-{name}", std::process::id()));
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

async fn send(app: &axum::Router, method: &str, uri: &str, key: Option<&str>, body: Option<Value>) -> (StatusCode, Value) {
    let mut builder = Request::builder().method(method).uri(uri);
    if let Some(key) = key { builder = builder.header("x-api-key", key); }
    let payload = body.unwrap_or(Value::Null);
    builder = builder.header("content-type", "application/json");
    let body_bytes = serde_json::to_vec(&payload).expect("serialize body");
    let response = app.clone().oneshot(builder.body(Body::from(body_bytes)).expect("request")).await.expect("router responds");
    let status = response.status();
    let bytes = to_bytes(response.into_body(), usize::MAX).await.expect("body read");
    let json: Value = serde_json::from_slice(&bytes).unwrap_or(Value::Null);
    (status, json)
}

async fn create_account(app: &axum::Router, id: &str, kind: &str, class: &str) {
    let (status, _) = send(app, "POST", "/api/ledger/accounts", Some("dev-admin-key"), Some(serde_json::json!({
        "id": id, "legal_entity": "mal_dev", "kind": kind, "class": class, "currency": "MVR"
    }))).await;
    assert_eq!(status, StatusCode::OK);
}

#[tokio::test]
async fn commission_split_endpoint_posts_and_returns_ids() {
    let (app, _dbs) = test_app();
    create_account(&app, "escrow_mv", "asset", "client_liability").await;
    create_account(&app, "seller_payable_1", "liability", "client_liability").await;
    create_account(&app, "commission_clearing_mv", "asset", "clearing").await;
    create_account(&app, "commission_revenue_mv", "revenue", "operating").await;

    let (status, body) = send(&app, "POST", "/api/ledger/commission-splits", Some("dev-admin-key"), Some(serde_json::json!({
        "gross_minor": 100000,
        "escrow_account_id": "escrow_mv",
        "seller_account_id": "seller_payable_1",
        "clearing_account_id": "commission_clearing_mv",
        "revenue_account_id": "commission_revenue_mv"
    }))).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(body["ok"], true);
    assert_eq!(body["fee_minor"], 5000);
    assert_eq!(body["net_minor"], 95000);
    assert!(body["client_journal_id"].as_str().unwrap().starts_with("jrn_"));
    assert!(body["operating_journal_id"].as_str().unwrap().starts_with("jrnc_"));
}

#[tokio::test]
async fn commission_split_endpoint_rejects_missing_auth() {
    let (app, _dbs) = test_app();
    let (status, _body) = send(&app, "POST", "/api/ledger/commission-splits", None, Some(serde_json::json!({
        "gross_minor": 100000,
        "escrow_account_id": "escrow_mv",
        "seller_account_id": "seller_payable_1",
        "clearing_account_id": "commission_clearing_mv",
        "revenue_account_id": "commission_revenue_mv"
    }))).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
}
