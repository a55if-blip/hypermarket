use std::path::PathBuf;

use crate::error::AppError;

/// Runtime configuration for the admin backend.
///
/// Database paths are relative to the workspace root when launched with
/// `cargo run -p admin-backend` from the repository root.
#[derive(Debug, Clone)]
pub struct Config {
    pub aggregator_path: PathBuf,
    pub tracking_path: PathBuf,
    pub inventory_path: PathBuf,
    pub bind: String,
    pub admin_api_key: String,
}

impl Config {
    /// Path defaults copied verbatim from the design doc.
    pub fn with_defaults() -> Self {
        Self {
            aggregator_path: PathBuf::from("aggregator/aggregator.db"),
            tracking_path: PathBuf::from("tracking/tracking.db"),
            inventory_path: PathBuf::from("maldiv-agent/data/inventory.sqlite3"),
            bind: "127.0.0.1:8932".to_string(),
            admin_api_key: String::new(),
        }
    }

    /// Read configuration from the environment. An absent admin key is a
    /// startup error: the service must never run with an implicit default key.
    pub fn from_env() -> Result<Self, AppError> {
        let mut cfg = Self::with_defaults();

        cfg.admin_api_key = std::env::var("ADMIN_API_KEY").map_err(|_| {
            AppError::Config("ADMIN_API_KEY is required; refusing to start without it".into())
        })?;
        if cfg.admin_api_key.trim().is_empty() {
            return Err(AppError::Config(
                "ADMIN_API_KEY is required; refusing to start with an empty key".into(),
            ));
        }

        if let Ok(value) = std::env::var("ADMIN_DB_AGGREGATOR") {
            cfg.aggregator_path = PathBuf::from(value);
        }
        if let Ok(value) = std::env::var("ADMIN_DB_TRACKING") {
            cfg.tracking_path = PathBuf::from(value);
        }
        if let Ok(value) = std::env::var("ADMIN_DB_INVENTORY") {
            cfg.inventory_path = PathBuf::from(value);
        }
        if let Ok(value) = std::env::var("ADMIN_BIND") {
            cfg.bind = value;
        }

        for path in [
            &cfg.aggregator_path,
            &cfg.tracking_path,
            &cfg.inventory_path,
        ] {
            if !path.is_file() {
                return Err(AppError::Config(format!(
                    "configured database file does not exist: {}",
                    path.display()
                )));
            }
        }

        Ok(cfg)
    }
}
