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
            "admin-backend-ledgerapi-{}-{seq}-{name}",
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

fn db_count(path: &std::path::Path, sql: &str) -> i64 {
    let conn = rusqlite::Connection::open(path).expect("open tracking copy");
    conn.query_row(sql, [], |row| row.get(0)).expect("count")
}

fn account_body(id: &str) -> Value {
    serde_json::json!({
        "id": id,
        "legal_entity": "mal_dev",
        "kind": "asset",
        "class": "operating",
        "currency": "MVR"
    })
}

#[tokio::test]
async fn create_account_route_persists_row_and_emits_event() {
    let (app, dbs) = test_app();
    let (status, body) = send(
        &app,
        "POST",
        "/api/ledger/accounts",
        Some("dev-admin-key"),
        Some(account_body("acct_api_cash")),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "body: {body}");
    assert_eq!(body["ok"], true);
    assert_eq!(body["account"]["id"], "acct_api_cash");
    let tracking = &dbs.paths[1];
    assert_eq!(
        db_count(
            tracking,
            "SELECT COUNT(*) FROM ledger_accounts WHERE id = 'acct_api_cash'"
        ),
        1
    );
    assert!(
        db_count(
            tracking,
            "SELECT COUNT(*) FROM events WHERE topic = 'maldiv.ledger' \
             AND event_type = 'ledger.account_created'"
        ) >= 1
    );
}

#[tokio::test]
async fn ledger_writes_require_api_key() {
    let (app, _dbs) = test_app();
    let (status, _) = send(&app, "POST", "/api/ledger/accounts", None, Some(account_body("acct_no_key"))).await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
    let (status, _) = send(
        &app,
        "POST",
        "/api/ledger/journals",
        None,
        Some(serde_json::json!({"legs": []})),
    )
    .await;
    assert_eq!(status, StatusCode::UNAUTHORIZED);
}

async fn seed_pair(app: &axum::Router) {
    for id in ["acct_api_recv", "acct_api_pay"] {
        let (status, body) = send(
            app,
            "POST",
            "/api/ledger/accounts",
            Some("dev-admin-key"),
            Some(account_body(id)),
        )
        .await;
        assert_eq!(status, StatusCode::OK, "seed {id}: {body}");
    }
}

fn journal_body(debits: i64, credits: i64) -> Value {
    serde_json::json!({
        "legs": [
            {"account_id": "acct_api_recv", "direction": "debit", "amount_minor": debits},
            {"account_id": "acct_api_pay", "direction": "credit", "amount_minor": credits}
        ]
    })
}

#[tokio::test]
async fn post_journal_route_persists_balanced_entries() {
    let (app, dbs) = test_app();
    seed_pair(&app).await;
    let (status, body) = send(
        &app,
        "POST",
        "/api/ledger/journals",
        Some("dev-admin-key"),
        Some(journal_body(5000, 5000)),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "body: {body}");
    assert_eq!(body["ok"], true);
    let journal_id = body["journal_id"].as_str().expect("journal id");
    let tracking = &dbs.paths[1];
    assert_eq!(
        db_count(
            tracking,
            &format!("SELECT COUNT(*) FROM ledger_entries WHERE journal_id = '{journal_id}'")
        ),
        2
    );
}

#[tokio::test]
async fn post_journal_route_rejects_unbalanced_legs() {
    let (app, _dbs) = test_app();
    seed_pair(&app).await;
    let (status, body) = send(
        &app,
        "POST",
        "/api/ledger/journals",
        Some("dev-admin-key"),
        Some(journal_body(5000, 4999)),
    )
    .await;
    assert_eq!(status, StatusCode::BAD_REQUEST, "body: {body}");
}

#[tokio::test]
async fn post_journal_route_rejects_bad_direction_text() {
    let (app, _dbs) = test_app();
    seed_pair(&app).await;
    let body = serde_json::json!({
        "legs": [
            {"account_id": "acct_api_recv", "direction": "sideways", "amount_minor": 100},
            {"account_id": "acct_api_pay", "direction": "credit", "amount_minor": 100}
        ]
    });
    let (status, _) = send(&app, "POST", "/api/ledger/journals", Some("dev-admin-key"), Some(body)).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
}

