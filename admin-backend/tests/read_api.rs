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
    Router,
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

fn test_app() -> (Router, TestDbs) {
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
            "admin-backend-read-{}-{seq}-{name}",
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

async fn get(app: &Router, uri: &str, key: Option<&str>) -> (StatusCode, Value) {
    let mut builder = Request::builder().method("GET").uri(uri);
    if let Some(key) = key {
        builder = builder.header("x-api-key", key);
    }
    let response = app
        .clone()
        .oneshot(builder.body(Body::empty()).expect("request"))
        .await
        .expect("router responds");
    let status = response.status();
    let body = to_bytes(response.into_body(), usize::MAX)
        .await
        .expect("body read");
    let json: Value = serde_json::from_slice(&body).unwrap_or(Value::Null);
    (status, json)
}

#[tokio::test]
async fn health_and_stores_are_accessible() {
    let (app, _dbs) = test_app();
    let key = "dev-admin-key";

    let (status, body) = get(&app, "/health", None).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(body.get("status").and_then(Value::as_str), Some("ok"));

    let (status, body) = get(&app, "/api/stores", Some(key)).await;
    assert_eq!(status, StatusCode::OK, "{body}");
    let names: Vec<&str> = body
        .get("stores")
        .and_then(Value::as_array)
        .expect("stores array")
        .iter()
        .filter_map(|s| s.get("store").and_then(Value::as_str))
        .collect();
    for name in ["aggregator", "tracking", "inventory"] {
        assert!(names.contains(&name), "missing {name}: {names:?}");
    }
}

#[tokio::test]
async fn protected_routes_require_admin_key() {
    let (app, _dbs) = test_app();
    for uri in [
        "/api/stores",
        "/api/aggregator/offers",
        "/api/tracking/scan_events",
    ] {
        let (status, _) = get(&app, uri, None).await;
        assert_eq!(status, StatusCode::UNAUTHORIZED, "{uri} was not protected");
    }
}

#[tokio::test]
async fn list_rows_returns_columns_and_filters() {
    let (app, _dbs) = test_app();
    let key = "dev-admin-key";
    let (status, body) = get(
        &app,
        "/api/aggregator/offers?price_status=not_listed&limit=5",
        Some(key),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{body}");
    let rows = body.get("rows").and_then(Value::as_array).expect("rows");
    assert!(!rows.is_empty(), "expected not_listed rows");
    assert!(rows.len() <= 5);
    for row in rows {
        assert_eq!(
            row.get("price_status").and_then(Value::as_str),
            Some("not_listed")
        );
    }
    assert!(body.get("columns").and_then(Value::as_array).is_some());
}

#[tokio::test]
async fn null_price_stays_null() {
    let (app, _dbs) = test_app();
    let key = "dev-admin-key";
    let (status, body) = get(
        &app,
        "/api/aggregator/offers?price_status=not_listed&limit=5",
        Some(key),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    let rows = body.get("rows").and_then(Value::as_array).expect("rows");
    for row in rows {
        let price = row.get("price_mvr").expect("price_mvr key is present");
        assert!(price.is_null(), "not_listed price must stay null: {row}");
    }
}

#[tokio::test]
async fn unknown_table_is_rejected_without_query_execution() {
    let (app, _dbs) = test_app();
    let key = "dev-admin-key";
    let (status, _) = get(
        &app,
        "/api/aggregator/offers%3BDROP+TABLE+offers",
        Some(key),
    )
    .await;
    assert!(status == StatusCode::NOT_FOUND || status == StatusCode::BAD_REQUEST);

    let (status, body) = get(&app, "/api/aggregator/offers?limit=1", Some(key)).await;
    assert_eq!(status, StatusCode::OK, "{body}");
    assert!(
        !body
            .get("rows")
            .and_then(Value::as_array)
            .expect("rows")
            .is_empty()
    );
}

#[tokio::test]
async fn detail_by_primary_key() {
    let (app, _dbs) = test_app();
    let key = "dev-admin-key";
    let (status, body) = get(&app, "/api/aggregator/offers?limit=1", Some(key)).await;
    assert_eq!(status, StatusCode::OK);
    let id = body
        .get("rows")
        .and_then(Value::as_array)
        .and_then(|rows| rows.first())
        .and_then(|row| row.get("id"))
        .and_then(Value::as_str)
        .expect("first row has an id")
        .to_string();

    let (status, body) = get(
        &app,
        format!("/api/aggregator/offers/{id}").as_str(),
        Some(key),
    )
    .await;
    assert_eq!(status, StatusCode::OK, "{body}");
    assert_eq!(
        body.get("row")
            .and_then(|r| r.get("id"))
            .and_then(Value::as_str),
        Some(id.as_str())
    );
}
