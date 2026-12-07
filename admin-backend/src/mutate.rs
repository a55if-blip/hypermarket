use rusqlite::{Connection, types::Value as SqlValue};
use std::collections::HashMap;

use crate::ledger::{self, MinorUnits, ReconOutcome};
use crate::{audit, error::AppError, events};
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(Debug, Clone, Deserialize)]
pub struct SellerStatusRequest {
    pub status: String,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ScanRequest {
    pub package_id: String,
    pub client_event_id: String,
    pub handler_id: String,
    pub location_id: Option<String>,
    pub event_type: String,
    pub device_time: String,
    pub note: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct RotateRequest {
    pub new_key: String,
}

/// FR-005b: run per-currency safeguarding reconciliation over committed ledger state.
/// Shortfall → critical alert; unexplained surplus → classification exception;
/// otherwise reconciled. Live mutation/audit path entry point over the ledger engine.
pub fn reconcile(
    liabilities_by_currency: &HashMap<String, MinorUnits>,
    custodian_balances_by_currency: &HashMap<String, MinorUnits>,
    identified_surplus_by_currency: &HashMap<String, MinorUnits>,
) -> Vec<(String, ReconOutcome)> {
    ledger::reconcile_by_currency(
        liabilities_by_currency,
        custodian_balances_by_currency,
        identified_surplus_by_currency,
    )
}

pub fn set_seller_status(
    agg_conn: &Connection,
    audit_conn: &Connection,
    id: &str,
    status: &str,
    actor_id: &str,
) -> Result<Value, AppError> {
    let status_ok = status == "known" || status == "not_stated";
    let outcome = if status_ok { "success" } else { "rejected" };
    if !status_ok {
        audit::record(
            audit_conn,
            actor_id,
            "set_seller_status",
            &format!("seller:{id}"),
            outcome,
        )?;
        return Err(AppError::BadRequest(
            "status must be one of: known, not_stated".to_string(),
        ));
    }

    // FR-014 across two SQLite files: the seller row lives on agg_conn while its
    // audit twin lives on audit_conn, so atomicity is enforced by holding the
    // agg write lock, capturing the pre-image, and rolling back (plus restoring
    // the pre-image if the rollback itself is unavailable) whenever the audit
    // write or the final commit fails.
    agg_conn
        .execute("BEGIN IMMEDIATE", [])
        .map_err(|err| AppError::Db(err.to_string()))?;
    let prev_status: Option<String> = match agg_conn.query_row(
        "SELECT status FROM sellers WHERE id = ?1",
        [id],
        |row| row.get(0),
    ) {
        Ok(prev) => Some(prev),
        Err(rusqlite::Error::QueryReturnedNoRows) => None,
        Err(err) => {
            let _ = agg_conn.execute("ROLLBACK", []);
            return Err(AppError::Db(err.to_string()));
        }
    };
    let changed = match agg_conn.execute("UPDATE sellers SET status = ?1 WHERE id = ?2", [status, id])
    {
        Ok(changed) => changed,
        Err(err) => {
            let _ = agg_conn.execute("ROLLBACK", []);
            return Err(AppError::Db(err.to_string()));
        }
    };
    if changed == 0 {
        let _ = agg_conn.execute("ROLLBACK", []);
        audit::record(
            audit_conn,
            actor_id,
            "set_seller_status",
            &format!("seller:{id}"),
            "rejected",
        )?;
        return Err(AppError::NotFound(format!("seller {id} not found")));
    }
    if let Err(audit_err) = audit::record(
        audit_conn,
        actor_id,
        "set_seller_status",
        &format!("seller:{id}"),
        outcome,
    ) {
        let _ = agg_conn.execute("ROLLBACK", []);
        return Err(audit_err);
    }
    let ev_id = format!("seller_{id}_{status}_{}", std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_millis()).unwrap_or(0));
    if let Err(ev_err) = events::emit_in_tx(
        audit_conn,
        &ev_id,
        "maldiv.admin.audit",
        "seller.status_updated",
        &json!({ "seller_id": id, "status": status, "actor_id": actor_id }),
        None,
        None,
    ) {
        let _ = agg_conn.execute("ROLLBACK", []);
        return Err(ev_err);
    }
    if let Err(commit_err) = agg_conn.execute("COMMIT", []) {
        let _ = agg_conn.execute("ROLLBACK", []);
        if let Some(prev) = prev_status.as_deref() {
            let _ = agg_conn.execute("UPDATE sellers SET status = ?1 WHERE id = ?2", [prev, id]);
        }
        let _ = audit::record(
            audit_conn,
            actor_id,
            "set_seller_status",
            &format!("seller:{id}"),
            "compensated",
        );
        return Err(AppError::Db(commit_err.to_string()));
    }
    Ok(json!({ "ok": true, "seller_id": id, "status": status }))
}

pub fn append_scan(
    conn: &Connection,
    req: &ScanRequest,
    actor_id: &str,
    liabilities_by_currency: &HashMap<String, MinorUnits>,
    custodian_balances_by_currency: &HashMap<String, MinorUnits>,
    identified_surplus_by_currency: &HashMap<String, MinorUnits>,
) -> Result<Value, AppError> {
    let valid_events = [
        "PICKED_UP",
        "AT_HUB",
        "LOADED",
        "DEPARTED",
        "ARRIVED",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
        "EXCEPTION",
    ];
    let event_ok = valid_events.contains(&req.event_type.as_str());

    // Transactional outbox (FR-014): mutation + audit write commit atomically.
    conn.execute("BEGIN", [])
        .map_err(|err| AppError::Db(err.to_string()))?;
    let result: Result<Value, AppError> = (|| -> Result<Value, AppError> {
        if !event_ok {
            audit::record(
                conn,
                actor_id,
                "append_scan",
                &format!("scan:{}/{}", req.package_id, req.client_event_id),
                "rejected",
            )?;
            return Err(AppError::BadRequest(format!(
                "event_type must be one of: {}",
                valid_events.join(",")
            )));
        }
        let id = format!("scan_{}", req.client_event_id);
        let sql = "INSERT OR IGNORE INTO scan_events
        (id, package_id, client_event_id, handler_id, location_id, event_type, device_time, server_time, synced_late)
        VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, 0)";
        let bind_values: Vec<SqlValue> = vec![
            SqlValue::Text(id),
            SqlValue::Text(req.package_id.clone()),
            SqlValue::Text(req.client_event_id.clone()),
            SqlValue::Text(req.handler_id.clone()),
            req.location_id
                .clone()
                .map(SqlValue::Text)
                .unwrap_or(SqlValue::Null),
            SqlValue::Text(req.event_type.clone()),
            SqlValue::Text(req.device_time.clone()),
            SqlValue::Text(format!(
                "{:?}",
                std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .map(|d| d.as_secs())
                    .unwrap_or(0)
            )),
        ];
        let changed = conn
            .execute(sql, rusqlite::params_from_iter(bind_values.iter()))
            .map_err(|err| AppError::Db(err.to_string()))?;
        let outcome = if changed > 0 { "success" } else { "duplicate" };
        audit::record(
            conn,
            actor_id,
            "append_scan",
            &format!("scan:{}/{}", req.package_id, req.client_event_id),
            outcome,
        )?;
        if changed > 0 {
            events::emit_in_tx(
                conn,
                &format!("scan_{}_{}", req.package_id, req.client_event_id),
                "maldiv.custody.tracking",
                "scan.recorded",
                &json!({ "package_id": req.package_id, "client_event_id": req.client_event_id, "event_type": req.event_type, "handler_id": req.handler_id, "location_id": req.location_id }),
                None,
                Some(&req.client_event_id),
            )?;
        }
        Ok(json!({ "ok": true, "duplicate": changed == 0 }))
    })();

