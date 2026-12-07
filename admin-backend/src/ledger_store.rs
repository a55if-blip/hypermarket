//! Phase 2 Slice 1: immutable, entity-segregated ledger core in tracking.db.
//!
//! Every monetary movement is an append-only journal: `ledger_entries` rows can
//! never be updated or deleted (FR-012), corrections enter only via
//! `reversal_of`, and SQLite triggers enforce the A6 segregation invariant even
//! for raw SQL that bypasses this module.

use std::collections::HashMap;

use rusqlite::Connection;
use serde::Deserialize;
use serde_json::{Value, json};

use crate::{
    audit,
    error::AppError,
    events,
    ledger::{
        self, AccountClass, AccountSnapshot, JournalLeg, LegDirection, LegalEntity, MinorUnits,
        validate_journal,
    },
    store::in_immediate_transaction,
};

const VALID_KINDS: [&str; 5] = ["asset", "liability", "revenue", "expense", "equity"];

#[derive(Debug, Clone, Deserialize)]
pub struct NewAccountRequest {
    pub id: String,
    pub legal_entity: String,
    pub kind: String,
    pub class: String,
    pub currency: String,
}

/// HTTP body for POST /api/ledger/journals.
#[derive(Debug, Clone, Deserialize)]
pub struct NewJournalRequest {
    pub legs: Vec<NewLegRequest>,
}

/// One posting leg as received over HTTP (direction is text: debit|credit).
#[derive(Debug, Clone, Deserialize)]
pub struct NewLegRequest {
    pub account_id: String,
    pub direction: String,
    pub amount_minor: MinorUnits,
}

impl NewJournalRequest {
    /// Map HTTP legs onto the validated domain type, or reject the direction.
    pub fn to_legs(&self) -> Result<Vec<JournalLeg>, AppError> {
        self.legs
            .iter()
            .map(|leg| {
                let direction = match leg.direction.trim() {
                    "debit" => LegDirection::Debit,
                    "credit" => LegDirection::Credit,
                    other => {
                        return Err(AppError::BadRequest(format!(
                            "direction must be debit or credit, got {other}"
                        )))
                    }
                };
                Ok(JournalLeg {
                    account_id: leg.account_id.clone(),
                    direction,
                    amount_minor: leg.amount_minor,
                })
            })
            .collect()
    }
}

fn now_epoch_str() -> String {
    let secs = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    format!("{secs}-Z")
}

fn epoch_nanos() -> u128 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0)
}

fn ledger_error(err: ledger::LedgerError) -> AppError {
    AppError::BadRequest(err.to_string())
}

