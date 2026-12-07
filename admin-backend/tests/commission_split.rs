use std::{
    fs,
    path::PathBuf,
    sync::atomic::{AtomicU64, Ordering},
};

use admin_backend::ledger_store;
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
        "admin-backend-commission-split-{}-{seq}-tracking.db",
        std::process::id()
    ));
    fs::copy(workspace_root.join("tracking/tracking.db"), &path).expect("copy tracking db");
    let conn = Connection::open(&path).expect("open tracking copy");
    admin_backend::audit::ensure_audit_table(&conn).expect("audit table");
    ledger_store::ensure_ledger_tables(&conn).expect("ledger tables");
    TestDb { conn, path }
}

#[test]
fn ledger_settings_seed_default_commission_bps() {
    let db = test_db();
    let bps = ledger_store::get_commission_bps(&db.conn).expect("read bps");
    assert_eq!(bps, 500);
}

fn account(conn: &Connection, id: &str, entity: &str, kind: &str, class: &str, currency: &str) {
    let req = ledger_store::NewAccountRequest {
        id: id.to_string(),
        legal_entity: entity.to_string(),
        kind: kind.to_string(),
        class: class.to_string(),
        currency: currency.to_string(),
    };
    ledger_store::create_account(conn, &req, "actor_test").expect("create account");
}

fn entry_count(conn: &Connection) -> i64 {
    conn.query_row("SELECT COUNT(*) FROM ledger_entries", [], |r| r.get(0))
        .expect("entry count")
}

fn balance(conn: &Connection, account_id: &str) -> i64 {
    let v = ledger_store::get_account_balance(conn, account_id).expect("balance");
    v["account"]["balance_minor"].as_i64().expect("i64")
}

#[test]
fn commission_split_posts_two_journals_atomically_and_clearing_nets_to_zero() {
    let db = test_db();
    account(&db.conn, "escrow_mv", "mal_dev", "asset", "client_liability", "MVR");
    account(&db.conn, "seller_payable_1", "mal_dev", "liability", "client_liability", "MVR");
    account(&db.conn, "commission_clearing_mv", "mal_dev", "asset", "clearing", "MVR");
    account(&db.conn, "commission_revenue_mv", "mal_dev", "revenue", "operating", "MVR");

    let req = ledger_store::NewCommissionSplitRequest {
        gross_minor: 100_000,
        escrow_account_id: "escrow_mv".to_string(),
        seller_account_id: "seller_payable_1".to_string(),
        clearing_account_id: "commission_clearing_mv".to_string(),
        revenue_account_id: "commission_revenue_mv".to_string(),
    };
    let out = ledger_store::append_commission_split(&db.conn, &req, "actor_test").expect("split");

    assert_eq!(out["ok"], true);
    assert_eq!(out["gross_minor"], 100_000);
    assert_eq!(out["fee_minor"], 5_000);
    assert_eq!(out["net_minor"], 95_000);
    let client_journal = out["client_journal_id"].as_str().expect("client journal");
    let operating_journal = out["operating_journal_id"].as_str().expect("operating journal");
    assert!(client_journal.starts_with("jrn_"));
    assert!(operating_journal.starts_with("jrnc_"));
    assert_ne!(client_journal, operating_journal);

    // J1: DR escrow 100000, CR seller 95000, CR clearing 5000. J2: DR clearing 5000, CR revenue 5000.
    assert_eq!(entry_count(&db.conn), 5);
    assert_eq!(balance(&db.conn, "escrow_mv"), 100_000);
    assert_eq!(balance(&db.conn, "seller_payable_1"), -95_000);
    assert_eq!(balance(&db.conn, "commission_clearing_mv"), 0);
    assert_eq!(balance(&db.conn, "commission_revenue_mv"), -5_000);

    // Two events, J2 caused by J1.
    let (j1_causation,): (Option<String>,) = db.conn.query_row(
        "SELECT causation_id FROM events WHERE event_type='ledger.journal_posted' AND correlation_id=?1",
        [client_journal],
        |r| Ok((r.get(0)?,)),
    ).expect("j1 event");
    let (j2_causation,): (Option<String>,) = db.conn.query_row(
        "SELECT causation_id FROM events WHERE event_type='ledger.journal_posted' AND correlation_id=?1",
        [operating_journal],
        |r| Ok((r.get(0)?,)),
    ).expect("j2 event");
    assert_eq!(j1_causation, None);
    assert_eq!(j2_causation.as_deref(), Some(client_journal));
}