async fn post_one_journal(app: &axum::Router) -> String {
    let (status, body) = send(
        app,
        "POST",
        "/api/ledger/journals",
        Some("dev-admin-key"),
        Some(journal_body(2500, 2500)),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "body: {body}");
    body["journal_id"].as_str().expect("journal id").to_string()
}

#[tokio::test]
async fn reversal_route_posts_offsetting_entries_once() {
    let (app, dbs) = test_app();
    seed_pair(&app).await;
    let journal_id = post_one_journal(&app).await;
    let uri = format!("/api/ledger/journals/{journal_id}/reversal");
    let (status, body) = send(&app, "POST", &uri, Some("dev-admin-key"), None).await;
    assert_eq!(status, StatusCode::OK, "body: {body}");
    assert_eq!(body["ok"], true);
    let tracking = &dbs.paths[1];
    assert_eq!(
        db_count(
            tracking,
            &format!(
                "SELECT COUNT(*) FROM ledger_entries \
                 WHERE reversal_of IN (SELECT id FROM ledger_entries WHERE journal_id = '{journal_id}')"
            )
        ),
        2
    );
    let (status, _) = send(&app, "POST", &uri, Some("dev-admin-key"), None).await;
    assert_eq!(status, StatusCode::BAD_REQUEST, "second reversal must fail");
}

#[tokio::test]
async fn ledger_tables_readable_through_generic_read_api() {
    let (app, _dbs) = test_app();
    seed_pair(&app).await;
    let (status, body) = send(&app, "GET", "/api/tracking/ledger_accounts", Some("dev-admin-key"), None).await;
    assert_eq!(status, StatusCode::OK, "body: {body}");
    assert_eq!(body["table"], "ledger_accounts");
    assert!(body["rows"].to_string().contains("acct_api_recv"));
    let (status, _) = send(&app, "GET", "/api/tracking/ledger_entries", Some("dev-admin-key"), None).await;
    assert_eq!(status, StatusCode::OK);
}

#[tokio::test]
async fn balances_and_account_detail_reflect_postings() {
    let (app, _dbs) = test_app();
    seed_pair(&app).await;
    post_one_journal(&app).await;

    let (status, body) = send(&app, "GET", "/api/ledger/balances", Some("dev-admin-key"), None).await;
    assert_eq!(status, StatusCode::OK, "body: {body}");
    let recv = body["accounts"]
        .as_array()
        .expect("accounts array")
        .iter()
        .find(|a| a["id"] == "acct_api_recv")
        .expect("recv account present")
        .clone();
    assert_eq!(recv["balance_minor"], 2500, "debit balance: {recv}");

    let (status, body) = send(
        &app,
        "GET",
        "/api/ledger/accounts/acct_api_pay",
        Some("dev-admin-key"),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::OK, "body: {body}");
    assert_eq!(body["account"]["balance_minor"], -2500);

    let (status, _) = send(
        &app,
        "GET",
        "/api/ledger/accounts/acct_missing",
        Some("dev-admin-key"),
        None,
    )
    .await;
    assert_eq!(status, StatusCode::NOT_FOUND);
}

#[tokio::test]
async fn journal_detail_reports_legs_and_reversal_state() {
    let (app, _dbs) = test_app();
    seed_pair(&app).await;
    let journal_id = post_one_journal(&app).await;

    let uri = format!("/api/ledger/journals/{journal_id}");
    let (status, body) = send(&app, "GET", &uri, Some("dev-admin-key"), None).await;
    assert_eq!(status, StatusCode::OK, "body: {body}");
    assert_eq!(body["entries"].as_array().expect("legs").len(), 2);
    assert_eq!(body["debits_minor"], 2500);
    assert_eq!(body["credits_minor"], 2500);
    assert_eq!(body["reversed"], false);

    let rev = format!("/api/ledger/journals/{journal_id}/reversal");
    let (status, _) = send(&app, "POST", &rev, Some("dev-admin-key"), None).await;
    assert_eq!(status, StatusCode::OK);
    let (status, body) = send(&app, "GET", &uri, Some("dev-admin-key"), None).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(body["reversed"], true, "body: {body}");

    let (status, _) = send(&app, "GET", "/api/ledger/journals/jrn_missing", Some("dev-admin-key"), None).await;
    assert_eq!(status, StatusCode::NOT_FOUND);
}
