use std::{
    fs,
    path::PathBuf,
    sync::atomic::{AtomicU64, Ordering},
};

use admin_backend::{auth, error::AppError};
use axum::http::HeaderMap;
use rusqlite::Connection;

static COUNTER: AtomicU64 = AtomicU64::new(0);

struct TempDb {
    path: PathBuf,
}

fn temp_tracking_copy() -> TempDb {
    let workspace_root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .expect("crate has a parent workspace")
        .to_path_buf();
    let seq = COUNTER.fetch_add(1, Ordering::Relaxed);
    let path = std::env::temp_dir().join(format!(
        "admin-backend-auth-{}-{seq}-tracking.db",
        std::process::id()
    ));
    fs::copy(workspace_root.join("tracking/tracking.db"), &path).expect("copy tracking DB");
    TempDb { path }
}

impl Drop for TempDb {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.path);
    }
}

fn headers_with(key: &str) -> HeaderMap {
    let mut headers = HeaderMap::new();
    headers.insert("x-api-key", key.parse().expect("valid header value"));
    headers
}

#[test]
fn valid_admin_key_is_accepted() {
    let db = temp_tracking_copy();
    let conn = Connection::open(&db.path).expect("open temp copy");
    let identity = auth::authorize(&headers_with("dev-admin-key"), &conn).expect("admin accepted");
    assert_eq!(identity.role, "admin");
    assert!(!identity.id.is_empty());
}

#[test]
fn wrong_or_missing_key_is_rejected() {
    let db = temp_tracking_copy();
    let conn = Connection::open(&db.path).expect("open temp copy");

    let missing = auth::authorize(&HeaderMap::new(), &conn);
    assert!(
        matches!(missing, Err(AppError::Unauthorized)),
        "{missing:?}"
    );

    let wrong = auth::authorize(&headers_with("not-the-key"), &conn);
    assert!(matches!(wrong, Err(AppError::Unauthorized)), "{wrong:?}");
}

#[test]
fn inactive_or_non_admin_handler_is_rejected() {
    let db = temp_tracking_copy();
    let conn = Connection::open(&db.path).expect("open temp copy");

    conn.execute(
        "INSERT INTO handlers (id, name, role, api_key_hash, active, created_at)
         VALUES ('hnd_test_courier', 'Test Courier', 'courier', ?1, 1, '2026-12-04')",
        [auth::sha256_hex("courier-key")],
    )
    .expect("insert courier handler");
    let courier = auth::authorize(&headers_with("courier-key"), &conn);
    assert!(
        matches!(courier, Err(AppError::Unauthorized)),
        "{courier:?}"
    );

    conn.execute("UPDATE handlers SET active = 0 WHERE role = 'admin'", [])
        .expect("deactivate admin");
    let inactive = auth::authorize(&headers_with("dev-admin-key"), &conn);
    assert!(
        matches!(inactive, Err(AppError::Unauthorized)),
        "{inactive:?}"
    );
}
