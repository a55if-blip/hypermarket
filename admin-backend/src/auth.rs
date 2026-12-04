use axum::http::HeaderMap;
use rusqlite::Connection;
use sha2::{Digest, Sha256};

use crate::error::AppError;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct HandlerIdentity {
    pub id: String,
    pub role: String,
}

pub fn sha256_hex(input: &str) -> String {
    let mut hasher = Sha256::new();
    hasher.update(input.as_bytes());
    hex::encode(hasher.finalize())
}

/// Resolve the caller from `X-Api-Key` against the tracking handlers table.
/// Every failure is reported as Unauthorized: a caller learns nothing about
/// which step failed, and no key material is logged.
pub fn authorize(headers: &HeaderMap, conn: &Connection) -> Result<HandlerIdentity, AppError> {
    let supplied = headers
        .get("x-api-key")
        .and_then(|value| value.to_str().ok())
        .ok_or(AppError::Unauthorized)?;
    let digest = sha256_hex(supplied);

    let identity = conn
        .query_row(
            "SELECT id, role FROM handlers
             WHERE api_key_hash = ?1 AND active = 1",
            [&digest],
            |row| {
                Ok(HandlerIdentity {
                    id: row.get(0)?,
                    role: row.get(1)?,
                })
            },
        )
        .map_err(|_| AppError::Unauthorized)?;

    if identity.role != "admin" {
        return Err(AppError::Unauthorized);
    }
    Ok(identity)
}