/// Create the ledger tables and schema-level guards. Idempotent.
pub fn ensure_ledger_tables(conn: &Connection) -> Result<(), AppError> {
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS ledger_accounts (
            id            TEXT PRIMARY KEY,
            legal_entity  TEXT NOT NULL CHECK (legal_entity IN ('mal_dev','wazan')),
            kind          TEXT NOT NULL CHECK (kind IN ('asset','liability','revenue','expense','equity')),
            class         TEXT NOT NULL CHECK (class IN ('client_liability','custodian','operating','clearing')),
            currency      TEXT NOT NULL,
            created_at    TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS ledger_entries (
            id            TEXT PRIMARY KEY,
            journal_id    TEXT NOT NULL,
            account_id    TEXT NOT NULL REFERENCES ledger_accounts(id),
            direction     TEXT NOT NULL CHECK (direction IN ('debit','credit')),
            amount_minor  INTEGER NOT NULL CHECK (amount_minor > 0),
            currency      TEXT NOT NULL,
            reversal_of   TEXT REFERENCES ledger_entries(id),
            created_at    TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_ledger_entries_journal ON ledger_entries(journal_id);
        CREATE INDEX IF NOT EXISTS idx_ledger_entries_account ON ledger_entries(account_id);

        -- A6: one journal may never mix client_liability with operating money,
        -- nor span the mal_dev and wazan legal entities. Enforced here so raw
        -- SQL cannot bypass the Rust validator.
        CREATE TRIGGER IF NOT EXISTS trg_ledger_entries_a6_class
        BEFORE INSERT ON ledger_entries
        BEGIN
            SELECT RAISE(ABORT, 'A6: client_liability cannot mix with operating')
            WHERE (
                SELECT COUNT(DISTINCT cls) FROM (
                    SELECT a.class AS cls
                      FROM ledger_entries e
                      JOIN ledger_accounts a ON a.id = e.account_id
                     WHERE e.journal_id = NEW.journal_id
                    UNION
                    SELECT a2.class FROM ledger_accounts a2 WHERE a2.id = NEW.account_id
                )
                WHERE cls IN ('client_liability','operating')
            ) > 1;
            SELECT RAISE(ABORT, 'A6: journal cannot span legal entities')
            WHERE (
                SELECT COUNT(DISTINCT ent) FROM (
                    SELECT a.legal_entity AS ent
                      FROM ledger_entries e
                      JOIN ledger_accounts a ON a.id = e.account_id
                     WHERE e.journal_id = NEW.journal_id
                    UNION
                    SELECT a2.legal_entity FROM ledger_accounts a2 WHERE a2.id = NEW.account_id
                )
            ) > 1;
        END;

        -- FR-012: posted entries are immutable; corrections post a reversal.
        CREATE TRIGGER IF NOT EXISTS trg_ledger_entries_no_update
        BEFORE UPDATE ON ledger_entries
        BEGIN
            SELECT RAISE(ABORT, 'FR-012: ledger_entries is append-only; post reversal_of');
        END;
        CREATE TRIGGER IF NOT EXISTS trg_ledger_entries_no_delete
        BEFORE DELETE ON ledger_entries
        BEGIN
            SELECT RAISE(ABORT, 'FR-012: ledger_entries is append-only; post reversal_of');
        END;",
    )
    .map_err(|err| AppError::Db(err.to_string()))?;
    Ok(())
}

/// Register one ledger account inside a single audited transaction.
pub fn create_account(
    conn: &Connection,
    req: &NewAccountRequest,
    actor_id: &str,
) -> Result<Value, AppError> {
    let id = req.id.trim();
    let currency = req.currency.trim();
    if id.is_empty() || currency.is_empty() {
        return Err(AppError::BadRequest(
            "id and currency must be non-empty".to_string(),
        ));
    }
    let legal_entity = LegalEntity::parse(req.legal_entity.trim()).ok_or_else(|| {
        AppError::BadRequest("legal_entity must be one of: mal_dev, wazan".to_string())
    })?;
    let class = AccountClass::parse(req.class.trim()).ok_or_else(|| {
        AppError::BadRequest(
            "class must be one of: client_liability, custodian, operating, clearing".to_string(),
        )
    })?;
    let kind = req.kind.trim();
    if !VALID_KINDS.contains(&kind) {
        return Err(AppError::BadRequest(format!(
            "kind must be one of: {}",
            VALID_KINDS.join(",")
        )));
    }

    in_immediate_transaction(conn, || {
        conn.execute(
            "INSERT INTO ledger_accounts (id, legal_entity, kind, class, currency, created_at)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6)",
            [
                id,
                legal_entity.as_str(),
                kind,
                class.as_str(),
                currency,
                &now_epoch_str(),
            ],
        )
        .map_err(|err| AppError::Db(err.to_string()))?;
        audit::record(
            conn,
            actor_id,
            "create_ledger_account",
            &format!("ledger_account:{id}"),
            "success",
        )?;
        let event_id = format!("ledger_account_created_{id}_{}", epoch_nanos());
        events::emit_in_tx(
            conn,
            &event_id,
            "maldiv.ledger",
            "ledger.account_created",
            &json!({
                "account_id": id,
                "legal_entity": legal_entity.as_str(),
                "kind": kind,
                "class": class.as_str(),
                "currency": currency,
                "actor_id": actor_id,
            }),
            Some(id),
            None,
        )?;
        Ok(json!({
            "ok": true,
            "account": {
                "id": id,
                "legal_entity": legal_entity.as_str(),
                "kind": kind,
                "class": class.as_str(),
                "currency": currency,
            }
        }))
    })
}

fn load_accounts(
    conn: &Connection,
    legs: &[JournalLeg],
) -> Result<HashMap<String, AccountSnapshot>, AppError> {
    let mut accounts = HashMap::new();
    let mut stmt = conn
        .prepare("SELECT legal_entity, class, currency FROM ledger_accounts WHERE id = ?1")
        .map_err(|err| AppError::Db(err.to_string()))?;
    for leg in legs {
        if accounts.contains_key(&leg.account_id) {
            continue;
        }
        let row = stmt.query_row([&leg.account_id], |row| {
            Ok((
                row.get::<_, String>(0)?,
                row.get::<_, String>(1)?,
                row.get::<_, String>(2)?,
            ))
        });
        match row {
            Ok((entity, class, currency)) => {
                let legal_entity = LegalEntity::parse(&entity)
                    .ok_or_else(|| AppError::Internal(format!("invalid legal_entity {entity}")))?;
                let class = AccountClass::parse(&class)
                    .ok_or_else(|| AppError::Internal(format!("invalid account class {class}")))?;
                accounts.insert(
                    leg.account_id.clone(),
                    AccountSnapshot {
                        legal_entity,
                        class,
                        currency,
                    },
                );
            }
            // Leave absent so the pure validator reports UnknownAccount.
            Err(rusqlite::Error::QueryReturnedNoRows) => {}
            Err(err) => return Err(AppError::Db(err.to_string())),
        }
    }
    Ok(accounts)
}

type JournalRow = (String, LegDirection, MinorUnits, Option<String>);

#[derive(Clone, Copy)]
struct JournalEventContext<'a> {
    action: &'a str,
    causation_id: Option<&'a str>,
}

