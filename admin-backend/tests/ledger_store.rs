use std::{
    fs,
    path::PathBuf,
    sync::atomic::{AtomicU64, Ordering},
};

use admin_backend::ledger::{self, JournalLeg, LedgerError, LegDirection};
use admin_backend::ledger_store::{self, NewAccountRequest};
use rusqlite::Connection;

static COUNTER: AtomicU64 = AtomicU64::new(0);

struct TestDb {
    conn: Connection,
    path: PathBuf,
}

impl Drop for TestDb {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.path);
    }
}

fn test_db() -> TestDb {
    let workspace_root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .expect("crate has a parent workspace")
        .to_path_buf();
    let seq = COUNTER.fetch_add(1, Ordering::Relaxed);
    let path = std::env::temp_dir().join(format!(
        "admin-backend-ledger-{}-{seq}-tracking.db",
        std::process::id()
    ));
    fs::copy(workspace_root.join("tracking/tracking.db"), &path).expect("copy tracking db");
    let conn = Connection::open(&path).expect("open tracking copy");
    admin_backend::audit::ensure_audit_table(&conn).expect("audit table");
    ledger_store::ensure_ledger_tables(&conn).expect("ledger tables");
    TestDb { conn, path }
}

fn account(conn: &Connection, id: &str, entity: &str, class: &str, currency: &str) {
    let req = NewAccountRequest {
        id: id.to_string(),
        legal_entity: entity.to_string(),
        kind: "asset".to_string(),
        class: class.to_string(),
        currency: currency.to_string(),
    };
    ledger_store::create_account(conn, &req, "actor_test").expect("create account");
}

fn leg(account_id: &str, direction: LegDirection, amount: i128) -> JournalLeg {
    JournalLeg {
        account_id: account_id.to_string(),
        direction,
        amount_minor: amount,
    }
}

fn entry_count(conn: &Connection) -> i64 {
    conn.query_row("SELECT COUNT(*) FROM ledger_entries", [], |r| r.get(0))
        .expect("entry count")
}

fn audit_count(conn: &Connection, action: &str) -> i64 {
    conn.query_row(
        "SELECT COUNT(*) FROM admin_audit WHERE action = ?1",
        [action],
        |r| r.get(0),
    )
    .expect("audit count")
}

fn raw_insert(
    conn: &Connection,
    id: &str,
    journal_id: &str,
    account_id: &str,
    direction: &str,
    amount: i64,
) -> rusqlite::Result<usize> {
    conn.execute(
        "INSERT INTO ledger_entries
           (id, journal_id, account_id, direction, amount_minor, currency, reversal_of, created_at)
         VALUES (?1, ?2, ?3, ?4, ?5, 'MVR', NULL, '2026-12-06T00:00:00Z')",
        rusqlite::params![id, journal_id, account_id, direction, amount],
    )
}

#[test]
fn balanced_journal_posts_entries_and_audit_atomically() {
    let db = test_db();
    account(&db.conn, "cl_mvr", "mal_dev", "client_liability", "MVR");
    account(&db.conn, "cust_mvr", "mal_dev", "custodian", "MVR");

    let legs = [
        leg("cust_mvr", LegDirection::Debit, 10_000),
        leg("cl_mvr", LegDirection::Credit, 10_000),
    ];
    let out = ledger_store::append_journal(&db.conn, &legs, "actor_test").expect("post journal");
    assert_eq!(out["ok"], true);
    assert_eq!(out["entries"], 2);
    assert_eq!(out["debits_minor"], 10_000);
    assert_eq!(out["credits_minor"], 10_000);
    assert_eq!(entry_count(&db.conn), 2);
    assert_eq!(audit_count(&db.conn, "append_journal"), 1);
}

#[test]
fn unbalanced_journal_is_rejected_without_writes() {
    let db = test_db();
    account(&db.conn, "cl_mvr", "mal_dev", "client_liability", "MVR");
    account(&db.conn, "cust_mvr", "mal_dev", "custodian", "MVR");

    let legs = [
        leg("cust_mvr", LegDirection::Debit, 100),
        leg("cl_mvr", LegDirection::Credit, 50),
    ];
    let err = ledger_store::append_journal(&db.conn, &legs, "actor_test")
        .expect_err("unbalanced must be rejected");
    assert!(err.to_string().contains("debit"), "{err}");
    assert_eq!(entry_count(&db.conn), 0);
    assert_eq!(audit_count(&db.conn, "append_journal"), 0);
}