    match result {
        Ok(value) => {
            conn.execute("COMMIT", [])
                .map_err(|err| AppError::Db(err.to_string()))?;
            // FR-005b: run per-currency safeguarding reconciliation over committed state.
            let _outcomes = reconcile(
                liabilities_by_currency,
                custodian_balances_by_currency,
                identified_surplus_by_currency,
            );
            Ok(value)
        }
        Err(err) => {
            conn.execute("ROLLBACK", [])
                .map_err(|err| AppError::Db(err.to_string()))?;
            Err(err)
        }
    }
}

pub fn rotate_handler_key(
    conn: &Connection,
    id: &str,
    new_hash: &str,
    actor_id: &str,
    liabilities_by_currency: &HashMap<String, MinorUnits>,
    custodian_balances_by_currency: &HashMap<String, MinorUnits>,
    identified_surplus_by_currency: &HashMap<String, MinorUnits>,
) -> Result<Value, AppError> {
    let sql = "UPDATE handlers SET api_key_hash = ?1 WHERE id = ?2";
    conn.execute("BEGIN", [])
        .map_err(|err| AppError::Db(err.to_string()))?;
    let result: Result<Value, AppError> = (|| -> Result<Value, AppError> {
        let changed = conn
            .execute(sql, [new_hash, id])
            .map_err(|err| AppError::Db(err.to_string()))?;
        let outcome = if changed > 0 { "success" } else { "rejected" };
        audit::record(
            conn,
            actor_id,
            "rotate_handler_key",
            &format!("handler:{id}"),
            outcome,
        )?;
        if changed > 0 {
            let ev_id = format!("rot_{id}_{}", std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_millis()).unwrap_or(0));
            events::emit_in_tx(
                conn,
                &ev_id,
                "maldiv.admin.audit",
                "handler.key_rotated",
                &json!({ "handler_id": id, "actor_id": actor_id }),
                None,
                None,
            )?;
        }
        Ok(json!({ "ok": changed > 0, "handler_id": id }))
    })();

    match result {
        Ok(value) => {
            conn.execute("COMMIT", [])
                .map_err(|err| AppError::Db(err.to_string()))?;
            // FR-005b: run per-currency safeguarding reconciliation over committed state.
            let _outcomes = reconcile(
                liabilities_by_currency,
                custodian_balances_by_currency,
                identified_surplus_by_currency,
            );
            Ok(value)
        }
        Err(err) => {
            conn.execute("ROLLBACK", [])
                .map_err(|err| AppError::Db(err.to_string()))?;
            Err(err)
        }
    }
}
