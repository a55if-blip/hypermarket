use admin_backend::audit;
use admin_backend::ledger::{JournalLeg, LegDirection};
use admin_backend::ledger_store::{
    NewAccountRequest, append_journal, append_reversal, create_account, ensure_ledger_tables,
};
use rusqlite::Connection;
use serde_json::Value;

fn mem() -> Connection {
    let conn = Connection::open_in_memory().unwrap();
    audit::ensure_audit_table(&conn).unwrap();
    ensure_ledger_tables(&conn).unwrap();
    conn
}

fn account(id: &str, kind: &str) -> NewAccountRequest {
    NewAccountRequest {
        id: id.to_string(),
        legal_entity: "wazan".to_string(),
        kind: kind.to_string(),
        class: "operating".to_string(),
        currency: "MVR".to_string(),
    }
}

fn create_operating(conn: &Connection, id: &str, kind: &str) {
    create_account(conn, &account(id, kind), "owner").unwrap();
}

fn scalar_i64(conn: &Connection, sql: &str) -> i64 {
    conn.query_row(sql, [], |r| r.get(0)).unwrap()
}

fn event_payload(conn: &Connection, event_type: &str) -> Value {
    let raw: String = conn
        .query_row(
            "SELECT payload FROM events WHERE event_type=?1 ORDER BY seq DESC LIMIT 1",
            [event_type],
            |r| r.get(0),
        )
        .unwrap();
    serde_json::from_str(&raw).unwrap()
}

#[test]
fn create_account_emits_atomic_ledger_account_event() {
    let conn = mem();
    create_account(&conn, &account("cash", "asset"), "owner").unwrap();

    assert_eq!(
        scalar_i64(
            &conn,
            "SELECT COUNT(*) FROM ledger_accounts WHERE id='cash'"
        ),
        1
    );
    assert_eq!(scalar_i64(&conn, "SELECT COUNT(*) FROM admin_audit"), 1);
    assert_eq!(
        scalar_i64(
            &conn,
            "SELECT COUNT(*) FROM events WHERE event_type='ledger.account_created'"
        ),
        1
    );

    let (event_id, topic, correlation_id, causation_id): (String, String, String, Option<String>) = conn
        .query_row(
            "SELECT event_id, topic, correlation_id, causation_id FROM events WHERE event_type='ledger.account_created'",
            [],
            |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
        )
        .unwrap();
    assert!(!event_id.is_empty());
    assert_eq!(topic, "maldiv.ledger");
    assert_eq!(correlation_id, "cash");
    assert_eq!(causation_id, None); // root event has no inbound cause

    let payload = event_payload(&conn, "ledger.account_created");
    assert_eq!(payload["account_id"], "cash");
    assert_eq!(payload["legal_entity"], "wazan");
    assert_eq!(payload["kind"], "asset");
    assert_eq!(payload["class"], "operating");
    assert_eq!(payload["currency"], "MVR");
    assert_eq!(payload["actor_id"], "owner");
}

fn post_simple_journal(conn: &Connection) -> String {
    create_operating(conn, "cash", "asset");
    create_operating(conn, "revenue", "revenue");
    let result = append_journal(
        conn,
        &[
            JournalLeg {
                account_id: "cash".into(),
                direction: LegDirection::Debit,
                amount_minor: 100,
            },
            JournalLeg {
                account_id: "revenue".into(),
                direction: LegDirection::Credit,
                amount_minor: 100,
            },
        ],
        "cashier",
    )
    .unwrap();
    result["journal_id"].as_str().unwrap().to_string()
}

#[test]
fn append_journal_emits_atomic_balanced_ledger_entry_event() {
    let conn = mem();
    let journal_id = post_simple_journal(&conn);

    assert_eq!(scalar_i64(&conn, "SELECT COUNT(*) FROM ledger_entries"), 2);
    assert_eq!(
        scalar_i64(
            &conn,
            "SELECT COUNT(*) FROM events WHERE event_type='ledger.journal_posted'"
        ),
        1
    );
    let (event_id, correlation_id): (String, String) = conn
        .query_row(
            "SELECT event_id, correlation_id FROM events WHERE event_type='ledger.journal_posted'",
            [],
            |r| Ok((r.get(0)?, r.get(1)?)),
        )
        .unwrap();
    assert!(!event_id.is_empty());
    assert_eq!(correlation_id, journal_id);

    let payload = event_payload(&conn, "ledger.journal_posted");
    assert_eq!(payload["journal_id"], journal_id);
    assert_eq!(payload["entries"], 2);
    assert_eq!(payload["debits_minor"], 100);
    assert_eq!(payload["credits_minor"], 100);
    assert_eq!(payload["actor_id"], "cashier");
}

#[test]
fn append_reversal_emits_atomic_ledger_reversal_event() {
    let conn = mem();
    let original_id = post_simple_journal(&conn);
    let result = append_reversal(&conn, &original_id, "auditor").unwrap();
    let reversal_id = result["journal_id"].as_str().unwrap().to_string();

    assert_eq!(scalar_i64(&conn, "SELECT COUNT(*) FROM ledger_entries"), 4);
    assert_eq!(
        scalar_i64(
            &conn,
            "SELECT COUNT(*) FROM events WHERE event_type='ledger.journal_reversed'"
        ),
        1
    );
    let payload = event_payload(&conn, "ledger.journal_reversed");
    assert_eq!(payload["journal_id"], reversal_id);
    assert_eq!(payload["reversal_of"], original_id); // original journal being reversed
    assert_eq!(payload["actor_id"], "auditor");

    let causation_id: String = conn
        .query_row(
            "SELECT causation_id FROM events WHERE event_type='ledger.journal_reversed'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(causation_id, original_id);
}

#[test]
fn event_failure_rolls_back_ledger_audit_and_event() {
    let conn = mem();
    conn.execute_batch("CREATE TABLE events (event_id TEXT PRIMARY KEY);")
        .unwrap(); // wrong schema; emit fails

    let err = create_account(&conn, &account("cash", "asset"), "owner").unwrap_err();
    assert!(!err.to_string().is_empty());
    assert_eq!(scalar_i64(&conn, "SELECT COUNT(*) FROM ledger_accounts"), 0);
    assert_eq!(scalar_i64(&conn, "SELECT COUNT(*) FROM admin_audit"), 0);
    // `events` itself was pre-created with wrong schema; no event output can leak.
}

#[test]
fn append_only_and_a6_triggers_are_present_and_enforced() {
    let conn = mem();
    let journal_id = post_simple_journal(&conn);

    let update = conn.execute(
        "UPDATE ledger_entries SET amount_minor=999 WHERE journal_id=?1",
        [&journal_id],
    );
    assert!(update.is_err());
    let delete = conn.execute(
        "DELETE FROM ledger_entries WHERE journal_id=?1",
        [&journal_id],
    );
    assert!(delete.is_err());

    for trigger in [
        "trg_ledger_entries_a6_class",
        "trg_ledger_entries_no_update",
        "trg_ledger_entries_no_delete",
    ] {
        let n: i64 = conn
            .query_row(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='trigger' AND name=?1",
                [trigger],
                |r| r.get(0),
            )
            .unwrap();
        assert_eq!(n, 1, "missing trigger {trigger}");
    }
}
