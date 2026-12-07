use std::{collections::HashMap, fmt, path::PathBuf, str::FromStr};

use rusqlite::Connection;

use crate::{config::Config, error::AppError, schema};

/// The three data stores this admin backend serves.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Store {
    Aggregator,
    Tracking,
    Inventory,
}

impl Store {
    pub fn as_str(&self) -> &'static str {
        match self {
            Store::Aggregator => "aggregator",
            Store::Tracking => "tracking",
            Store::Inventory => "inventory",
        }
    }
}

impl fmt::Display for Store {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

impl FromStr for Store {
    type Err = ();

    fn from_str(value: &str) -> Result<Self, Self::Err> {
        match value.to_ascii_lowercase().as_str() {
            "aggregator" => Ok(Store::Aggregator),
            "tracking" => Ok(Store::Tracking),
            "inventory" => Ok(Store::Inventory),
            _ => Err(()),
        }
    }
}

/// Run `body` inside one `BEGIN IMMEDIATE ... COMMIT` transaction (FR-014):
/// any error rolls the whole mutation back, so a row can never commit without
/// its audit twin. Validation rejections are audited before this boundary and
/// are intentionally not rolled back.
pub(crate) fn in_immediate_transaction<T>(
    conn: &Connection,
    body: impl FnOnce() -> Result<T, AppError>,
) -> Result<T, AppError> {
    conn.execute("BEGIN IMMEDIATE", [])
        .map_err(|err| AppError::Db(err.to_string()))?;
    match body() {
        Ok(value) => {
            conn.execute("COMMIT", [])
                .map_err(|err| AppError::Db(err.to_string()))?;
            Ok(value)
        }
        Err(err) => {
            conn.execute("ROLLBACK", [])
                .map_err(|err| AppError::Db(err.to_string()))?;
            Err(err)
        }
    }
}

/// Path registry for the live SQLite files.
#[derive(Debug, Clone)]
pub struct Registry {
    pub paths: HashMap<Store, PathBuf>,
}

impl Registry {
    pub fn from_config(cfg: &Config) -> Self {
        let mut paths = HashMap::new();
        paths.insert(Store::Aggregator, cfg.aggregator_path.clone());
        paths.insert(Store::Tracking, cfg.tracking_path.clone());
        paths.insert(Store::Inventory, cfg.inventory_path.clone());
        Self { paths }
    }

    fn path(&self, store: Store) -> Result<&PathBuf, AppError> {
        self.paths
            .get(&store)
            .ok_or_else(|| AppError::NotFound(format!("unknown store: {store}")))
    }

    /// Open a connection to the store. Reads issue SELECT statements only;
    /// writes are confined to the typed mutation functions.
    pub fn connect(&self, store: Store) -> Result<Connection, AppError> {
        let path = self.path(store)?;
        Connection::open(path).map_err(|e| AppError::Db(e.to_string()))
    }

    /// Derive table and column metadata from the live database schema.
    pub fn tables(&self, store: Store) -> Result<Vec<schema::TableMeta>, AppError> {
        let conn = self.connect(store)?;
        schema::introspect(&conn)
    }
}