fn post_journal(
    conn: &Connection,
    journal_id: &str,
    accounts: &HashMap<String, AccountSnapshot>,
    rows: &[JournalRow],
    totals: ledger::JournalTotals,
    actor_id: &str,
    event_context: JournalEventContext<'_>,
) -> Result<Value, AppError> {
    let debits = ledger::to_sqlite_i64(totals.debits).map_err(ledger_error)?;
    let credits = ledger::to_sqlite_i64(totals.credits).map_err(ledger_error)?;
    in_immediate_transaction(conn, || {
        for (index, (account_id, direction, amount, reversal_of)) in rows.iter().enumerate() {
            let account = accounts
                .get(account_id)
                .ok_or_else(|| AppError::BadRequest("unknown account".to_string()))?;
            let amount_i64 = ledger::to_sqlite_i64(*amount).map_err(ledger_error)?;
            conn.execute(
                "INSERT INTO ledger_entries
                   (id, journal_id, account_id, direction, amount_minor, currency, reversal_of, created_at)
                 VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)",
                rusqlite::params![
                    format!("{journal_id}:{index}"),
                    journal_id,
                    account_id,
                    direction.as_str(),
                    amount_i64,
                    account.currency,
                    reversal_of,
                    now_epoch_str(),
                ],
            )
            .map_err(|err| AppError::Db(err.to_string()))?;
        }
        audit::record(
            conn,
            actor_id,
            event_context.action,
            &format!("journal:{journal_id}"),
            "success",
        )?;
        let event_type = if event_context.action == "append_reversal" {
            "ledger.journal_reversed"
        } else {
            "ledger.journal_posted"
        };
        let event_id = format!("{event_type}_{journal_id}");
        events::emit_in_tx(
            conn,
            &event_id,
            "maldiv.ledger",
            event_type,
            &json!({
                "journal_id": journal_id,
                "entries": rows.len(),
                "debits_minor": debits,
                "credits_minor": credits,
                "reversal_of": event_context.causation_id,
                "actor_id": actor_id,
            }),
            Some(journal_id),
            event_context.causation_id,
        )?;
        Ok(json!({
            "ok": true,
            "journal_id": journal_id,
            "entries": rows.len(),
            "debits_minor": debits,
            "credits_minor": credits,
        }))
    })
}

