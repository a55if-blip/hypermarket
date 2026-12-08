"""API-key auth for live-commerce HTTP surfaces (mirrors admin-backend).

Keys are compared as SHA-256 digests against the tracking `handlers` table;
only active `admin` handlers pass. Failures are uniform: no key material is
logged and the caller learns nothing about which step failed.
"""
from __future__ import annotations

import hashlib
import sqlite3

HEADER = "x-api-key"


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def authorize(headers, conn: sqlite3.Connection) -> str | None:
    """Return the handler id for a valid admin key, else None."""
    supplied = None
    for name, value in headers.items():
        if name.lower() == HEADER:
            supplied = value
            break
    if not supplied:
        return None
    try:
        row = conn.execute(
            "SELECT id FROM handlers WHERE api_key_hash = ? AND active = 1 AND role = 'admin'",
            (sha256_hex(supplied),),
        ).fetchone()
    except sqlite3.Error:
        # A fresh deployment DB may not have the tracking `handlers` table yet:
        # that is an authentication failure (401), never a dropped connection.
        return None
    return row[0] if row else None