#[test]
fn a6_client_liability_and_operating_cannot_share_a_journal() {
    let db = test_db();
    account(&db.conn, "cl_mvr", "mal_dev", "client_liability", "MVR");
    account(&db.conn, "op_mvr", "mal_dev", "operating", "MVR");

    let legs = [
        leg("op_mvr", LegDirection::Debit, 500),
        leg("cl_mvr", LegDirection::Credit, 500),
    ];
    let err = ledger_store::append_journal(&db.conn, &legs, "actor_test")
        .expect_err("A6 mix must be rejected");
    assert!(err.to_string().contains("A6"), "{err}");
    assert_eq!(entry_count(&db.conn), 0);
}

#[test]
fn a6_is_enforced_by_sqlite_trigger_even_for_raw_sql() {
    let db = test_db();
    account(&db.conn, "cl_mvr", "mal_dev", "client_liability", "MVR");
    account(&db.conn, "op_mvr", "mal_dev", "operating", "MVR");

    raw_insert(&db.conn, "e1", "j_raw", "cl_mvr", "credit", 100).expect("first leg");
    let err = raw_insert(&db.conn, "e2", "j_raw", "op_mvr", "debit", 100)
        .expect_err("trigger must abort the mixing leg");
    assert!(err.to_string().contains("A6"), "{err}");
}

#[test]
fn a6_cross_entity_journal_is_rejected_in_rust_and_sqlite() {
    let db = test_db();
    account(&db.conn, "md_mvr", "mal_dev", "custodian", "MVR");
    account(&db.conn, "wz_mvr", "wazan", "custodian", "MVR");

    let legs = [
        leg("md_mvr", LegDirection::Debit, 100),
        leg("wz_mvr", LegDirection::Credit, 100),
    ];
    let err = ledger_store::append_journal(&db.conn, &legs, "actor_test")
        .expect_err("cross-entity must be rejected");
    assert!(err.to_string().contains("legal entities"), "{err}");

    raw_insert(&db.conn, "e1", "j_ent", "md_mvr", "debit", 100).expect("first leg");
    let err = raw_insert(&db.conn, "e2", "j_ent", "wz_mvr", "credit", 100)
        .expect_err("trigger must abort the cross-entity leg");
    assert!(err.to_string().contains("A6"), "{err}");
}

#[test]
fn posted_entries_are_append_only_fr012() {
    let db = test_db();
    account(&db.conn, "cl_mvr", "mal_dev", "client_liability", "MVR");
    account(&db.conn, "cust_mvr", "mal_dev", "custodian", "MVR");
    let legs = [
        leg("cust_mvr", LegDirection::Debit, 100),
        leg("cl_mvr", LegDirection::Credit, 100),
    ];
    ledger_store::append_journal(&db.conn, &legs, "actor_test").expect("post journal");
    let entry_id: String = db
        .conn
        .query_row("SELECT id FROM ledger_entries LIMIT 1", [], |r| r.get(0))
        .expect("entry id");

    let err = db
        .conn
        .execute("UPDATE ledger_entries SET amount_minor = 1 WHERE id = ?1", [&entry_id])
        .expect_err("UPDATE must be blocked");
    assert!(err.to_string().contains("FR-012"), "{err}");

    let err = db
        .conn
        .execute("DELETE FROM ledger_entries WHERE id = ?1", [&entry_id])
        .expect_err("DELETE must be blocked");
    assert!(err.to_string().contains("FR-012"), "{err}");
    assert_eq!(entry_count(&db.conn), 2);
}

