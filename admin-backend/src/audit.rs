use std::sync::atomic::{AtomicU64, Ordering};

use rusqlite::Connection;

use crate::error::AppError;

/// Monotonic suffix guaranteeing audit ids are unique even when several
/// records are written within the same clock tick (a millisecond timestamp
/// alone collides under `UNIQUE`/PRIMARY KEY).
static AUDIT_SEQ: AtomicU64 = AtomicU64::new(0);


/// Append-only administrative audit trail.
pub fn ensure_audit_table(conn: &Connection) -> Result<(), AppError> {
    conn.execute(
        "CREATE TABLE IF NOT EXISTS admin_audit (
            id         TEXT PRIMARY KEY,
            actor_id  TEXT NOT NULL,
            action    TEXT NOT NULL,
            target    TEXT NOT NULL,
            outcome   TEXT NOT NULL,
            created_at TEXT NOT NULL
        )",
        [],
    )
    .map_err(|err| AppError::Db(err.to_string()))?;
    Ok(())
}

pub fn record(
    conn: &Connection,
    actor_id: &str,
    action: &str,
    target: &str,
    outcome: &str,
) -> Result<(), AppError> {
    let id = format!(
        "au_{}_{}",
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0),
        AUDIT_SEQ.fetch_add(1, Ordering::Relaxed)
    );
    conn.execute(
        "INSERT INTO admin_audit (id, actor_id, action, target, outcome, created_at)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6)",
        [
            id,
            actor_id.to_string(),
            action.to_string(),
            target.to_string(),
            outcome.to_string(),
            chrono_now(),
        ],
    )
    .map_err(|err| AppError::Db(err.to_string()))?;
    Ok(())
}

fn chrono_now() -> String {
    let secs = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    format!("{secs}-Z")
}
