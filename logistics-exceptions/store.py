"""Persistence for exceptions. Append-only event log per exception."""
from __future__ import annotations

import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

import rules

HERE = Path(__file__).parent
DEFAULT_DB = Path(os.environ.get("EXCEPTIONS_DB", HERE / "exceptions.db"))


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(d: datetime) -> str:
    return d.isoformat(timespec="seconds")


def connect(path: Path | str = DEFAULT_DB) -> sqlite3.Connection:
    c = sqlite3.connect(str(path), timeout=15, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    return c


def init_db(c: sqlite3.Connection) -> None:
    c.executescript((HERE / "schema.sql").read_text())


def _id(p: str) -> str:
    return f"{p}_{uuid.uuid4().hex[:16]}"

def _log(c, exc_id: str, actor: str, action: str, note: str | None = None) -> None:
    c.execute(
        "INSERT INTO exception_events (id,exception_id,at,actor,action,note)"
        " VALUES (?,?,?,?,?,?)",
        (_id("ev"), exc_id, iso(now()), actor, action, note),
    )


def raise_exception(c, *, type_: str, package_id: str, detail: str | None = None,
                    severity: str | None = None, is_a_item: bool = False,
                    origin: str | None = None, destination: str | None = None,
                    actor: str = "system") -> dict:
    if type_ not in rules.VALID_TYPES:
        raise ValueError(f"unknown exception type: {type_!r}")
    sev = severity or rules.EXCEPTION_TYPES[type_][0]
    if sev not in rules.VALID_SEVERITIES:
        raise ValueError(f"unknown severity: {sev!r}")

    at = now()
    level = rules.raise_level(sev, is_a_item)
    eid = _id("exc")
    c.execute(
        "INSERT INTO exceptions (id,package_id,type,severity,status,detail,"
        "raised_at,due_at,origin,destination,is_a_item)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (eid, package_id, type_, sev, "OPEN", detail, iso(at),
         iso(rules.resolve_due(at, sev)), origin, destination, int(is_a_item)),
    )
    _log(c, eid, actor, "RAISED", f"{type_} [{sev}] level {level}")
    if level >= 2:
        escalate(c, eid, to_level=level, actor=actor, auto=True)
    return get(c, eid)


def escalate(c, exception_id: str, to_level: int, actor: str,
             note: str | None = None, auto: bool = False) -> dict:
    if to_level > rules.MAX_LEVEL:
        raise ValueError(f"level {to_level} exceeds chain max {rules.MAX_LEVEL}")
    row = c.execute("SELECT * FROM exceptions WHERE id=?", (exception_id,)).fetchone()
    if row is None:
        raise KeyError(exception_id)
    at = now()
    c.execute(
        "UPDATE exceptions SET status='ESCALATED', escalated_at=? WHERE id=?",
        (iso(at), exception_id),
    )
    _log(c, exception_id, actor, "ESCALATED",
         note or f"-> L{to_level} {rules.ESCALATION_CHAIN[to_level]['role']}"
                 + (" (auto)" if auto else ""))
    return get(c, exception_id)

def resolve(c, exception_id: str, resolution: str, actor: str = "system") -> dict:
    at = now()
    c.execute(
        "UPDATE exceptions SET status='RESOLVED', resolved_at=?, resolution=?"
        " WHERE id=?",
        (iso(at), resolution, exception_id),
    )
    _log(c, exception_id, actor, "RESOLVED", resolution)
    return get(c, exception_id)


def close(c, exception_id: str, actor: str = "system", note: str | None = None) -> dict:
    c.execute("UPDATE exceptions SET status='CLOSED' WHERE id=?", (exception_id,))
    _log(c, exception_id, actor, "CLOSED", note)
    return get(c, exception_id)


def get(c, exception_id: str) -> dict:
    row = c.execute("SELECT * FROM exceptions WHERE id=?", (exception_id,)).fetchone()
    if row is None:
        raise KeyError(exception_id)
    d = dict(row)
    d["events"] = [dict(r) for r in c.execute(
        "SELECT at,actor,action,note FROM exception_events"
        " WHERE exception_id=? ORDER BY at", (exception_id,))]
    return d


def open_exceptions(c, severity: str | None = None) -> list[dict]:
    q = "SELECT * FROM exceptions WHERE status IN ('OPEN','ESCALATED')"
    args: tuple = ()
    if severity:
        q += " AND severity=?"
        args = (severity,)
    q += " ORDER BY due_at"
    return [dict(r) for r in c.execute(q, args)]


def breached(c, at: datetime | None = None) -> list[dict]:
    """Open exceptions past their SLA deadline. The report that matters."""
    ref = iso(at or now())
    rows = c.execute(
        "SELECT * FROM exceptions WHERE status IN ('OPEN','ESCALATED')"
        " AND due_at < ? ORDER BY due_at", (ref,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["hours_late"] = round(
            (datetime.fromisoformat(ref) - datetime.fromisoformat(d["due_at"]))
            .total_seconds() / 3600, 1)
        out.append(d)
    return out