#[test]
fn commission_split_uses_configurable_bps_rate() {
    let db = test_db();
    account(&db.conn, "escrow_mv", "mal_dev", "asset", "client_liability", "MVR");
    account(&db.conn, "seller_payable_1", "mal_dev", "liability", "client_liability", "MVR");
    account(&db.conn, "commission_clearing_mv", "mal_dev", "asset", "clearing", "MVR");
    account(&db.conn, "commission_revenue_mv", "mal_dev", "revenue", "operating", "MVR");
    db.conn
        .execute(
            "UPDATE ledger_settings SET value = 1000 WHERE key = 'commission_bps'",
            [],
        )
        .expect("set bps");

    let req = ledger_store::NewCommissionSplitRequest {
        gross_minor: 100_000,
        escrow_account_id: "escrow_mv".to_string(),
        seller_account_id: "seller_payable_1".to_string(),
        clearing_account_id: "commission_clearing_mv".to_string(),
        revenue_account_id: "commission_revenue_mv".to_string(),
    };
    let out = ledger_store::append_commission_split(&db.conn, &req, "actor_test").expect("split");
    assert_eq!(out["fee_minor"], 10_000);
    assert_eq!(out["net_minor"], 90_000);
    assert_eq!(balance(&db.conn, "commission_revenue_mv"), -10_000);
    assert_eq!(balance(&db.conn, "seller_payable_1"), -90_000);
}

#[test]
fn commission_split_rejects_wrong_class_without_writing_rows() {
    let db = test_db();
    // revenue account wrongly classified as client_liability (not operating)
    account(&db.conn, "escrow_mv", "mal_dev", "asset", "client_liability", "MVR");
    account(&db.conn, "seller_payable_1", "mal_dev", "liability", "client_liability", "MVR");
    account(&db.conn, "commission_clearing_mv", "mal_dev", "asset", "clearing", "MVR");
    account(&db.conn, "commission_revenue_mv", "mal_dev", "liability", "client_liability", "MVR");

    let req = ledger_store::NewCommissionSplitRequest {
        gross_minor: 100_000,
        escrow_account_id: "escrow_mv".to_string(),
        seller_account_id: "seller_payable_1".to_string(),
        clearing_account_id: "commission_clearing_mv".to_string(),
        revenue_account_id: "commission_revenue_mv".to_string(),
    };
    let err = ledger_store::append_commission_split(&db.conn, &req, "actor_test").expect_err("must reject");
    match err {
        admin_backend::error::AppError::BadRequest(msg) => {
            assert!(msg.contains("operating") || msg.contains("revenue") || msg.contains("class"))
        }
        other => panic!("unexpected error: {other:?}"),
    }
    assert_eq!(entry_count(&db.conn), 0);
}

#[test]
fn commission_split_rejects_unknown_account_without_writing_rows() {
    let db = test_db();
    account(&db.conn, "escrow_mv", "mal_dev", "asset", "client_liability", "MVR");
    account(&db.conn, "seller_payable_1", "mal_dev", "liability", "client_liability", "MVR");
    account(&db.conn, "commission_clearing_mv", "mal_dev", "asset", "clearing", "MVR");
    // revenue missing

    let req = ledger_store::NewCommissionSplitRequest {
        gross_minor: 100_000,
        escrow_account_id: "escrow_mv".to_string(),
        seller_account_id: "seller_payable_1".to_string(),
        clearing_account_id: "commission_clearing_mv".to_string(),
        revenue_account_id: "missing".to_string(),
    };
    let err = ledger_store::append_commission_split(&db.conn, &req, "actor_test").expect_err("must reject");
    match err {
        admin_backend::error::AppError::BadRequest(msg) => assert!(msg.contains("unknown")),
        other => panic!("unexpected error: {other:?}"),
    }
    assert_eq!(entry_count(&db.conn), 0);
}

