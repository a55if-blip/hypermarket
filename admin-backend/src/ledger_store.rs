//! Phase 2 Slice 1: immutable, entity-segregated ledger core in tracking.db.
//!
//! Every monetary movement is an append-only journal: `ledger_entries` rows can
//! never be updated or deleted (FR-012), corrections enter only via
//! `reversal_of`, and SQLite triggers enforce the A6 segregation invariant even
//! for raw SQL that bypasses this module.

use std::collections::HashMap;
use std::sync::atomic::{AtomicU64, Ordering};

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

/// Monotonic per-process sequence: time alone is not unique enough for ids
/// (two postings can share a nanosecond, which would collide on the
/// `ledger_entries` primary key).
static JOURNAL_SEQ: AtomicU64 = AtomicU64::new(0);

fn next_journal_id(prefix: &str) -> String {
    let seq = JOURNAL_SEQ.fetch_add(1, Ordering::Relaxed);
    format!("{prefix}_{}_{seq}", epoch_nanos())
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
        CREATE TABLE IF NOT EXISTS ledger_settings (
            key   TEXT PRIMARY KEY,
            value INTEGER NOT NULL
        );
        INSERT OR IGNORE INTO ledger_settings (key, value) VALUES ('commission_bps', 500);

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

/// Read the configured commission rate (basis points). Defaults are seeded by
/// `ensure_ledger_tables`; a missing row is an explicit configuration error.
pub fn get_commission_bps(conn: &Connection) -> Result<u32, AppError> {
    let bps: i64 = conn
        .query_row(
            "SELECT value FROM ledger_settings WHERE key = 'commission_bps'",
            [],
            |row| row.get(0),
        )
        .map_err(|err| match err {
            rusqlite::Error::QueryReturnedNoRows => {
                AppError::Internal("ledger_settings missing commission_bps".to_string())
            }
            other => AppError::Db(other.to_string()),
        })?;
    u32::try_from(bps).map_err(|_| {
        AppError::Internal(format!("commission_bps out of range: {bps}"))
    })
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
    /// The journal this one reverses, if any (payload `reversal_of`).
    reversal_of: Option<&'a str>,
    /// The journal/event that caused this one (envelope `causation_id`).
    causation_id: Option<&'a str>,
}

/// Post a validated journal's rows inside an already-open transaction.
/// Caller owns the transaction boundary (used to compose multi-journal atomics).
fn post_journal_in_tx(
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
            "reversal_of": event_context.reversal_of,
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
    in_immediate_transaction(conn, || {
        post_journal_in_tx(conn, journal_id, accounts, rows, totals, actor_id, event_context)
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
            reversal_of: None,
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
            reversal_of: Some(journal_id),
            causation_id: Some(journal_id),
        },
    )
}

/// HTTP body for POST /api/ledger/commission-splits.
#[derive(Debug, Clone, Deserialize)]
pub struct NewCommissionSplitRequest {
    pub gross_minor: MinorUnits,
    pub escrow_account_id: String,
    pub seller_account_id: String,
    pub clearing_account_id: String,
    pub revenue_account_id: String,
}

fn account_kind(conn: &Connection, account_id: &str) -> Result<String, AppError> {
    conn.query_row(
        "SELECT kind FROM ledger_accounts WHERE id = ?1",
        [account_id],
        |row| row.get(0),
    )
    .map_err(|err| match err {
        rusqlite::Error::QueryReturnedNoRows => {
            AppError::BadRequest(format!("unknown account {account_id}"))
        }
        other => AppError::Db(other.to_string()),
    })
}

fn require_role(
    accounts: &HashMap<String, AccountSnapshot>,
    account_id: &str,
    expected_class: AccountClass,
    label: &str,
) -> Result<(), AppError> {
    let Some(account) = accounts.get(account_id) else {
        return Err(AppError::BadRequest(format!("unknown account {account_id}")));
    };
    if account.class != expected_class {
        return Err(AppError::BadRequest(format!(
            "{label} account {account_id} must have class {}, got {}",
            expected_class.as_str(),
            account.class.as_str()
        )));
    }
    Ok(())
}

/// Post the two-journal commission split atomically (client side + operating side)
/// bridged by a clearing account. The commission rate is read from ledger_settings
/// inside the transaction so it can change without redeploy.
pub fn append_commission_split(
    conn: &Connection,
    req: &NewCommissionSplitRequest,
    actor_id: &str,
) -> Result<Value, AppError> {
    let gross = req.gross_minor;
    let escrow = req.escrow_account_id.trim();
    let seller = req.seller_account_id.trim();
    let clearing = req.clearing_account_id.trim();
    let revenue = req.revenue_account_id.trim();
    if escrow.is_empty() || seller.is_empty() || clearing.is_empty() || revenue.is_empty() {
        return Err(AppError::BadRequest(
            "escrow_account_id, seller_account_id, clearing_account_id, and revenue_account_id are required".to_string(),
        ));
    }

    in_immediate_transaction(conn, || {
        let bps = get_commission_bps(conn)?;
        let split = ledger::split_commission(gross, bps).map_err(ledger_error)?;
        let fee = split.fee;
        let net = split.net;

        // Build J1 (client side): DR escrow gross, CR seller net, CR clearing fee.
        let mut j1_legs: Vec<JournalLeg> = Vec::new();
        j1_legs.push(JournalLeg {
            account_id: escrow.to_string(),
            direction: LegDirection::Debit,
            amount_minor: gross,
        });
        if net > 0 {
            j1_legs.push(JournalLeg {
                account_id: seller.to_string(),
                direction: LegDirection::Credit,
                amount_minor: net,
            });
        }
        if fee > 0 {
            j1_legs.push(JournalLeg {
                account_id: clearing.to_string(),
                direction: LegDirection::Credit,
                amount_minor: fee,
            });
        }

        // Build J2 (operating side): DR clearing fee, CR revenue fee.
        let mut j2_legs: Vec<JournalLeg> = Vec::new();
        if fee > 0 {
            j2_legs.push(JournalLeg {
                account_id: clearing.to_string(),
                direction: LegDirection::Debit,
                amount_minor: fee,
            });
            j2_legs.push(JournalLeg {
                account_id: revenue.to_string(),
                direction: LegDirection::Credit,
                amount_minor: fee,
            });
        }

        // Build posting legs union for journal validation/posting.
        let mut all_legs = j1_legs.clone();
        all_legs.extend(j2_legs.clone());

        // Always validate all four role accounts up front, even when a zero-amount
        // edge case means one of them is not posted in this split.
        let role_lookup: Vec<JournalLeg> = [escrow, seller, clearing, revenue]
            .into_iter()
            .map(|id| JournalLeg {
                account_id: id.to_string(),
                direction: LegDirection::Debit,
                amount_minor: 1,
            })
            .collect();
        let role_accounts = load_accounts(conn, &role_lookup)?;
        for id in [escrow, seller, clearing, revenue] {
            if !role_accounts.contains_key(id) {
                return Err(AppError::BadRequest(format!("unknown account {id}")));
            }
        }
        require_role(&role_accounts, escrow, AccountClass::ClientLiability, "escrow")?;
        require_role(&role_accounts, seller, AccountClass::ClientLiability, "seller")?;
        require_role(&role_accounts, clearing, AccountClass::Clearing, "clearing")?;
        require_role(&role_accounts, revenue, AccountClass::Operating, "revenue")?;
        let rev_kind = account_kind(conn, revenue)?;
        if rev_kind != "revenue" {
            return Err(AppError::BadRequest(format!(
                "revenue account {revenue} must have kind revenue, got {rev_kind}"
            )));
        }

        let accounts = load_accounts(conn, &all_legs)?;
        for leg in &all_legs {
            if !accounts.contains_key(&leg.account_id) {
                return Err(AppError::BadRequest(format!("unknown account {}", leg.account_id)));
            }
        }

        // Pure validation before any write.
        let j1_totals = validate_journal(&j1_legs, &accounts).map_err(ledger_error)?;
        let j2_totals = if !j2_legs.is_empty() {
            Some(validate_journal(&j2_legs, &accounts).map_err(ledger_error)?)
        } else {
            None
        };

        let nanos = epoch_nanos();
        let client_journal_id = format!("jrn_{nanos}");
        let j1_rows: Vec<JournalRow> = j1_legs
            .iter()
            .map(|leg| (leg.account_id.clone(), leg.direction, leg.amount_minor, None))
            .collect();
        post_journal_in_tx(
            conn,
            &client_journal_id,
            &accounts,
            &j1_rows,
            j1_totals,
            actor_id,
            JournalEventContext {
                action: "append_journal",
                reversal_of: None,
                causation_id: None,
            },
        )?;

        let mut operating_journal_id: Option<String> = None;
        if let Some(j2_totals) = j2_totals {
            let op_id = format!("jrnc_{nanos}");
            let j2_rows: Vec<JournalRow> = j2_legs
                .iter()
                .map(|leg| (leg.account_id.clone(), leg.direction, leg.amount_minor, None))
                .collect();
            post_journal_in_tx(
                conn,
                &op_id,
                &accounts,
                &j2_rows,
                j2_totals,
                actor_id,
                JournalEventContext {
                    action: "append_journal",
                    reversal_of: None,
                    causation_id: Some(client_journal_id.as_str()),
                },
            )?;
            operating_journal_id = Some(op_id);
        }

        Ok(json!({
            "ok": true,
            "gross_minor": gross,
            "fee_minor": fee,
            "net_minor": net,
            "client_journal_id": client_journal_id,
            "operating_journal_id": operating_journal_id,
        }))
    })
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
