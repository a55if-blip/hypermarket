use admin_backend::{config::Config, error::AppError};
use axum::{http::StatusCode, response::IntoResponse};

#[test]
fn defaults_point_at_real_db_files() {
    let cfg = Config::with_defaults();
    assert_eq!(cfg.aggregator_path.file_name().unwrap(), "aggregator.db");
    assert_eq!(cfg.tracking_path.file_name().unwrap(), "tracking.db");
    assert_eq!(cfg.inventory_path.file_name().unwrap(), "inventory.sqlite3");
    assert_eq!(cfg.bind, "127.0.0.1:8932");
}

#[test]
fn missing_admin_key_is_startup_error() {
    // SAFETY: single-threaded test binary section; no other test reads ADMIN_API_KEY.
    unsafe { std::env::remove_var("ADMIN_API_KEY") };
    let err = Config::from_env().expect_err("missing key must be an error");
    match err {
        AppError::Config(message) => assert!(message.contains("ADMIN_API_KEY"), "{message}"),
        other => panic!("expected AppError::Config, got {other:?}"),
    }
}

#[tokio::test]
async fn error_mapping_is_honest() {
    let cases: Vec<(AppError, StatusCode)> = vec![
        (AppError::BadRequest("bad".into()), StatusCode::BAD_REQUEST),
        (AppError::Unauthorized, StatusCode::UNAUTHORIZED),
        (AppError::NotFound("missing".into()), StatusCode::NOT_FOUND),
        (AppError::Db("db".into()), StatusCode::INTERNAL_SERVER_ERROR),
        (
            AppError::Config("cfg".into()),
            StatusCode::INTERNAL_SERVER_ERROR,
        ),
        (
            AppError::Internal("internal".into()),
            StatusCode::INTERNAL_SERVER_ERROR,
        ),
    ];
    for (err, expected_status) in cases {
        let response = err.into_response();
        assert_eq!(response.status(), expected_status);
        let body = axum::body::to_bytes(response.into_body(), usize::MAX)
            .await
            .expect("body read");
        let json: serde_json::Value = serde_json::from_slice(&body).expect("json body");
        let message = json.get("error").and_then(|v| v.as_str()).unwrap_or("");
        assert!(!message.is_empty(), "error body must carry a message");
    }
}
