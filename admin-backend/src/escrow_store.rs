//! Phase 2 Slice 2: two-stage escrow release state machine (FR-011, FR-012, A7, A8).
//!
//! Physical scans never move money: a DELIVERED scan leaves the obligation at
//! `pending_acceptance` (A7). Release advances only through explicit,
//! forward-only transitions with maker-checker approval (A8/FR-011), and the
//! status column is append-movement-only — SQLite triggers reject backwards
//! moves so corrections follow the ledger's reversal discipline (FR-012).

use rusqlite::{Connection, OptionalExtension};
use serde::Deserialize;
use serde_json::{Value, json};

use crate::error::AppError;
use crate::store::in_immediate_transaction;

/// Maximum accepted idempotency-key length.
pub const MAX_IDEMPOTENCY_KEY: usize = 128;

/// Obligation lifecycle. Forward edges only; `settled` and `refunded` are terminal.
pub const STATUS_PENDING_ACCEPTANCE: &str = "pending_acceptance";
pub const STATUS_ACCEPTED: &str = "accepted";
pub const STATUS_DISPUTED: &str = "disputed";
pub const STATUS_CHECKER_APPROVED: &str = "checker_approved";
pub const STATUS_INSTRUCTION_SENT: &str = "instruction_sent";
pub const STATUS_SETTLED: &str = "settled";
pub const STATUS_REFUNDED: &str = "refunded";

/// Rank of each status; a transition may never decrease it (FR-012).
fn rank(status: &str) -> Option<u8> {
    match status {
        STATUS_PENDING_ACCEPTANCE => Some(0),
        STATUS_ACCEPTED | STATUS_DISPUTED => Some(1),
        STATUS_CHECKER_APPROVED => Some(2),
        STATUS_INSTRUCTION_SENT => Some(3),
        STATUS_SETTLED | STATUS_REFUNDED => Some(4),
        _ => None,
    }
}

/// Allowed edges of the release graph: from -> to.
/// Single source of truth: `advance()` and `escrow_state::step` both gate on it.
pub fn allowed(from: &str, to: &str) -> bool {
    matches!(
        (from, to),
        (STATUS_PENDING_ACCEPTANCE, STATUS_ACCEPTED)
            | (STATUS_PENDING_ACCEPTANCE, STATUS_DISPUTED)
            | (STATUS_DISPUTED, STATUS_ACCEPTED)
            | (STATUS_DISPUTED, STATUS_REFUNDED)
            | (STATUS_ACCEPTED, STATUS_CHECKER_APPROVED)
            | (STATUS_CHECKER_APPROVED, STATUS_INSTRUCTION_SENT)
            | (STATUS_INSTRUCTION_SENT, STATUS_SETTLED)
    )
}

/// Create the escrow obligation table and its guards. Idempotent.
pub fn ensure_escrow_tables(conn: &Connection) -> Result<(), AppError> {
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS escrow_obligations (
            id            TEXT PRIMARY KEY,
            package_id    TEXT NOT NULL,
            amount_minor  INTEGER NOT NULL CHECK (amount_minor > 0),
            currency      TEXT NOT NULL,
            status        TEXT NOT NULL DEFAULT 'pending_acceptance'
                          CHECK (status IN ('pending_acceptance','accepted','disputed',
                                            'checker_approved','instruction_sent','settled','refunded')),
            maker_id      TEXT,
            checker_id    TEXT,
            created_at    TEXT NOT NULL,
            updated_at    TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_escrow_obligations_package
            ON escrow_obligations(package_id);
        -- Replay-safe create: one stored response per idempotency key.
        CREATE TABLE IF NOT EXISTS escrow_idempotency (
            key                 TEXT PRIMARY KEY,
            request_fingerprint TEXT NOT NULL,
            obligation_id       TEXT NOT NULL,
            response            TEXT NOT NULL,
            created_at          TEXT NOT NULL
        );
        -- FR-012: obligation status only ever moves forward (A7: never to 'released').
        CREATE TRIGGER IF NOT EXISTS trg_escrow_forward_only
            BEFORE UPDATE ON escrow_obligations
            WHEN CASE NEW.status
                    WHEN 'pending_acceptance' THEN 0
                    WHEN 'accepted' THEN 1
                    WHEN 'disputed' THEN 1
                    WHEN 'checker_approved' THEN 2
                    WHEN 'instruction_sent' THEN 3
                    WHEN 'settled' THEN 4
                    WHEN 'refunded' THEN 4
                    ELSE 99 END
               < CASE OLD.status
                    WHEN 'pending_acceptance' THEN 0
                    WHEN 'accepted' THEN 1
                    WHEN 'disputed' THEN 1
                    WHEN 'checker_approved' THEN 2
                    WHEN 'instruction_sent' THEN 3
                    WHEN 'settled' THEN 4
                    WHEN 'refunded' THEN 4
                    ELSE 99 END
            BEGIN
                SELECT RAISE(ABORT, 'FR-012: escrow status is forward-only');
            END;",
    )
    .map_err(|err| AppError::Db(err.to_string()))?;
    Ok(())
}

