use std::{path::PathBuf, sync::Arc};

use axum::{routing::get, Router};

pub mod auth;
pub mod config;
pub mod error;
pub mod read;
pub mod schema;
pub mod store;

use store::Registry;

#[derive(Clone)]
pub struct AppState {
    pub registry: Arc<Registry>,
    /// Path of the tracking store, where the admin audit table lives.
    /// Wired in Task 4 and consumed by the typed mutation routes.
    pub audit_path: PathBuf,
}

pub fn build_router(state: AppState) -> Router {
    Router::new()
        .route("/health", get(read::health))
        .route("/api/stores", get(read::stores))
        .route("/api/{store}/{table}", get(read::list))
        .route("/api/{store}/{table}/{id}", get(read::detail))
        .with_state(state)
}

pub async fn run(config: config::Config) -> Result<(), error::AppError> {
    let registry = Arc::new(Registry::from_config(&config));
    let state = AppState {
        registry,
        audit_path: config.tracking_path.clone(),
    };
    let app = build_router(state);
    let listener = tokio::net::TcpListener::bind(&config.bind)
        .await
        .map_err(|err| error::AppError::Config(format!("cannot bind {}: {err}", config.bind)))?;
    axum::serve(listener, app)
        .await
        .map_err(|err| error::AppError::Internal(format!("server error: {err}")))
}
