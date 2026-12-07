//! FR-008: daily provider (PSP/custodian) statement reconciliation.
//!
//! The licensed custodian's daily statement is the external truth; the
//! internal client-liability subledger is the mirror. Reconciliation compares
//! the two per currency through the existing FR-005b `reconcile_currency`
//! invariant — any drift surfaces as ShortfallCriticalAlert or
//! UnexplainedSurplus, never as a silent pass.

use rusqlite::Connection;
use serde::Deserialize;
use serde_json::{Value, json};

use crate::{error::AppError, ledger};

#[derive(Debug, Clone, Deserialize)]
pub struct NewStatementRequest {
    pub provider: String,
    pub statement_date: String,
    pub currency: String,
    pub balance_minor: i64,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ReconcileRequest {
    pub statement_date: String,
    pub provider: Option<String>,
    pub currency: Option<String>,
    #[serde(default)]
    pub identified_surplus_minor: i64,
}

/// Create the statement table. Idempotent.
pub fn ensure_recon_tables(conn: &Connection) -> Result<(), AppError> {
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS psp_statements (
            id             TEXT PRIMARY KEY,
            provider       TEXT NOT NULL,
            statement_date TEXT NOT NULL,
            currency       TEXT NOT NULL,
            balance_minor  INTEGER NOT NULL,
            imported_at    TEXT NOT NULL,
            UNIQUE (provider, statement_date, currency)
        );",
    )
    .map_err(|err| AppError::Db(err.to_string()))?;
    Ok(())
}

fn now_epoch_str() -> String {
    let secs = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    format!("{secs}-Z")
}

/// Import one provider statement line. One per provider/date/currency —
/// a duplicate is rejected so a corrected figure needs an explicit decision.
pub fn import_statement(
    conn: &Connection,
    req: &NewStatementRequest,
) -> Result<Value, AppError> {
    if req.provider.trim().is_empty()
        || req.currency.trim().is_empty()
        || req.statement_date.trim().is_empty()
    {
        return Err(AppError::BadRequest(
            "provider, statement_date and currency must be non-empty".to_string(),
        ));
    }
    let id = format!(
        "psp_{}_{}_{}",
        req.provider.trim(),
        req.statement_date.trim(),
        req.currency.trim()
    );
    let exists: i64 = conn
        .query_row(
            "SELECT COUNT(*) FROM psp_statements WHERE id = ?1",
            [&id],
            |row| row.get(0),
        )
        .map_err(|err| AppError::Db(err.to_string()))?;
    if exists > 0 {
        return Err(AppError::BadRequest(format!(
            "statement already imported for {}/{}/{}",
            req.provider.trim(),
            req.statement_date.trim(),
            req.currency.trim()
        )));
    }
    conn.execute(
        "INSERT INTO psp_statements
            (id, provider, statement_date, currency, balance_minor, imported_at)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6)",
        rusqlite::params![
            id,
            req.provider.trim(),
            req.statement_date.trim(),
            req.currency.trim(),
            req.balance_minor,
            now_epoch_str(),
        ],
    )
    .map_err(|err| AppError::Db(err.to_string()))?;
    Ok(json!({ "ok": true, "statement_id": id }))
}

/// Internal client-liability subledger for one currency: credit-positive
/// (money owed to clients) in exact minor units.
pub fn internal_liabilities(conn: &Connection, currency: &str) -> Result<i64, AppError> {
    conn.query_row(
        "SELECT COALESCE(SUM(CASE WHEN e.direction = 'credit'
                                 THEN e.amount_minor ELSE -e.amount_minor END), 0)
           FROM ledger_entries e
           JOIN ledger_accounts a ON a.id = e.account_id
          WHERE a.class = 'client_liability' AND a.currency = ?1",
        [currency],
        |row| row.get(0),
    )
    .map_err(|err| AppError::Db(err.to_string()))
}

fn outcome_json(outcome: &ledger::ReconOutcome, statement_minor: i64, internal: i64) -> Value {
    let (status, detail) = match outcome {
        ledger::ReconOutcome::Reconciled {
            currency,
            identified_surplus_minor,
        } => (
            "reconciled",
            json!({
                "currency": currency,
                "identified_surplus_minor": identified_surplus_minor.to_string(),
            }),
        ),
        ledger::ReconOutcome::ShortfallCriticalAlert {
            currency,
            liabilities_minor,
            custodian_balance_minor,
        } => (
            "shortfall_critical_alert",
            json!({
                "currency": currency,
                "liabilities_minor": liabilities_minor.to_string(),
                "custodian_balance_minor": custodian_balance_minor.to_string(),
            }),
        ),
        ledger::ReconOutcome::UnexplainedSurplus {
            currency,
            surplus_minor,
            identified_surplus_minor,
        } => (
            "unexplained_surplus",
            json!({
                "currency": currency,
                "surplus_minor": surplus_minor.to_string(),
                "identified_surplus_minor": identified_surplus_minor.to_string(),
            }),
        ),
    };
    json!({
        "status": status,
        "detail": detail,
        "statement_balance_minor": statement_minor,
        "internal_liabilities_minor": internal,
        "drift_minor": statement_minor - internal,
    })
}

/// Reconcile one imported statement against the internal subledger (FR-008).
pub fn reconcile_statement(
    conn: &Connection,
    statement_id: &str,
    identified_surplus_minor: i64,
) -> Result<Value, AppError> {
    let (provider, date, currency, statement_minor): (String, String, String, i64) = conn
        .query_row(
            "SELECT provider, statement_date, currency, balance_minor
               FROM psp_statements WHERE id = ?1",
            [statement_id],
            |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?, row.get(3)?)),
        )
        .map_err(|err| match err {
            rusqlite::Error::QueryReturnedNoRows => AppError::NotFound(format!(
                "statement {statement_id} not found"
            )),
            other => AppError::Db(other.to_string()),
        })?;
    let internal = internal_liabilities(conn, &currency)?;
    let outcome = ledger::reconcile_currency(
        &currency,
        internal as ledger::MinorUnits,
        statement_minor as ledger::MinorUnits,
        identified_surplus_minor as ledger::MinorUnits,
    );
    Ok(json!({
        "provider": provider,
        "statement_date": date,
        "reconciliation": outcome_json(&outcome, statement_minor, internal),
    }))
}

/// Reconcile every statement imported for one date — the daily FR-008 pass.
pub fn reconcile_day(
    conn: &Connection,
    statement_date: &str,
    identified_surplus_minor: i64,
) -> Result<Value, AppError> {
    let ids: Vec<String> = {
        let mut stmt = conn
            .prepare("SELECT id FROM psp_statements WHERE statement_date = ?1 ORDER BY id")
            .map_err(|err| AppError::Db(err.to_string()))?;
        stmt.query_map([statement_date], |row| row.get(0))
            .map_err(|err| AppError::Db(err.to_string()))?
            .collect::<Result<Vec<_>, _>>()
            .map_err(|err| AppError::Db(err.to_string()))?
    };
    let mut results = Vec::with_capacity(ids.len());
    for id in &ids {
        results.push(reconcile_statement(conn, id, identified_surplus_minor)?);
    }
    Ok(json!({
        "statement_date": statement_date,
        "count": results.len(),
        "results": results,
    }))
}