#[derive(Debug, Clone, Deserialize)]
pub struct NewObligationRequest {
    pub package_id: String,
    pub amount_minor: i64,
    pub currency: String,
}

/// HTTP body for POST /api/escrow/obligations/{id}/transition.
#[derive(Debug, Clone, Deserialize)]
pub struct TransitionRequest {
    pub status: String,
}

fn now_epoch_str() -> String {
    let secs = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    format!("{secs}-Z")
}

static OBLIGATION_SEQ: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);

/// Unique obligation id: package + nanosecond clock + process-local sequence.
/// Seconds alone collided when two obligations were opened in the same second.
fn next_obligation_id(package_id: &str) -> String {
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    let seq = OBLIGATION_SEQ.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
    format!("esc_{package_id}_{nanos}_{seq}")
}

/// Open an obligation at pending_acceptance — physical delivery never releases.
pub fn create_obligation(
    conn: &Connection,
    req: &NewObligationRequest,
) -> Result<Value, AppError> {
    if req.package_id.trim().is_empty() || req.currency.trim().is_empty() {
        return Err(AppError::BadRequest(
            "package_id and currency must be non-empty".to_string(),
        ));
    }
    if req.amount_minor <= 0 {
        return Err(AppError::BadRequest(
            "amount_minor must be positive".to_string(),
        ));
    }
    let id = next_obligation_id(req.package_id.trim());
    let now = now_epoch_str();
    conn.execute(
        "INSERT INTO escrow_obligations
            (id, package_id, amount_minor, currency, status, created_at, updated_at)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?6)",
        rusqlite::params![
            id,
            req.package_id.trim(),
            req.amount_minor,
            req.currency.trim(),
            STATUS_PENDING_ACCEPTANCE,
            now,
        ],
    )
    .map_err(|err| AppError::Db(err.to_string()))?;
    Ok(json!({
        "ok": true,
        "obligation": {
            "id": id,
            "package_id": req.package_id.trim(),
            "amount_minor": req.amount_minor,
            "currency": req.currency.trim(),
            "status": STATUS_PENDING_ACCEPTANCE,
        }
    }))
}

/// Create an obligation with replay-safe idempotency.
///
/// A repeated `Idempotency-Key` with the same request body returns the
/// original response; the same key with a different body is a 409 conflict.
/// Without a key the behavior is unchanged.
pub fn create_obligation_idempotent(
    conn: &Connection,
    req: &NewObligationRequest,
    idempotency_key: Option<&str>,
) -> Result<Value, AppError> {
    let key = match idempotency_key {
        Some(raw) => {
            let key = raw.trim();
            if key.is_empty() || key.len() > MAX_IDEMPOTENCY_KEY {
                return Err(AppError::BadRequest(format!(
                    "idempotency key must be 1..={MAX_IDEMPOTENCY_KEY} characters"
                )));
            }
            Some(key)
        }
        None => None,
    };
    let fingerprint = crate::auth::sha256_hex(&format!(
        "{}|{}|{}",
        req.package_id.trim(),
        req.amount_minor,
        req.currency.trim()
    ));

    in_immediate_transaction(conn, || {
        if let Some(key) = key {
            let existing: Option<(String, String)> = conn
                .query_row(
                    "SELECT request_fingerprint, response
                       FROM escrow_idempotency WHERE key = ?1",
                    [key],
                    |row| Ok((row.get(0)?, row.get(1)?)),
                )
                .optional()
                .map_err(|err| AppError::Db(err.to_string()))?;
            if let Some((stored_fingerprint, response)) = existing {
                if stored_fingerprint != fingerprint {
                    return Err(AppError::Conflict(
                        "idempotency key reused with a different request".to_string(),
                    ));
                }
                return Ok(serde_json::from_str(&response).unwrap_or_else(
                    |_| json!({ "ok": true, "replayed": true }),
                ));
            }
        }

        let response = create_obligation(conn, req)?;
        if let Some(key) = key {
            conn.execute(
                "INSERT INTO escrow_idempotency
                     (key, request_fingerprint, obligation_id, response, created_at)
                 VALUES (?1, ?2, ?3, ?4, ?5)",
                rusqlite::params![
                    key,
                    fingerprint,
                    response["obligation"]["id"].as_str().unwrap_or(""),
                    response.to_string(),
                    now_epoch_str(),
                ],
            )
            .map_err(|err| AppError::Db(err.to_string()))?;
        }
        Ok(response)
    })
}

