"""FR-003/A2: source provenance, approval status and retention ingestion gate.

A lead source is not ingestible just because fields are non-empty. It must be
registered, approved by a named operator, carry a recognised lawful basis, have
permitted access recorded, and keep data no longer than MAX_RETENTION_DAYS.

The gate is pure: `SourceRecord` is an immutable value and storage stays with
the caller. Existing `ingestion_gate(source=..., lawful_basis=..., retention_days=...)`
calls keep working as a field-completeness check; `is_ingestible(record)` is the
full approval-flow check.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, replace
from datetime import datetime, timezone


class ProvenanceDenied(ValueError):
    """An ingestion source is unregistered, pending, rejected, or expired."""

LAWFUL_BASES = frozenset({
    "public_crawl",
    "user_consent",
    "contract",
    "legitimate_interest",
    "legal_obligation",
})
MAX_RETENTION_DAYS = 365

STATUS_PENDING = "pending"
STATUS_APPROVED = "approved"
STATUS_REJECTED = "rejected"

# Source categories recorded in the registry (auditability). "unknown" is the
# honest default for pre-registry/legacy rows — never fabricated retroactively.
CATEGORIES = frozenset({
    "seller_feed",
    "web_crawl",
    "osm",
    "legacy",
    "unknown",
})
DEFAULT_CATEGORY = "unknown"


@dataclass(frozen=True)
class SourceRecord:
    source: str
    lawful_basis: str
    retention_days: int
    permitted_access: bool = False
    status: str = STATUS_PENDING
    approved_by: str | None = None
    rejection_reason: str | None = None
    expires_at: str | None = None
    category: str = DEFAULT_CATEGORY
    registered_at: str | None = None
    updated_at: str | None = None
    name: str | None = None
    origin: str | None = None
    approved_at: str | None = None
    revoked_at: str | None = None


def _field_error(*, source: str, lawful_basis: str, retention_days: int) -> str | None:
    if not source or not source.strip():
        return "source is required"
    if not lawful_basis or not lawful_basis.strip():
        return "lawful basis is required"
    if lawful_basis not in LAWFUL_BASES:
        return f"unknown lawful basis: {lawful_basis}"
    if retention_days <= 0:
        return "retention must be positive"
    if retention_days > MAX_RETENTION_DAYS:
        return f"retention {retention_days}d exceeds cap {MAX_RETENTION_DAYS}d"
    return None


def ingestion_gate(*, source: str, lawful_basis: str, retention_days: int) -> bool:
    """True when the source's rights and retention fields are recorded and valid."""
    return _field_error(
        source=source, lawful_basis=lawful_basis, retention_days=retention_days
    ) is None


