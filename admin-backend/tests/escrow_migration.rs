use admin_backend::escrow_store;

fn legacy_db() -> rusqlite::Connection {
    let conn = rusqlite::Connection::open_in_memory().expect("memory db");
    conn.execute_batch(
        "CREATE TABLE escrow_obligations (
            id            TEXT PRIMARY KEY,
            package_id    TEXT NOT NULL,
            amount_minor  INTEGER NOT NULL CHECK (amount_minor > 0),
            currency      TEXT NOT NULL,
            status        TEXT NOT NULL DEFAULT 'pending_acceptance'
                          CHECK (status IN ('pending_acceptance','accepted','disputed',
                                            'checker_approved','instruction_sent','settled')),
            maker_id      TEXT,
            checker_id    TEXT,
            created_at    TEXT NOT NULL,
            updated_at    TEXT NOT NULL
        );",
    )
    .expect("create legacy escrow table");
    conn
}

#[test]
fn legacy_escrow_schema_migrates_in_place_without_losing_rows() {
    let conn = legacy_db();
    conn.execute(
        "INSERT INTO escrow_obligations
            (id, package_id, amount_minor, currency, status, maker_id, checker_id,
             created_at, updated_at)
         VALUES ('esc_legacy', 'pkg_old', 2500, 'MVR', 'disputed',
                 'maker_old', 'checker_old', '2024-01-01', '2024-01-02')",
        [],
    )
    .expect("insert legacy obligation");

    escrow_store::ensure_escrow_tables(&conn).expect("ensure escrow tables");
    escrow_store::ensure_escrow_tables(&conn).expect("ensure escrow tables is idempotent");

    let preserved: (
        String,
        String,
        i64,
        String,
        String,
        Option<String>,
        Option<String>,
        String,
        String,
    ) = conn
        .query_row(
            "SELECT id, package_id, amount_minor, currency, status, maker_id, checker_id,
                    created_at, updated_at
               FROM escrow_obligations WHERE id = 'esc_legacy'",
            [],
            |row| {
                Ok((
                    row.get(0)?,
                    row.get(1)?,
                    row.get(2)?,
                    row.get(3)?,
                    row.get(4)?,
                    row.get(5)?,
                    row.get(6)?,
                    row.get(7)?,
                    row.get(8)?,
                ))
            },
        )
        .expect("legacy row preserved");
    assert_eq!(
        preserved,
        (
            "esc_legacy".to_string(),
            "pkg_old".to_string(),
            2500,
            "MVR".to_string(),
            "disputed".to_string(),
            Some("maker_old".to_string()),
            Some("checker_old".to_string()),
            "2024-01-01".to_string(),
            "2024-01-02".to_string(),
        )
    );

    conn.execute(
        "UPDATE escrow_obligations SET status = 'refunded' WHERE id = 'esc_legacy'",
        [],
    )
    .expect("disputed -> refunded after migration");

    let status: String = conn
        .query_row(
            "SELECT status FROM escrow_obligations WHERE id = 'esc_legacy'",
            [],
            |row| row.get(0),
        )
        .expect("read status");
    assert_eq!(status, "refunded");
}