#[test]
fn commission_split_fee_zero_posts_only_client_journal() {
    let db = test_db();
    account(&db.conn, "escrow_mv", "mal_dev", "asset", "client_liability", "MVR");
    account(&db.conn, "seller_payable_1", "mal_dev", "liability", "client_liability", "MVR");
    account(&db.conn, "commission_clearing_mv", "mal_dev", "asset", "clearing", "MVR");
    account(&db.conn, "commission_revenue_mv", "mal_dev", "revenue", "operating", "MVR");
    db.conn.execute(
        "UPDATE ledger_settings SET value = 0 WHERE key = 'commission_bps'",
        [],
    ).expect("set bps");

    let req = ledger_store::NewCommissionSplitRequest {
        gross_minor: 100_000,
        escrow_account_id: "escrow_mv".to_string(),
        seller_account_id: "seller_payable_1".to_string(),
        clearing_account_id: "commission_clearing_mv".to_string(),
        revenue_account_id: "commission_revenue_mv".to_string(),
    };
    let out = ledger_store::append_commission_split(&db.conn, &req, "actor_test").expect("split");
    assert_eq!(out["fee_minor"], 0);
    assert_eq!(out["net_minor"], 100_000);
    assert!(out["client_journal_id"].as_str().is_some());
    assert!(out["operating_journal_id"].is_null());
    // Only J1: DR escrow 100000, CR seller 100000
    assert_eq!(entry_count(&db.conn), 2);
    assert_eq!(balance(&db.conn, "commission_clearing_mv"), 0);
    assert_eq!(balance(&db.conn, "commission_revenue_mv"), 0);
}

#[test]
fn commission_split_full_rate_omits_seller_leg() {
    let db = test_db();
    account(&db.conn, "escrow_mv", "mal_dev", "asset", "client_liability", "MVR");
    account(&db.conn, "seller_payable_1", "mal_dev", "liability", "client_liability", "MVR");
    account(&db.conn, "commission_clearing_mv", "mal_dev", "asset", "clearing", "MVR");
    account(&db.conn, "commission_revenue_mv", "mal_dev", "revenue", "operating", "MVR");
    db.conn.execute(
        "UPDATE ledger_settings SET value = 10000 WHERE key = 'commission_bps'",
        [],
    ).expect("set bps");

    let req = ledger_store::NewCommissionSplitRequest {
        gross_minor: 777,
        escrow_account_id: "escrow_mv".to_string(),
        seller_account_id: "seller_payable_1".to_string(),
        clearing_account_id: "commission_clearing_mv".to_string(),
        revenue_account_id: "commission_revenue_mv".to_string(),
    };
    let out = ledger_store::append_commission_split(&db.conn, &req, "actor_test").expect("split");
    assert_eq!(out["fee_minor"], 777);
    assert_eq!(out["net_minor"], 0);
    // J1: DR escrow 777, CR clearing 777 (no seller leg). J2: DR clearing 777, CR revenue 777.
    assert_eq!(entry_count(&db.conn), 4);
    assert_eq!(balance(&db.conn, "seller_payable_1"), 0);
    assert_eq!(balance(&db.conn, "commission_clearing_mv"), 0);
    assert_eq!(balance(&db.conn, "commission_revenue_mv"), -777);
}