/// Move an obligation forward one edge of the release graph.
///
/// A8/FR-011: reaching `checker_approved` requires a checker different from
/// the maker (`maker_checker_required`), so no single actor can release.
pub fn advance(
    conn: &Connection,
    obligation_id: &str,
    to_status: &str,
    actor_id: &str,
) -> Result<Value, AppError> {
    let (from_status, maker_id): (String, Option<String>) = conn
        .query_row(
            "SELECT status, maker_id FROM escrow_obligations WHERE id = ?1",
            [obligation_id],
            |row| Ok((row.get(0)?, row.get(1)?)),
        )
        .map_err(|err| match err {
            rusqlite::Error::QueryReturnedNoRows => AppError::NotFound(format!(
                "obligation {obligation_id} not found"
            )),
            other => AppError::Db(other.to_string()),
        })?;

    if rank(to_status).is_none() {
        return Err(AppError::BadRequest(format!(
            "unknown status: {to_status}"
        )));
    }
    if !allowed(&from_status, to_status) {
        return Err(AppError::BadRequest(format!(
            "illegal transition {from_status} -> {to_status}"
        )));
    }
    if to_status == STATUS_CHECKER_APPROVED {
        let maker = maker_id.as_deref().unwrap_or("");
        if maker.is_empty() || maker == actor_id {
            return Err(AppError::BadRequest(
                "maker_checker_required".to_string(),
            ));
        }
    }

    let now = now_epoch_str();
    // The acceptance names the maker of the release; the checker must differ.
    let maker = if to_status == STATUS_ACCEPTED {
        Some(actor_id.to_string())
    } else {
        maker_id.clone()
    };
    let checker = if to_status == STATUS_CHECKER_APPROVED {
        Some(actor_id.to_string())
    } else {
        None
    };
    conn.execute(
        "UPDATE escrow_obligations
            SET status = ?2, maker_id = ?3,
                checker_id = COALESCE(?4, checker_id),
                updated_at = ?5
          WHERE id = ?1",
        rusqlite::params![obligation_id, to_status, maker, checker, now],
    )
    .map_err(|err| AppError::Db(err.to_string()))?;
    Ok(json!({ "ok": true, "id": obligation_id, "status": to_status }))
}

/// Read one obligation, or 404.
pub fn get_obligation(conn: &Connection, obligation_id: &str) -> Result<Value, AppError> {
    let row = conn
        .query_row(
            "SELECT package_id, amount_minor, currency, status, maker_id, checker_id,
                    created_at, updated_at
               FROM escrow_obligations WHERE id = ?1",
            [obligation_id],
            |row| {
                Ok(json!({
                    "id": obligation_id,
                    "package_id": row.get::<_, String>(0)?,
                    "amount_minor": row.get::<_, i64>(1)?,
                    "currency": row.get::<_, String>(2)?,
                    "status": row.get::<_, String>(3)?,
                    "maker_id": row.get::<_, Option<String>>(4)?,
                    "checker_id": row.get::<_, Option<String>>(5)?,
                    "created_at": row.get::<_, String>(6)?,
                    "updated_at": row.get::<_, String>(7)?,
                }))
            },
        )
        .map_err(|err| match err {
            rusqlite::Error::QueryReturnedNoRows => AppError::NotFound(format!(
                "obligation {obligation_id} not found"
            )),
            other => AppError::Db(other.to_string()),
        })?;
    Ok(json!({ "obligation": row }))
}
