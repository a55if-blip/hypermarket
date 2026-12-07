use rusqlite::{Connection, params};
use serde_json::Value;

use crate::error::AppError;

pub const ENVELOPE_VERSION: i64 = 1;

/// Ensure the shared durable `events` log table exists in `tracking.db`.
/// Matches the Python `zero-wazan-kernel/event_log.py` schema so Rust and
/// Python share one versioned contract and global `seq` ordering.
pub fn ensure_events_table(conn: &Connection) -> Result<(), AppError> {
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS events (
            seq            INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id       TEXT NOT NULL UNIQUE,
            topic          TEXT NOT NULL,
            event_type     TEXT NOT NULL,
            version        INTEGER NOT NULL DEFAULT 1,
            payload        TEXT NOT NULL,
            occurred_at    TEXT NOT NULL,
            correlation_id TEXT,
            causation_id   TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_events_topic_seq
            ON events (topic, seq);",
    )
    .map_err(|err| AppError::Db(err.to_string()))?;
    Ok(())
}

fn now_epoch_iso() -> String {
    let secs = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    format!("{secs}-Z")
}

/// Emit one versioned event inside the caller's active SQLite transaction
/// (FR-014 transactional outbox). Guarantees mutation + audit + event commit
/// or roll back together.
pub fn emit_in_tx(
    conn: &Connection,
    event_id: &str,
    topic: &str,
    event_type: &str,
    payload: &Value,
    correlation_id: Option<&str>,
    causation_id: Option<&str>,
) -> Result<(), AppError> {
    ensure_events_table(conn)?;
    let payload_str = serde_json::to_string(payload)
        .map_err(|err| AppError::Internal(format!("event serialize failed: {err}")))?;
    let occurred_at = now_epoch_iso();
    conn.execute(
        "INSERT OR IGNORE INTO events
            (event_id, topic, event_type, version, payload, occurred_at, correlation_id, causation_id)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)",
        params![
            event_id,
            topic,
            event_type,
            ENVELOPE_VERSION,
            payload_str,
            occurred_at,
            correlation_id,
            causation_id,
        ],
    )
    .map_err(|err| AppError::Db(err.to_string()))?;
    Ok(())
}