#[test]
fn commission_split_reversal_of_each_journal_mirrors_exactly() {
    let db = test_db();
    account(&db.conn, "escrow_mv", "mal_dev", "asset", "client_liability", "MVR");
    account(&db.conn, "seller_payable_1", "mal_dev", "liability", "client_liability", "MVR");
    account(&db.conn, "commission_clearing_mv", "mal_dev", "asset", "clearing", "MVR");
    account(&db.conn, "commission_revenue_mv", "mal_dev", "revenue", "operating", "MVR");

    let req = ledger_store::NewCommissionSplitRequest {
        gross_minor: 100_000,
        escrow_account_id: "escrow_mv".to_string(),
        seller_account_id: "seller_payable_1".to_string(),
        clearing_account_id: "commission_clearing_mv".to_string(),
        revenue_account_id: "commission_revenue_mv".to_string(),
    };
    let out = ledger_store::append_commission_split(&db.conn, &req, "actor_test").expect("split");
    let client_journal = out["client_journal_id"].as_str().unwrap();
    let operating_journal = out["operating_journal_id"].as_str().unwrap();

    ledger_store::append_reversal(&db.conn, client_journal, "actor_test").expect("reverse j1");
    assert_eq!(balance(&db.conn, "escrow_mv"), 0);
    assert_eq!(balance(&db.conn, "seller_payable_1"), 0);
    // J2 still holds DR clearing 5000 while J1's CR clearing 5000 has been reversed.
    assert_eq!(balance(&db.conn, "commission_clearing_mv"), 5_000);

    ledger_store::append_reversal(&db.conn, operating_journal, "actor_test").expect("reverse j2");
    assert_eq!(balance(&db.conn, "commission_clearing_mv"), 0);
    assert_eq!(balance(&db.conn, "commission_revenue_mv"), 0);
}

#[test]
fn second_commission_split_is_independent() {
    let db = test_db();
    account(&db.conn, "escrow_mv", "mal_dev", "asset", "client_liability", "MVR");
    account(&db.conn, "seller_payable_1", "mal_dev", "liability", "client_liability", "MVR");
    account(&db.conn, "commission_clearing_mv", "mal_dev", "asset", "clearing", "MVR");
    account(&db.conn, "commission_revenue_mv", "mal_dev", "revenue", "operating", "MVR");

    let req = ledger_store::NewCommissionSplitRequest {
        gross_minor: 100_000,
        escrow_account_id: "escrow_mv".to_string(),
        seller_account_id: "seller_payable_1".to_string(),
        clearing_account_id: "commission_clearing_mv".to_string(),
        revenue_account_id: "commission_revenue_mv".to_string(),
    };
    ledger_store::append_commission_split(&db.conn, &req, "actor_test").expect("split 1");
    let out2 = ledger_store::append_commission_split(&db.conn, &req, "actor_test").expect("split 2");
    assert_eq!(out2["ok"], true);
    assert_eq!(balance(&db.conn, "escrow_mv"), 200_000);
    assert_eq!(balance(&db.conn, "seller_payable_1"), -190_000);
    assert_eq!(balance(&db.conn, "commission_clearing_mv"), 0);
    assert_eq!(balance(&db.conn, "commission_revenue_mv"), -10_000);
}

#[test]
fn commission_split_fee_zero_still_validates_clearing_and_revenue_roles() {
    let db = test_db();
    account(&db.conn, "escrow_mv", "mal_dev", "asset", "client_liability", "MVR");
    account(&db.conn, "seller_payable_1", "mal_dev", "liability", "client_liability", "MVR");
    account(&db.conn, "commission_clearing_mv", "mal_dev", "asset", "clearing", "MVR");
    // wrong class/kind for revenue (should be operating revenue)
    account(&db.conn, "commission_revenue_mv", "mal_dev", "asset", "client_liability", "MVR");
    db.conn
        .execute("UPDATE ledger_settings SET value = 0 WHERE key = 'commission_bps'", [])
        .expect("set bps");

    let req = ledger_store::NewCommissionSplitRequest {
        gross_minor: 100_000,
        escrow_account_id: "escrow_mv".to_string(),
        seller_account_id: "seller_payable_1".to_string(),
        clearing_account_id: "commission_clearing_mv".to_string(),
        revenue_account_id: "commission_revenue_mv".to_string(),
    };
    let err = ledger_store::append_commission_split(&db.conn, &req, "actor_test")
        .expect_err("bad revenue role must be rejected even when fee is zero");
    match err {
        admin_backend::error::AppError::BadRequest(msg) => {
            assert!(msg.contains("revenue") || msg.contains("operating") || msg.contains("class"))
        }
        other => panic!("unexpected error: {other:?}"),
    }
    assert_eq!(entry_count(&db.conn), 0);
}