/// Post one balanced journal: pure validation first (A3, A6, i64 bounds), then a
/// single `BEGIN IMMEDIATE` transaction carrying the entries and their audit twin.
pub fn append_journal(
    conn: &Connection,
    legs: &[JournalLeg],
    actor_id: &str,
) -> Result<Value, AppError> {
    let accounts = load_accounts(conn, legs)?;
    let totals = validate_journal(legs, &accounts).map_err(ledger_error)?;
    let journal_id = format!("jrn_{}", epoch_nanos());
    let rows: Vec<JournalRow> = legs
        .iter()
        .map(|leg| {
            (
                leg.account_id.clone(),
                leg.direction,
                leg.amount_minor,
                None,
            )
        })
        .collect();
    post_journal(
        conn,
        &journal_id,
        &accounts,
        &rows,
        totals,
        actor_id,
        JournalEventContext {
            action: "append_journal",
            causation_id: None,
        },
    )
}

/// Post the exact mirror of a journal (FR-012): directions swap, amounts and
/// accounts are preserved, and every reversal leg records `reversal_of`.
/// A journal can be reversed at most once.
pub fn append_reversal(
    conn: &Connection,
    journal_id: &str,
    actor_id: &str,
) -> Result<Value, AppError> {
    let mut stmt = conn
        .prepare(
            "SELECT id, account_id, direction, amount_minor
               FROM ledger_entries WHERE journal_id = ?1 ORDER BY id",
        )
        .map_err(|err| AppError::Db(err.to_string()))?;
    let originals: Vec<(String, String, String, i64)> = stmt
        .query_map([journal_id], |row| {
            Ok((row.get(0)?, row.get(1)?, row.get(2)?, row.get(3)?))
        })
        .map_err(|err| AppError::Db(err.to_string()))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|err| AppError::Db(err.to_string()))?;
    drop(stmt);
    if originals.is_empty() {
        return Err(AppError::NotFound(format!(
            "journal {journal_id} not found"
        )));
    }
    let already_reversed: i64 = conn
        .query_row(
            "SELECT COUNT(*) FROM ledger_entries
              WHERE reversal_of IN (SELECT id FROM ledger_entries WHERE journal_id = ?1)",
            [journal_id],
            |row| row.get(0),
        )
        .map_err(|err| AppError::Db(err.to_string()))?;
    if already_reversed > 0 {
        return Err(AppError::BadRequest(format!(
            "journal {journal_id} is already reversed"
        )));
    }

    let legs: Vec<JournalLeg> = originals
        .iter()
        .map(|(_, account_id, direction, amount_minor)| JournalLeg {
            account_id: account_id.clone(),
            direction: if direction == "debit" {
                LegDirection::Credit
            } else {
                LegDirection::Debit
            },
            amount_minor: i128::from(*amount_minor),
        })
        .collect();
    let accounts = load_accounts(conn, &legs)?;
    let totals = validate_journal(&legs, &accounts).map_err(ledger_error)?;
    let reversal_id = format!("rev_{}", epoch_nanos());
    let rows: Vec<JournalRow> = originals
        .iter()
        .zip(legs.iter())
        .map(|((entry_id, _, _, _), leg)| {
            (
                leg.account_id.clone(),
                leg.direction,
                leg.amount_minor,
                Some(entry_id.clone()),
            )
        })
        .collect();
    post_journal(
        conn,
        &reversal_id,
        &accounts,
        &rows,
        totals,
        actor_id,
        JournalEventContext {
            action: "append_reversal",
            causation_id: Some(journal_id),
        },
    )
}

