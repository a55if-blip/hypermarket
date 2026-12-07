use std::{
    fs,
    path::PathBuf,
    sync::atomic::{AtomicU64, Ordering},
};

use admin_backend::{
    config::Config,
    schema::{ColumnMeta, TableMeta, quote_ident},
    store::{Registry, Store},
};

static COUNTER: AtomicU64 = AtomicU64::new(0);

struct TempDb {
    path: PathBuf,
}

fn temp_copy(source: &str, label: &str) -> TempDb {
    let seq = COUNTER.fetch_add(1, Ordering::Relaxed);
    // Cargo runs test binaries from the package directory, so resolve the
    // repo-relative source path against the workspace root.
    let workspace_root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .expect("crate has a parent workspace")
        .to_path_buf();
    let source_path = workspace_root.join(source);
    let name = source_path
        .file_name()
        .and_then(|n| n.to_str())
        .expect("source has a filename");
    let path = std::env::temp_dir().join(format!(
        "admin-backend-{}-{}-{seq}-{name}",
        std::process::id(),
        label
    ));
    fs::copy(&source_path, &path).expect("copy real DB into temp dir");
    TempDb { path }
}

impl Drop for TempDb {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.path);
    }
}

fn config_with_copies() -> (TempDb, TempDb, TempDb, Config) {
    let aggregator = temp_copy("aggregator/aggregator.db", "aggregator");
    let tracking = temp_copy("tracking/tracking.db", "tracking");
    let inventory = temp_copy("maldiv-agent/data/inventory.sqlite3", "inventory");
    let cfg = Config {
        aggregator_path: aggregator.path.clone(),
        tracking_path: tracking.path.clone(),
        inventory_path: inventory.path.clone(),
        bind: "127.0.0.1:0".to_string(),
        admin_api_key: "test-key".to_string(),
    };
    (aggregator, tracking, inventory, cfg)
}

#[test]
fn all_three_stores_expose_expected_tables() {
    let (_a, _t, _i, cfg) = config_with_copies();
    let registry = Registry::from_config(&cfg);

    let expected: &[(Store, &[&str])] = &[
        (
            Store::Aggregator,
            &["sellers", "products", "offers", "price_snapshots"],
        ),
        (
            Store::Tracking,
            &[
                "handlers",
                "locations",
                "orders",
                "packages",
                "scan_events",
                "webhook_outbox",
            ],
        ),
        (Store::Inventory, &["sellers", "products", "runs"]),
    ];

    for (store, wanted) in expected {
        let tables: Vec<TableMeta> = registry.tables(*store).expect("introspect store");
        let names: Vec<&str> = tables.iter().map(|t| t.name.as_str()).collect();
        for name in *wanted {
            assert!(
                names.contains(name),
                "{store:?} missing table {name}: {names:?}"
            );
        }
    }
}

#[test]
fn column_metadata_matches_tracking_scan_events() {
    let (_a, _t, _i, cfg) = config_with_copies();
    let registry = Registry::from_config(&cfg);
    let tables = registry
        .tables(Store::Tracking)
        .expect("introspect tracking");
    let scans = tables
        .iter()
        .find(|t| t.name == "scan_events")
        .expect("scan_events table");

    let names: Vec<&str> = scans
        .columns
        .iter()
        .map(|c: &ColumnMeta| c.name.as_str())
        .collect();
    for name in [
        "package_id",
        "client_event_id",
        "handler_id",
        "event_type",
        "device_time",
    ] {
        assert!(
            names.contains(&name),
            "scan_events missing {name}: {names:?}"
        );
    }
    assert!(
        scans.primary_key.contains(&"id".to_string()),
        "{:?}",
        scans.primary_key
    );
}

#[test]
fn quote_ident_rejects_injection() {
    assert_eq!(quote_ident("offers; DROP TABLE offers"), None);
    assert_eq!(quote_ident("1offers"), None);
    assert_eq!(quote_ident("price_mvr"), Some("\"price_mvr\"".to_string()));
}