#[test]
fn reversal_mirrors_original_exactly_and_nets_to_zero() {
    let db = test_db();
    account(&db.conn, "cl_mvr", "mal_dev", "client_liability", "MVR");
    account(&db.conn, "cust_mvr", "mal_dev", "custodian", "MVR");
    let legs = [
        leg("cust_mvr", LegDirection::Debit, 7_500),
        leg("cl_mvr", LegDirection::Credit, 7_500),
    ];
    let out = ledger_store::append_journal(&db.conn, &legs, "actor_test").expect("post journal");
    let journal_id = out["journal_id"].as_str().expect("journal id").to_string();

    let rev = ledger_store::append_reversal(&db.conn, &journal_id, "actor_test")
        .expect("post reversal");
    assert_eq!(rev["entries"], 2);

    // Net of debits minus credits across the whole ledger is exactly zero.
    let net: i64 = db
        .conn
        .query_row(
            "SELECT COALESCE(SUM(CASE direction WHEN 'debit' THEN amount_minor ELSE -amount_minor END), 0)
               FROM ledger_entries",
            [],
            |r| r.get(0),
        )
        .expect("net");
    assert_eq!(net, 0);

    // Every reversal leg points at the entry it mirrors.
    let linked: i64 = db
        .conn
        .query_row(
            "SELECT COUNT(*) FROM ledger_entries WHERE reversal_of IS NOT NULL",
            [],
            |r| r.get(0),
        )
        .expect("linked reversals");
    assert_eq!(linked, 2);

    // A journal can be reversed at most once.
    let err = ledger_store::append_reversal(&db.conn, &journal_id, "actor_test")
        .expect_err("double reversal must be rejected");
    assert!(err.to_string().contains("already reversed"), "{err}");
}

#[test]
fn currency_conflict_is_rejected() {
    let db = test_db();
    account(&db.conn, "cl_mvr", "mal_dev", "client_liability", "MVR");
    account(&db.conn, "cust_usd", "mal_dev", "custodian", "USD");

    let legs = [
        leg("cust_usd", LegDirection::Debit, 100),
        leg("cl_mvr", LegDirection::Credit, 100),
    ];
    let err = ledger_store::append_journal(&db.conn, &legs, "actor_test")
        .expect_err("multi-currency journal must be rejected");
    assert!(err.to_string().contains("currenc"), "{err}");
}

#[test]
fn unknown_account_and_non_positive_amounts_are_rejected() {
    let db = test_db();
    account(&db.conn, "cl_mvr", "mal_dev", "client_liability", "MVR");
    account(&db.conn, "cust_mvr", "mal_dev", "custodian", "MVR");

    let unknown = [
        leg("cust_mvr", LegDirection::Debit, 100),
        leg("does_not_exist", LegDirection::Credit, 100),
    ];
    let err = ledger_store::append_journal(&db.conn, &unknown, "actor_test")
        .expect_err("unknown account must be rejected");
    assert!(err.to_string().contains("unknown account"), "{err}");

    let negative = [
        leg("cust_mvr", LegDirection::Debit, -100),
        leg("cl_mvr", LegDirection::Credit, -100),
    ];
    let err = ledger_store::append_journal(&db.conn, &negative, "actor_test")
        .expect_err("non-positive amounts must be rejected");
    assert!(err.to_string().contains("positive"), "{err}");
}

#[test]
fn dispatch_journal_phase_walks_the_3_6_9_lifecycle() {
    assert_eq!(
        ledger::dispatch_journal_phase(ledger::MASK_INTENT_HARVEST, 5, 5),
        Ok(ledger::MASK_ACTION_CONSERVE)
    );
    assert_eq!(
        ledger::dispatch_journal_phase(ledger::MASK_ACTION_CONSERVE, 5, 5),
        Ok(ledger::MASK_VOID_DISSOLVE)
    );
    assert_eq!(
        ledger::dispatch_journal_phase(ledger::MASK_ACTION_CONSERVE, 5, 4),
        Err(LedgerError::DebitCreditMismatch {
            debits: 5,
            credits: 4
        })
    );
    assert_eq!(
        ledger::dispatch_journal_phase(ledger::MASK_VOID_DISSOLVE, 5, 5),
        Ok(0x0)
    );
    assert_eq!(
        ledger::dispatch_journal_phase(0x1, 5, 5),
        Err(LedgerError::Overflow)
    );
}
