use std::{collections::HashMap, path::PathBuf, sync::Arc};

use axum::{
    Json, Router,
    extract::{Json as JsonExtract, Path, State},
    http::HeaderMap,
    routing::{get, post},
};
use serde_json::Value;

pub mod audit;
pub mod auth;
pub mod config;
pub mod error;
pub mod escrow_state;
pub mod escrow_store;
pub mod events;
pub mod ledger;
pub mod ledger_store;
pub mod mutate;
pub mod read;
pub mod recon_store;
pub mod registry;
pub mod schema;
pub mod store;

use store::Registry;

#[derive(Clone)]
pub struct AppState {
    pub registry: Arc<Registry>,
    /// Path of the tracking store, where the admin audit table lives.
    /// Wired in Task 4 and consumed by the typed mutation routes.
    pub audit_path: PathBuf,
    /// FR-005b per-currency ledger state (liabilities vs custodian balances vs identified surplus).
    pub liabilities_by_currency: HashMap<String, ledger::MinorUnits>,
    pub custodian_balances_by_currency: HashMap<String, ledger::MinorUnits>,
    pub identified_surplus_by_currency: HashMap<String, ledger::MinorUnits>,
}

pub fn build_router(state: AppState) -> Router {
    if let Ok(conn) = state.registry.connect(store::Store::Tracking) {
        let _ = audit::ensure_audit_table(&conn);
        let _ = events::ensure_events_table(&conn);
        let _ = registry::ensure_logistics_registry_tables(&conn);
        let _ = ledger_store::ensure_ledger_tables(&conn);
        let _ = escrow_store::ensure_escrow_tables(&conn);
        let _ = recon_store::ensure_recon_tables(&conn);
    }
    Router::new()
        .route("/health", get(read::health))
        .route("/api/stores", get(read::stores))
        .route("/api/{store}/{table}", get(read::list))
        .route("/api/{store}/{table}/{id}", get(read::detail))
        .route(
            "/api/admin/sellers/{seller_id}/status",
            post(set_seller_status_handler),
        )
        .route("/api/admin/scans", post(append_scan_handler))
        .route(
            "/api/admin/handlers/{handler_id}/rotate",
            post(rotate_handler_key_handler),
        )
        .route(
            "/api/admin/godowns",
            post(register_godown_handler).get(list_logistics_registry_handler),
        )
        .route(
            "/api/admin/shipping-lines",
            post(register_shipping_line_handler),
        )
        .route("/api/ledger/accounts", post(create_ledger_account_handler))
        .route("/api/ledger/balances", get(list_ledger_balances_handler))
        .route(
            "/api/ledger/accounts/{account_id}",
            get(get_ledger_account_handler),
        )
        .route(
            "/api/ledger/journals/{journal_id}",
            get(get_ledger_journal_handler),
        )
        .route("/api/ledger/journals", post(post_ledger_journal_handler))
        .route(
            "/api/ledger/journals/{journal_id}/reversal",
            post(post_ledger_reversal_handler),
        )
        .route(
            "/api/ledger/commission-splits",
            post(post_commission_split_handler),
        )
        .route(
            "/api/escrow/obligations",
            post(create_escrow_obligation_handler),
        )
        .route(
            "/api/escrow/obligations/{obligation_id}",
            get(get_escrow_obligation_handler),
        )
        .route(
            "/api/escrow/obligations/{obligation_id}/transition",
            post(advance_escrow_obligation_handler),
        )
        .route("/api/psp/statements", post(import_psp_statement_handler))
        .route(
            "/api/psp/statements/reconcile",
            post(reconcile_psp_statements_handler),
        )
        .with_state(state)
}

pub async fn set_seller_status_handler(
    State(state): State<AppState>,
    Path((seller_id,)): Path<(String,)>,
    headers: HeaderMap,
    Json(req): JsonExtract<mutate::SellerStatusRequest>,
) -> Result<Json<Value>, error::AppError> {
    let tracking_conn = state.registry.connect(store::Store::Tracking)?;
    let identity = auth::authorize(&headers, &tracking_conn)?;
    let agg_conn = state.registry.connect(store::Store::Aggregator)?;
    let result = mutate::set_seller_status(
        &agg_conn,
        &tracking_conn,
        &seller_id,
        &req.status,
        &identity.id,
    )?;
    Ok(Json(result))
}

pub async fn append_scan_handler(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(req): JsonExtract<mutate::ScanRequest>,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    let identity = auth::authorize(&headers, &conn)?;
    let result = mutate::append_scan(
        &conn,
        &req,
        &identity.id,
        &state.liabilities_by_currency,
        &state.custodian_balances_by_currency,
        &state.identified_surplus_by_currency,
    )?;
    Ok(Json(result))
}

pub async fn rotate_handler_key_handler(
    State(state): State<AppState>,
    Path((handler_id,)): Path<(String,)>,
    headers: HeaderMap,
    Json(req): JsonExtract<mutate::RotateRequest>,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    let identity = auth::authorize(&headers, &conn)?;
    let new_hash = auth::sha256_hex(&req.new_key);
    let result = mutate::rotate_handler_key(
        &conn,
        &handler_id,
        &new_hash,
        &identity.id,
        &state.liabilities_by_currency,
        &state.custodian_balances_by_currency,
        &state.identified_surplus_by_currency,
    )?;
    Ok(Json(result))
}

pub async fn register_godown_handler(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(req): JsonExtract<registry::RegisterGodownRequest>,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    let identity = auth::authorize(&headers, &conn)?;
    let result = registry::register_godown(&conn, &req, &identity.id)?;
    Ok(Json(result))
}

pub async fn register_shipping_line_handler(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(req): JsonExtract<registry::RegisterShippingLineRequest>,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    let identity = auth::authorize(&headers, &conn)?;
    let result = registry::register_shipping_line(&conn, &req, &identity.id)?;
    Ok(Json(result))
}

