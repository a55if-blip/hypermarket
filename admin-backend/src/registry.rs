use rusqlite::{Connection, types::Value as SqlValue};
use serde::Deserialize;
use serde_json::{Value, json};

use crate::{audit, error::AppError, events, store::in_immediate_transaction};

const VALID_MODES: [&str; 4] = ["sea_ferry", "cargo_boat", "air_cargo", "international_line"];

#[derive(Debug, Clone, Deserialize)]
pub struct RegisterGodownRequest {
    pub id: String,
    pub name: String,
    pub atoll_code: String,
    pub island: String,
    pub capacity_units: Option<i64>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct RegisterShippingLineRequest {
    pub id: String,
    pub name: String,
    pub mode: String,
    pub route_corridor: String,
}

pub fn ensure_logistics_registry_tables(conn: &Connection) -> Result<(), AppError> {
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS godowns (
            id             TEXT PRIMARY KEY,
            name           TEXT NOT NULL,
            atoll_code     TEXT NOT NULL,
            island         TEXT NOT NULL,
            capacity_units INTEGER,
            active         INTEGER NOT NULL DEFAULT 1,
            created_at     TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS shipping_lines (
            id             TEXT PRIMARY KEY,
            name           TEXT NOT NULL,
            mode           TEXT NOT NULL CHECK (mode IN ('sea_ferry','cargo_boat','air_cargo','international_line')),
            route_corridor TEXT NOT NULL,
            active         INTEGER NOT NULL DEFAULT 1,
            created_at     TEXT NOT NULL
        );",
    )
    .map_err(|err| AppError::Db(err.to_string()))?;
    Ok(())
}

fn now_epoch_str() -> String {
    let secs = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    format!("{secs}-Z")
}

pub fn register_godown(
    conn: &Connection,
    req: &RegisterGodownRequest,
    actor_id: &str,
) -> Result<Value, AppError> {
    if req.id.trim().is_empty()
        || req.name.trim().is_empty()
        || req.atoll_code.trim().is_empty()
        || req.island.trim().is_empty()
    {
        audit::record(
            conn,
            actor_id,
            "register_godown",
            &format!("godown:{}", req.id),
            "rejected",
        )?;
        return Err(AppError::BadRequest(
            "id, name, atoll_code, and island must be non-empty".to_string(),
        ));
    }
    if let Some(cap) = req.capacity_units
        && cap < 0
    {
        audit::record(
            conn,
            actor_id,
            "register_godown",
            &format!("godown:{}", req.id),
            "rejected",
        )?;
        return Err(AppError::BadRequest(
            "capacity_units must be non-negative".to_string(),
        ));
    }

    let cap_val = req
        .capacity_units
        .map(SqlValue::Integer)
        .unwrap_or(SqlValue::Null);
    let binds = [
        SqlValue::Text(req.id.trim().to_string()),
        SqlValue::Text(req.name.trim().to_string()),
        SqlValue::Text(req.atoll_code.trim().to_string()),
        SqlValue::Text(req.island.trim().to_string()),
        cap_val,
        SqlValue::Text(now_epoch_str()),
    ];
    in_immediate_transaction(conn, || {
        conn.execute(
            "INSERT OR REPLACE INTO godowns (id, name, atoll_code, island, capacity_units, active, created_at)
             VALUES (?1, ?2, ?3, ?4, ?5, 1, ?6)",
            rusqlite::params_from_iter(binds.iter()),
        )
        .map_err(|err| AppError::Db(err.to_string()))?;

        audit::record(
            conn,
            actor_id,
            "register_godown",
            &format!("godown:{}", req.id.trim()),
            "success",
        )?;
        let ev_id = format!("godown_{}_{}", req.id.trim(), std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_millis()).unwrap_or(0));
        events::emit_in_tx(
            conn,
            &ev_id,
            "maldiv.admin.audit",
            "godown.registered",
            &json!({ "id": req.id.trim(), "atoll_code": req.atoll_code.trim(), "island": req.island.trim(), "actor_id": actor_id }),
            None,
            None,
        )?;
        Ok(json!({
            "ok": true,
            "godown": {
                "id": req.id.trim(),
                "name": req.name.trim(),
                "atoll_code": req.atoll_code.trim(),
                "island": req.island.trim(),
                "capacity_units": req.capacity_units,
            }
        }))
    })
}