/// All accounts with signed balance (debits − credits) in minor units.
pub fn list_balances(conn: &Connection) -> Result<Value, AppError> {
    let mut stmt = conn
        .prepare(
            "SELECT a.id, a.legal_entity, a.kind, a.class, a.currency,
                    COALESCE(SUM(CASE WHEN e.direction = 'debit'
                                      THEN e.amount_minor ELSE -e.amount_minor END), 0) AS balance,
                    COUNT(e.id) AS entries
               FROM ledger_accounts a
               LEFT JOIN ledger_entries e ON e.account_id = a.id
              GROUP BY a.id
              ORDER BY a.id",
        )
        .map_err(|err| AppError::Db(err.to_string()))?;
    let rows = stmt
        .query_map([], |row| {
            Ok(json!({
                "id": row.get::<_, String>(0)?,
                "legal_entity": row.get::<_, String>(1)?,
                "kind": row.get::<_, String>(2)?,
                "class": row.get::<_, String>(3)?,
                "currency": row.get::<_, String>(4)?,
                "balance_minor": row.get::<_, i64>(5)?,
                "entries": row.get::<_, i64>(6)?,
            }))
        })
        .map_err(|err| AppError::Db(err.to_string()))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|err| AppError::Db(err.to_string()))?;
    Ok(json!({ "accounts": rows, "count": rows.len() }))
}

/// One account with its signed balance, or 404.
pub fn get_account_balance(conn: &Connection, account_id: &str) -> Result<Value, AppError> {
    let row = conn
        .query_row(
            "SELECT a.legal_entity, a.kind, a.class, a.currency, a.created_at,
                    COALESCE(SUM(CASE WHEN e.direction = 'debit'
                                      THEN e.amount_minor ELSE -e.amount_minor END), 0),
                    COUNT(e.id)
               FROM ledger_accounts a
               LEFT JOIN ledger_entries e ON e.account_id = a.id
              WHERE a.id = ?1
              GROUP BY a.id",
            [account_id],
            |row| {
                Ok(json!({
                    "id": account_id,
                    "legal_entity": row.get::<_, String>(0)?,
                    "kind": row.get::<_, String>(1)?,
                    "class": row.get::<_, String>(2)?,
                    "currency": row.get::<_, String>(3)?,
                    "created_at": row.get::<_, String>(4)?,
                    "balance_minor": row.get::<_, i64>(5)?,
                    "entries": row.get::<_, i64>(6)?,
                }))
            },
        )
        .map_err(|err| match err {
            rusqlite::Error::QueryReturnedNoRows => {
                AppError::NotFound(format!("account {account_id} not found"))
            }
            other => AppError::Db(other.to_string()),
        })?;
    Ok(json!({ "account": row }))
}

/// One journal with its legs, totals and reversal state, or 404.
pub fn get_journal(conn: &Connection, journal_id: &str) -> Result<Value, AppError> {
    let mut stmt = conn
        .prepare(
            "SELECT id, account_id, direction, amount_minor, currency, reversal_of, created_at
               FROM ledger_entries WHERE journal_id = ?1 ORDER BY id",
        )
        .map_err(|err| AppError::Db(err.to_string()))?;
    let entries = stmt
        .query_map([journal_id], |row| {
            Ok(json!({
                "id": row.get::<_, String>(0)?,
                "account_id": row.get::<_, String>(1)?,
                "direction": row.get::<_, String>(2)?,
                "amount_minor": row.get::<_, i64>(3)?,
                "currency": row.get::<_, String>(4)?,
                "reversal_of": row.get::<_, Option<String>>(5)?,
                "created_at": row.get::<_, String>(6)?,
            }))
        })
        .map_err(|err| AppError::Db(err.to_string()))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|err| AppError::Db(err.to_string()))?;
    if entries.is_empty() {
        return Err(AppError::NotFound(format!(
            "journal {journal_id} not found"
        )));
    }
    let (debits, credits): (i64, i64) = entries
        .iter()
        .filter(|e| e["reversal_of"].is_null())
        .fold((0, 0), |(d, c), e| {
            let amt = e["amount_minor"].as_i64().unwrap_or(0);
            if e["direction"] == "debit" {
                (d + amt, c)
            } else {
                (d, c + amt)
            }
        });
    let reversed: bool = conn
        .query_row(
            "SELECT COUNT(*) > 0 FROM ledger_entries
              WHERE reversal_of IN (SELECT id FROM ledger_entries WHERE journal_id = ?1)",
            [journal_id],
            |row| row.get(0),
        )
        .map_err(|err| AppError::Db(err.to_string()))?;
    Ok(json!({
        "journal_id": journal_id,
        "entries": entries,
        "debits_minor": debits,
        "credits_minor": credits,
        "reversed": reversed,
    }))
}