pub async fn list_logistics_registry_handler(
    State(state): State<AppState>,
    headers: HeaderMap,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    let _identity = auth::authorize(&headers, &conn)?;
    let result = registry::list_logistics_registry(&conn)?;
    Ok(Json(result))
}

pub async fn create_ledger_account_handler(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(req): JsonExtract<ledger_store::NewAccountRequest>,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    let identity = auth::authorize(&headers, &conn)?;
    let result = ledger_store::create_account(&conn, &req, &identity.id)?;
    Ok(Json(result))
}

pub async fn post_ledger_journal_handler(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(req): JsonExtract<ledger_store::NewJournalRequest>,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    let identity = auth::authorize(&headers, &conn)?;
    let legs = req.to_legs()?;
    let result = ledger_store::append_journal(&conn, &legs, &identity.id)?;
    Ok(Json(result))
}

pub async fn post_ledger_reversal_handler(
    State(state): State<AppState>,
    Path((journal_id,)): Path<(String,)>,
    headers: HeaderMap,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    let identity = auth::authorize(&headers, &conn)?;
    let result = ledger_store::append_reversal(&conn, &journal_id, &identity.id)?;
    Ok(Json(result))
}

pub async fn list_ledger_balances_handler(
    State(state): State<AppState>,
    headers: HeaderMap,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    auth::authorize(&headers, &conn)?;
    Ok(Json(ledger_store::list_balances(&conn)?))
}

pub async fn get_ledger_account_handler(
    State(state): State<AppState>,
    Path((account_id,)): Path<(String,)>,
    headers: HeaderMap,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    auth::authorize(&headers, &conn)?;
    Ok(Json(ledger_store::get_account_balance(&conn, &account_id)?))
}

pub async fn get_ledger_journal_handler(
    State(state): State<AppState>,
    Path((journal_id,)): Path<(String,)>,
    headers: HeaderMap,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    auth::authorize(&headers, &conn)?;
    Ok(Json(ledger_store::get_journal(&conn, &journal_id)?))
}

pub async fn post_commission_split_handler(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(req): JsonExtract<ledger_store::NewCommissionSplitRequest>,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    let identity = auth::authorize(&headers, &conn)?;
    Ok(Json(ledger_store::append_commission_split(
        &conn,
        &req,
        &identity.id,
    )?))
}

pub async fn create_escrow_obligation_handler(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(req): JsonExtract<escrow_store::NewObligationRequest>,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    auth::authorize(&headers, &conn)?;
    let idempotency_key = headers
        .get("idempotency-key")
        .and_then(|value| value.to_str().ok());
    Ok(Json(escrow_store::create_obligation_idempotent(
        &conn,
        &req,
        idempotency_key,
    )?))
}

pub async fn get_escrow_obligation_handler(
    State(state): State<AppState>,
    Path((obligation_id,)): Path<(String,)>,
    headers: HeaderMap,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    auth::authorize(&headers, &conn)?;
    Ok(Json(escrow_store::get_obligation(&conn, &obligation_id)?))
}

pub async fn advance_escrow_obligation_handler(
    State(state): State<AppState>,
    Path((obligation_id,)): Path<(String,)>,
    headers: HeaderMap,
    Json(req): JsonExtract<escrow_store::TransitionRequest>,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    let identity = auth::authorize(&headers, &conn)?;
    Ok(Json(escrow_store::advance(
        &conn,
        &obligation_id,
        &req.status,
        &identity.id,
    )?))
}

pub async fn import_psp_statement_handler(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(req): JsonExtract<recon_store::NewStatementRequest>,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    auth::authorize(&headers, &conn)?;
    Ok(Json(recon_store::import_statement(&conn, &req)?))
}

pub async fn reconcile_psp_statements_handler(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(req): JsonExtract<recon_store::ReconcileRequest>,
) -> Result<Json<Value>, error::AppError> {
    let conn = state.registry.connect(store::Store::Tracking)?;
    auth::authorize(&headers, &conn)?;
    // One date: reconcile every imported statement (the daily FR-008 pass);
    // an optional provider narrows it to a single institution.
    let day = recon_store::reconcile_day(&conn, &req.statement_date, req.identified_surplus_minor)?;
    if req.provider.is_some() || req.currency.is_some() {
        let filtered = day["results"]
            .as_array()
            .map(|items| {
                items
                    .iter()
                    .filter(|item| {
                        req.provider
                            .as_deref()
                            .map(|p| item["provider"] == p)
                            .unwrap_or(true)
                            && req
                                .currency
                                .as_deref()
                                .map(|c| item["reconciliation"]["detail"]["currency"] == c)
                                .unwrap_or(true)
                    })
                    .cloned()
                    .collect::<Vec<_>>()
            })
            .unwrap_or_default();
        return Ok(Json(serde_json::json!({
            "statement_date": req.statement_date,
            "count": filtered.len(),
            "results": filtered,
        })));
    }
    Ok(Json(day))
}

pub async fn run(config: config::Config) -> Result<(), error::AppError> {
    let registry = Arc::new(Registry::from_config(&config));
    let state = AppState {
        registry,
        audit_path: config.tracking_path.clone(),
        liabilities_by_currency: HashMap::new(),
        custodian_balances_by_currency: HashMap::new(),
        identified_surplus_by_currency: HashMap::new(),
    };
    let app = build_router(state);
    let listener = tokio::net::TcpListener::bind(&config.bind)
        .await
        .map_err(|err| error::AppError::Config(format!("cannot bind {}: {err}", config.bind)))?;
    axum::serve(listener, app)
        .await
        .map_err(|err| error::AppError::Internal(format!("server error: {err}")))
}