pub fn register_shipping_line(
    conn: &Connection,
    req: &RegisterShippingLineRequest,
    actor_id: &str,
) -> Result<Value, AppError> {
    if req.id.trim().is_empty()
        || req.name.trim().is_empty()
        || req.route_corridor.trim().is_empty()
    {
        audit::record(
            conn,
            actor_id,
            "register_shipping_line",
            &format!("shipping_line:{}", req.id),
            "rejected",
        )?;
        return Err(AppError::BadRequest(
            "id, name, and route_corridor must be non-empty".to_string(),
        ));
    }
    if !VALID_MODES.contains(&req.mode.as_str()) {
        audit::record(
            conn,
            actor_id,
            "register_shipping_line",
            &format!("shipping_line:{}", req.id),
            "rejected",
        )?;
        return Err(AppError::BadRequest(format!(
            "mode must be one of: {}",
            VALID_MODES.join(",")
        )));
    }

    in_immediate_transaction(conn, || {
        conn.execute(
            "INSERT OR REPLACE INTO shipping_lines (id, name, mode, route_corridor, active, created_at)
             VALUES (?1, ?2, ?3, ?4, 1, ?5)",
            [
                req.id.trim(),
                req.name.trim(),
                req.mode.as_str(),
                req.route_corridor.trim(),
                &now_epoch_str(),
            ],
        )
        .map_err(|err| AppError::Db(err.to_string()))?;

        audit::record(
            conn,
            actor_id,
            "register_shipping_line",
            &format!("shipping_line:{}", req.id.trim()),
            "success",
        )?;
        let ev_id = format!("ship_{}_{}", req.id.trim(), std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_millis()).unwrap_or(0));
        events::emit_in_tx(
            conn,
            &ev_id,
            "maldiv.admin.audit",
            "shipping_line.registered",
            &json!({ "id": req.id.trim(), "mode": req.mode, "route_corridor": req.route_corridor.trim(), "actor_id": actor_id }),
            None,
            None,
        )?;
        Ok(json!({
            "ok": true,
            "shipping_line": {
                "id": req.id.trim(),
                "name": req.name.trim(),
                "mode": req.mode,
                "route_corridor": req.route_corridor.trim(),
            }
        }))
    })
}

pub fn list_logistics_registry(conn: &Connection) -> Result<Value, AppError> {
    let mut g_stmt = conn
        .prepare("SELECT id, name, atoll_code, island, capacity_units, active FROM godowns ORDER BY id ASC")
        .map_err(|err| AppError::Db(err.to_string()))?;
    let godowns = g_stmt
        .query_map([], |row| {
            Ok(json!({
                "id": row.get::<_, String>(0)?,
                "name": row.get::<_, String>(1)?,
                "atoll_code": row.get::<_, String>(2)?,
                "island": row.get::<_, String>(3)?,
                "capacity_units": row.get::<_, Option<i64>>(4)?,
                "active": row.get::<_, i64>(5)? == 1,
            }))
        })
        .map_err(|err| AppError::Db(err.to_string()))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|err| AppError::Db(err.to_string()))?;

    let mut s_stmt = conn
        .prepare(
            "SELECT id, name, mode, route_corridor, active FROM shipping_lines ORDER BY id ASC",
        )
        .map_err(|err| AppError::Db(err.to_string()))?;
    let shipping_lines = s_stmt
        .query_map([], |row| {
            Ok(json!({
                "id": row.get::<_, String>(0)?,
                "name": row.get::<_, String>(1)?,
                "mode": row.get::<_, String>(2)?,
                "route_corridor": row.get::<_, String>(3)?,
                "active": row.get::<_, i64>(4)? == 1,
            }))
        })
        .map_err(|err| AppError::Db(err.to_string()))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|err| AppError::Db(err.to_string()))?;

    Ok(json!({
        "godowns": godowns,
        "shipping_lines": shipping_lines,
    }))
}
