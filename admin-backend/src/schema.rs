use rusqlite::Connection;
use serde::Serialize;

use crate::error::AppError;

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct ColumnMeta {
    pub name: String,
    pub decl_type: String,
    pub not_null: bool,
    pub primary_key: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct TableMeta {
    pub name: String,
    pub columns: Vec<ColumnMeta>,
    pub primary_key: Vec<String>,
}

/// Only simple SQL identifiers are accepted. Everything else is rejected so
/// request-supplied names can never alter the generated SQL.
pub fn quote_ident(name: &str) -> Option<String> {
    let mut chars = name.chars();
    let first = chars.next()?;
    let starts_ok = first.is_ascii_alphabetic() || first == '_';
    if !starts_ok || !chars.all(|c| c.is_ascii_alphanumeric() || c == '_') {
        return None;
    }
    Some(format!("\"{name}\""))
}

pub fn find_table<'a>(tables: &'a [TableMeta], name: &str) -> Option<&'a TableMeta> {
    tables.iter().find(|table| table.name == name)
}

/// Read table/column metadata from sqlite_master and PRAGMA table_info.
pub fn introspect(conn: &Connection) -> Result<Vec<TableMeta>, AppError> {
    let sql = "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name";
    let mut stmt = conn.prepare(sql)?;
    let names: Vec<String> = stmt
        .query_map([], |row| row.get::<_, String>(0))?
        .collect::<Result<Vec<_>, _>>()?;
    drop(stmt);

    let mut tables = Vec::with_capacity(names.len());
    for name in names {
        let quoted = quote_ident(&name).ok_or_else(|| {
            AppError::Internal(format!("database has an unsupported table name: {name}"))
        })?;
        let pragma = format!("PRAGMA table_info({quoted})");
        let mut stmt = conn.prepare(&pragma)?;
        let columns: Vec<ColumnMeta> = stmt
            .query_map([], |row| {
                Ok(ColumnMeta {
                    name: row.get(1)?,
                    decl_type: row.get(2)?,
                    not_null: row.get::<_, i64>(3)? != 0,
                    primary_key: row.get::<_, i64>(5)? != 0,
                })
            })?
            .collect::<Result<Vec<_>, _>>()?;
        drop(stmt);

        let primary_key = columns
            .iter()
            .filter(|c| c.primary_key)
            .map(|c| c.name.clone())
            .collect();
        tables.push(TableMeta {
            name,
            columns,
            primary_key,
        });
    }
    Ok(tables)
}
