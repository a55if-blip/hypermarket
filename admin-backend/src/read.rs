use std::collections::HashMap;

use axum::{
    Json,
    extract::{Path, Query, State},
    http::HeaderMap,
};
use rusqlite::{
    Row, Statement,
    types::{Value as SqlValue, ValueRef},
};
use serde_json::{Map, Value, json};

use crate::{
    AppState,
    auth::authorize,
    error::AppError,
    schema::{TableMeta, find_table, quote_ident},
    store::{Registry, Store},
};

fn require_admin(state: &AppState, headers: &HeaderMap) -> Result<(), AppError> {
    let conn = state.registry.connect(Store::Tracking)?;
    authorize(headers, &conn)?;
    Ok(())
}

fn parse_limit_offset(params: &HashMap<String, String>) -> Result<(i64, i64), AppError> {
    let limit = match params.get("limit") {
        Some(raw) => raw
            .parse::<i64>()
            .map_err(|_| AppError::BadRequest(format!("limit must be an integer, got {raw}")))?,
        None => 50,
    };
    let offset = match params.get("offset") {
        Some(raw) => raw
            .parse::<i64>()
            .map_err(|_| AppError::BadRequest(format!("offset must be an integer, got {raw}")))?,
        None => 0,
    };
    if !(1..=500).contains(&limit) {
        return Err(AppError::BadRequest(
            "limit must be between 1 and 500".into(),
        ));
    }
    if offset < 0 {
        return Err(AppError::BadRequest("offset must be non-negative".into()));
    }
    Ok((limit, offset))
}

fn value_at(row: &Row<'_>, index: usize) -> Result<Value, rusqlite::Error> {
    let value = match row.get_ref(index)? {
        ValueRef::Null => Value::Null,
        ValueRef::Integer(number) => json!(number),
        ValueRef::Real(number) => json!(number),
        ValueRef::Text(text) => Value::String(String::from_utf8_lossy(text).into_owned()),
        ValueRef::Blob(bytes) => Value::Array(bytes.iter().map(|b| json!(b)).collect()),
    };
    Ok(value)
}

fn row_to_json(columns: &[String], row: &Row<'_>) -> Result<Map<String, Value>, rusqlite::Error> {
    let mut object = Map::new();
    for (index, name) in columns.iter().enumerate() {
        object.insert(name.clone(), value_at(row, index)?);
    }
    Ok(object)
}

fn column_names(stmt: &Statement<'_>) -> Vec<String> {
    stmt.column_names().map(str::to_string).collect()
}

fn resolve(
    store_name: &str,
    table_name: &str,
    registry: &Registry,
) -> Result<(Store, String, Vec<TableMeta>), AppError> {
    let store = store_name
        .parse::<Store>()
        .map_err(|_| AppError::NotFound(format!("unknown store: {store_name}")))?;
    let tables = registry.tables(store)?;
    let table = find_table(&tables, table_name)
        .ok_or_else(|| AppError::NotFound(format!("unknown table: {table_name}")))?;
    let quoted = quote_ident(&table.name).ok_or_else(|| {
        AppError::Internal(format!(
            "database has an unsupported table name: {}",
            table.name
        ))
    })?;
    Ok((store, quoted, tables))
}

pub async fn health() -> Json<Value> {
    Json(json!({ "status": "ok" }))
}

pub async fn stores(
    State(state): State<AppState>,
    headers: HeaderMap,
) -> Result<Json<Value>, AppError> {
    require_admin(&state, &headers)?;
    let mut entries = Vec::new();
    for store in [Store::Aggregator, Store::Tracking, Store::Inventory] {
        entries.push(json!({
            "store": store.as_str(),
            "tables": state.registry.tables(store)?,
        }));
    }
    Ok(Json(json!({ "stores": entries })))
}

pub async fn list(
    State(state): State<AppState>,
    Path((store_name, table_name)): Path<(String, String)>,
    Query(params): Query<HashMap<String, String>>,
    headers: HeaderMap,
) -> Result<Json<Value>, AppError> {
    require_admin(&state, &headers)?;
    let (limit, offset) = parse_limit_offset(&params)?;
    let (store, quoted, tables) = resolve(&store_name, &table_name, &state.registry)?;
    let table = find_table(&tables, &table_name)
        .ok_or_else(|| AppError::NotFound(format!("unknown table: {table_name}")))?;

    let mut filters: Vec<(String, String)> = Vec::new();
    for (key, value) in &params {
        if key == "limit" || key == "offset" {
            continue;
        }
        if !table.columns.iter().any(|c| &c.name == key) {
            return Err(AppError::BadRequest(format!(
                "unknown filter column: {key}"
            )));
        }
        let column = quote_ident(key)
            .ok_or_else(|| AppError::BadRequest(format!("invalid filter column: {key}")))?;
        filters.push((column, value.clone()));
    }

    let where_clause = filters
        .iter()
        .enumerate()
        .map(|(index, (column, _))| format!("{column} = ?{}", index + 1))
        .collect::<Vec<_>>()
        .join(" AND ");
    let sql = if where_clause.is_empty() {
        format!("SELECT * FROM {quoted} LIMIT ?1 OFFSET ?2")
    } else {
        format!(
            "SELECT * FROM {quoted} WHERE {where_clause} LIMIT ?{} OFFSET ?{}",
            filters.len() + 1,
            filters.len() + 2
        )
    };

    let mut bind_values: Vec<SqlValue> = filters
        .iter()
        .map(|(_, value)| SqlValue::Text(value.clone()))
        .collect();
    bind_values.push(SqlValue::Integer(limit));
    bind_values.push(SqlValue::Integer(offset));

    let conn = state.registry.connect(store)?;
    let mut stmt = conn.prepare(&sql)?;
    let columns = column_names(&stmt);
    let rows = stmt
        .query_map(rusqlite::params_from_iter(bind_values.iter()), |row| {
            row_to_json(&columns, row)
        })?
        .collect::<Result<Vec<_>, _>>()?;

    Ok(Json(json!({
        "store": store.as_str(),
        "table": table_name,
        "columns": table.columns,
        "rows": rows,
        "limit": limit,
        "offset": offset,
    })))
}

pub async fn detail(
    State(state): State<AppState>,
    Path((store_name, table_name, id)): Path<(String, String, String)>,
    headers: HeaderMap,
) -> Result<Json<Value>, AppError> {
    require_admin(&state, &headers)?;
    let (store, quoted, tables) = resolve(&store_name, &table_name, &state.registry)?;
    let table = find_table(&tables, &table_name)
        .ok_or_else(|| AppError::NotFound(format!("unknown table: {table_name}")))?;
    let pk = table
        .primary_key
        .first()
        .ok_or_else(|| AppError::BadRequest(format!("table {table_name} has no primary key")))?;
    let pk_quoted = quote_ident(pk).ok_or_else(|| {
        AppError::Internal(format!("database has an unsupported column name: {pk}"))
    })?;
    let sql = format!("SELECT * FROM {quoted} WHERE {pk_quoted} = ?1 LIMIT 1");

    let conn = state.registry.connect(store)?;
    let mut stmt = conn.prepare(&sql)?;
    let columns = column_names(&stmt);
    let mut rows = stmt.query([&id])?;
    let row = match rows.next()? {
        Some(row) => row_to_json(&columns, row)?,
        None => {
            return Err(AppError::NotFound(format!(
                "{table_name} row {id} not found"
            )));
        }
    };

    Ok(Json(json!({
        "store": store.as_str(),
        "table": table_name,
        "row": row,
    })))
}