def _parse_ts(value: str | datetime | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        text = str(value).strip()
        if len(text) == 10:  # bare date -> start-free end of that day is unsafe; use midnight UTC
            text = f"{text}T00:00:00+00:00"
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _is_expired(record: SourceRecord, now: str | datetime | None) -> bool:
    if not record.expires_at:
        return False
    try:
        expiry = _parse_ts(record.expires_at)
        at = _parse_ts(now) if now is not None else datetime.now(timezone.utc)
    except ValueError:
        return True  # unparseable expiry fails closed
    return expiry is not None and at is not None and at >= expiry


def _check_category(category: str) -> str:
    cat = (category or DEFAULT_CATEGORY).strip()
    if cat not in CATEGORIES:
        raise ValueError(
            f"unknown source category: {cat!r} (expected one of {sorted(CATEGORIES)})")
    return cat


def register_source(
    *,
    source: str,
    lawful_basis: str,
    retention_days: int,
    permitted_access: bool = False,
    expires_at: str | None = None,
    category: str = DEFAULT_CATEGORY,
    name: str | None = None,
    origin: str | None = None,
) -> SourceRecord:
    """Register a lead source in pending state; pending sources never ingest."""
    return SourceRecord(
        source=source.strip() if source else source,
        lawful_basis=lawful_basis.strip() if lawful_basis else lawful_basis,
        retention_days=retention_days,
        permitted_access=permitted_access,
        expires_at=expires_at,
        category=_check_category(category),
        name=name.strip() if name and name.strip() else None,
        origin=origin.strip() if origin and origin.strip() else None,
    )


def approval_error(record: SourceRecord, now: str | datetime | None = None) -> str | None:
    """Why a record cannot be approved/ingested, or None when it can."""
    if record.status == STATUS_REJECTED:
        return "source is rejected"
    field_error = _field_error(
        source=record.source,
        lawful_basis=record.lawful_basis,
        retention_days=record.retention_days,
    )
    if field_error:
        return field_error
    if not record.permitted_access:
        return "permitted access must be recorded"
    if (record.category or DEFAULT_CATEGORY) not in CATEGORIES:
        return f"unknown source category: {record.category!r}"
    if _is_expired(record, now):
        return "source approval is expired"
    return None


def approve_source(
    record: SourceRecord,
    approved_by: str,
    expires_at: str | None = None,
) -> SourceRecord:
    """Approve a pending record. Raises ValueError when it is not approvable."""
    if not approved_by or not approved_by.strip():
        raise ValueError("a named operator is required to approve a source")
    error = approval_error(record)
    if error:
        raise ValueError(f"cannot approve source {record.source!r}: {error}")
    return replace(
        record,
        status=STATUS_APPROVED,
        approved_by=approved_by.strip(),
        rejection_reason=None,
        expires_at=expires_at if expires_at is not None else record.expires_at,
        approved_at=_now_iso(),
        revoked_at=None,
    )


def reject_source(record: SourceRecord, reason: str) -> SourceRecord:
    """Reject/revoke a source; rejected sources can never be approved."""
    return replace(
        record,
        status=STATUS_REJECTED,
        approved_by=None,
        rejection_reason=reason.strip() or "rejected",
        revoked_at=_now_iso(),
    )


def is_ingestible(record: SourceRecord, now: str | datetime | None = None) -> bool:
    """Full gate: approved by an operator and all provenance fields valid."""
    return (
        record.status == STATUS_APPROVED
        and bool(record.approved_by)
        and approval_error(record, now=now) is None
    )


# --------------------------------------------------------------------------- #
# Persistent source registry (aggregator DB). Default-deny: a source with no
# row, a pending row, a rejected row, or an expired approval cannot ingest.
# --------------------------------------------------------------------------- #

SOURCES_DDL = """
CREATE TABLE IF NOT EXISTS sources
(
    source TEXT PRIMARY KEY,
    lawful_basis TEXT NOT NULL,
    retention_days INTEGER NOT NULL,
    permitted_access INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected')),
    approved_by TEXT,
    rejection_reason TEXT,
    expires_at TEXT,
    category TEXT NOT NULL DEFAULT 'unknown',
    registered_at TEXT,
    updated_at TEXT,
    name TEXT,
    origin TEXT,
    approved_at TEXT,
    revoked_at TEXT
);
"""

SOURCE_EVENTS_DDL = """
CREATE TABLE IF NOT EXISTS source_events
(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    event TEXT NOT NULL CHECK (event IN ('registered', 'approved', 'rejected')),
    actor TEXT,
    reason TEXT,
    created_at TEXT NOT NULL
);
"""

_SOURCE_COLUMNS = (
    ("category", "TEXT NOT NULL DEFAULT 'unknown'"),
    ("registered_at", "TEXT"),
    ("updated_at", "TEXT"),
    ("name", "TEXT"),
    ("origin", "TEXT"),
    ("approved_at", "TEXT"),
    ("revoked_at", "TEXT"),
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_sources_table(conn: sqlite3.Connection) -> None:
    """Create registry tables; lazily migrate pre-existing `sources` tables
    in place (adds category/timestamps columns; existing rows preserved,
    category defaults to 'unknown' — history is never fabricated)."""
    conn.execute(SOURCES_DDL)
    conn.execute(SOURCE_EVENTS_DDL)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(sources)")}
    for name, decl in _SOURCE_COLUMNS:
        if name not in cols:
            conn.execute(f"ALTER TABLE sources ADD COLUMN {name} {decl}")


def _record_event(conn: sqlite3.Connection, source: str, event: str,
                  actor: str | None, reason: str | None) -> None:
    conn.execute(
        "INSERT INTO source_events (source,event,actor,reason,created_at)"
        " VALUES (?,?,?,?,?)",
        (source, event, actor, reason, _now_iso()),
    )


def get_source_history(conn: sqlite3.Connection, source: str) -> list[dict]:
    """Append-only approval/rejection history for a source, oldest first."""
    ensure_sources_table(conn)
    cur = conn.execute(
        "SELECT source,event,actor,reason,created_at FROM source_events"
        " WHERE source = ? ORDER BY id ASC", (source,))
    cols = [d[0] for d in cur.description] if cur.description else []
    history = []
    for row in cur.fetchall():
        if hasattr(row, "keys"):
            history.append({k: row[k] for k in row.keys()})
        else:
            history.append(dict(zip(cols, tuple(row))))
    return history


def _row_to_record(row, cols=None) -> SourceRecord:
    if cols is None and hasattr(row, "keys"):
        cols = list(row.keys())
    def col(name):
        if cols is None or name not in cols:
            return None
        return row[cols.index(name)] if isinstance(row, tuple) else row[name]
    return SourceRecord(
        source=col("source"),
        lawful_basis=col("lawful_basis"),
        retention_days=int(col("retention_days") or 0),
        permitted_access=bool(col("permitted_access")),
        status=col("status") or STATUS_PENDING,
        approved_by=col("approved_by"),
        rejection_reason=col("rejection_reason"),
        expires_at=col("expires_at"),
        category=col("category") or DEFAULT_CATEGORY,
        registered_at=col("registered_at"),
        updated_at=col("updated_at"),
        name=col("name"),
        origin=col("origin"),
        approved_at=col("approved_at"),
        revoked_at=col("revoked_at"),
    )


def get_source(conn: sqlite3.Connection, source: str) -> SourceRecord | None:
    ensure_sources_table(conn)
    cur = conn.execute("SELECT * FROM sources WHERE source = ?", (source,))
    row = cur.fetchone()
    if row is None:
        return None
    cols = [d[0] for d in cur.description] if cur.description else None
    if hasattr(row, "keys"):
        return _row_to_record(row)
    return _row_to_record(tuple(row), cols)


def register_source_in_db(
    conn: sqlite3.Connection,
    *,
    source: str,
    lawful_basis: str,
    retention_days: int,
    permitted_access: bool = False,
    expires_at: str | None = None,
    category: str = DEFAULT_CATEGORY,
    actor: str | None = None,
    name: str | None = None,
    origin: str | None = None,
) -> SourceRecord:
    """Insert a pending source if absent; never downgrades an existing row.
    A newly inserted row records `registered_at` and a `registered` event."""
    cat = _check_category(category)
    ensure_sources_table(conn)
    now = _now_iso()
    clean_source = source.strip() if source else source
    cur = conn.execute(
        "INSERT OR IGNORE INTO sources (source,lawful_basis,retention_days,"
        "permitted_access,status,expires_at,category,registered_at,updated_at,"
        "name,origin)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (clean_source,
         lawful_basis.strip() if lawful_basis else lawful_basis,
         retention_days, int(bool(permitted_access)), STATUS_PENDING, expires_at,
         cat, now, now,
         name.strip() if name and name.strip() else None,
         origin.strip() if origin and origin.strip() else None),
    )
    if cur.rowcount == 1:
        _record_event(conn, clean_source, "registered", actor, None)
    existing = get_source(conn, source)
    assert existing is not None
    return existing


def _save_record(conn: sqlite3.Connection, record: SourceRecord,
                 actor: str | None = None) -> SourceRecord:
    """Persist current state (preserving `registered_at`) and append the
    corresponding history event. History is never rewritten."""
    now = _now_iso()
    existing = get_source(conn, record.source)
    registered_at = (existing.registered_at if existing else None) \
        or record.registered_at or now
    if existing is None:
        _record_event(conn, record.source, "registered", None, None)
    approved_at = now if record.status == STATUS_APPROVED else (
        existing.approved_at if existing else record.approved_at)
    revoked_at = now if record.status == STATUS_REJECTED else (
        existing.revoked_at if existing else record.revoked_at)
    if record.status == STATUS_APPROVED:
        revoked_at = None
    conn.execute(
        "INSERT INTO sources (source,lawful_basis,retention_days,permitted_access,"
        "status,approved_by,rejection_reason,expires_at,category,registered_at,updated_at,"
        "name,origin,approved_at,revoked_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(source) DO UPDATE SET lawful_basis=excluded.lawful_basis,"
        " retention_days=excluded.retention_days,"
        " permitted_access=excluded.permitted_access, status=excluded.status,"
        " approved_by=excluded.approved_by,"
        " rejection_reason=excluded.rejection_reason, expires_at=excluded.expires_at,"
        " category=excluded.category, updated_at=excluded.updated_at,"
        " name=COALESCE(excluded.name, sources.name),"
        " origin=COALESCE(excluded.origin, sources.origin),"
        " approved_at=excluded.approved_at, revoked_at=excluded.revoked_at",
        (record.source, record.lawful_basis, record.retention_days,
         int(bool(record.permitted_access)), record.status, record.approved_by,
         record.rejection_reason, record.expires_at,
         _check_category(record.category or DEFAULT_CATEGORY), registered_at, now,
         record.name, record.origin, approved_at, revoked_at),
    )
    if record.status == STATUS_APPROVED:
        _record_event(conn, record.source, "approved", record.approved_by, None)
    elif record.status == STATUS_REJECTED:
        _record_event(conn, record.source, "rejected", actor, record.rejection_reason)
    saved = get_source(conn, record.source)
    assert saved is not None
    return saved


def approve_source_in_db(
    conn: sqlite3.Connection,
    source: str,
    approved_by: str,
    expires_at: str | None = None,
) -> SourceRecord:
    record = get_source(conn, source)
    if record is None:
        raise ProvenanceDenied(f"source {source!r} is not registered")
    return _save_record(conn, approve_source(record, approved_by, expires_at=expires_at))


def reject_source_in_db(conn: sqlite3.Connection, source: str, reason: str,
                        actor: str | None = None) -> SourceRecord:
    record = get_source(conn, source)
    if record is None:
        raise ProvenanceDenied(f"source {source!r} is not registered")
    return _save_record(conn, reject_source(record, reason), actor=actor)


def register_approved_source(conn: sqlite3.Connection, record: SourceRecord) -> SourceRecord:
    """Persist an already-approved SourceRecord (legacy-source migration).

    Idempotent: re-migrating an approved source keeps its approval and never
    downgrades it. A rejected source can never be migrated to approved.
    """
    if record.status == STATUS_REJECTED:
        raise ProvenanceDenied(f"source {record.source!r} is rejected")
    if not is_ingestible(record):
        raise ProvenanceDenied(
            f"source {record.source!r} is not approved: "
            f"{approval_error(record) or 'missing named approver'}")
    existing = get_source(conn, record.source)
    if existing is not None:
        if existing.status == STATUS_REJECTED:
            raise ProvenanceDenied(f"source {record.source!r} is rejected")
        if is_ingestible(existing):
            return existing
    return _save_record(conn, record)


def ensure_approved_source(
    conn: sqlite3.Connection,
    source: str,
    *,
    lawful_basis: str,
    retention_days: int,
    permitted_access: bool,
    approved_by: str,
    expires_at: str | None = None,
    category: str = DEFAULT_CATEGORY,
) -> SourceRecord:
    """Operator migration path: register (if new) then approve a named source."""
    record = get_source(conn, source)
    if record is None:
        record = register_source_in_db(
            conn, source=source, lawful_basis=lawful_basis,
            retention_days=retention_days, permitted_access=permitted_access,
            expires_at=expires_at, category=category, actor=approved_by)
    if is_ingestible(record):
        return record
    return approve_source_in_db(conn, source, approved_by, expires_at=expires_at)


def denial_reason(
    conn: sqlite3.Connection,
    source: str,
    source_record: SourceRecord | None = None,
    now: str | datetime | None = None,
) -> str | None:
    """None when `source` may ingest, else the human-readable denial reason.

    The persistent registry is the only authority: a registry row must
    exist and be currently approved. A caller-supplied `source_record` is
    never trusted for authorization — with no registry row the source is
    denied as unregistered, and with a row the row's current status decides
    (a caller-retained approved record cannot survive DB revocation/expiry,
    and a fabricated record cannot substitute for registration). Legacy
    in-memory records enter only through the audited registration paths
    (`register_approved_source` / `ensure_approved_source`), which persist
    the source and its approval history before any ingestion.
    """
    if source_record is not None and source_record.source != source:
        return (f"source_record {source_record.source!r} does not match "
                f"source {source!r}")
    record = get_source(conn, source)
    if record is None:
        return f"source {source!r} is not registered"
    if is_ingestible(record, now=now):
        return None
    detail = approval_error(record, now=now)
    if detail:
        return f"source {source!r}: {detail}"
    return f"source {source!r} is not approved (status={record.status})"


def require_ingestible(
    conn: sqlite3.Connection,
    source: str,
    source_record: SourceRecord | None = None,
    now: str | datetime | None = None,
) -> SourceRecord:
    """Return the ingestible registry record or raise ProvenanceDenied.

    Default-deny at every persistence boundary: only a currently approved,
    unexpired persistent registry row qualifies. A supplied `source_record`
    is accepted for call compatibility (and mismatch checking) but never
    returned or trusted — unregistered/fabricated records raise here.
    """
    reason = denial_reason(conn, source, source_record=source_record, now=now)
    if reason is not None:
        raise ProvenanceDenied(reason)
    record = get_source(conn, source)
    assert record is not None  # denial_reason passed only for a registry row
    return record
