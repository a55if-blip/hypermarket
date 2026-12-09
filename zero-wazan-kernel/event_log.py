"""Zero-Cost Event-Driven Substrate for Zero Wazan Kernel (Stage 0/1/2).

Provides:
- Versioned event envelope contract (version=1) shared with admin-backend
- Durable, ordered SQLite event log (`events` with global `seq`)
- `Last-Event-ID` replay + per-consumer `consumer_offsets` & `processed_events` dedupe
- `webhook_outbox` relay with exponential backoff retry & `dead_letter_queue` (DLQ)
- Idempotent projection rebuild into `aggregator.db`
- Observability metrics (outbox depth, DLQ count, consumer lag)
"""

from __future__ import annotations

import json
import sqlite3
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

# Provenance gate lives with the aggregator (sibling of zero-wazan-kernel/).
_AGGREGATOR = Path(__file__).resolve().parent.parent / "aggregator"
if str(_AGGREGATOR) not in sys.path:
    sys.path.insert(0, str(_AGGREGATOR))

import provenance  # noqa: E402

ENVELOPE_VERSION = 1


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_event_tables(conn: sqlite3.Connection) -> None:
    """Create durable event log, offsets, dedupe, DLQ, and outbox columns."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS events (
            seq            INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id       TEXT NOT NULL UNIQUE,
            topic          TEXT NOT NULL,
            event_type     TEXT NOT NULL,
            version        INTEGER NOT NULL DEFAULT 1,
            payload        TEXT NOT NULL,
            occurred_at    TEXT NOT NULL,
            correlation_id TEXT,
            causation_id   TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_events_topic_seq
            ON events (topic, seq);

        CREATE TABLE IF NOT EXISTS consumer_offsets (
            consumer_id TEXT PRIMARY KEY,
            last_seq    INTEGER NOT NULL DEFAULT 0,
            updated_at  TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS processed_events (
            consumer_id  TEXT NOT NULL,
            event_id     TEXT NOT NULL,
            processed_at TEXT NOT NULL,
            PRIMARY KEY (consumer_id, event_id)
        );

        CREATE TABLE IF NOT EXISTS dead_letter_queue (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            source      TEXT NOT NULL,
            event_id    TEXT,
            topic       TEXT,
            payload     TEXT NOT NULL,
            error       TEXT NOT NULL,
            attempts    INTEGER NOT NULL DEFAULT 1,
            failed_at   TEXT NOT NULL,
            resolved_at TEXT
        );
        """
    )

    # Migrate webhook_outbox if present to support retry/backoff/DLQ.
    tbl = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='webhook_outbox'"
    ).fetchone()
    if tbl is not None:
        cols = {
            row[1]
            for row in conn.execute("PRAGMA table_info(webhook_outbox)").fetchall()
        }
        migrations = [
            ("attempts", "ALTER TABLE webhook_outbox ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0"),
            ("last_error", "ALTER TABLE webhook_outbox ADD COLUMN last_error TEXT"),
            ("next_retry_at", "ALTER TABLE webhook_outbox ADD COLUMN next_retry_at TEXT"),
            ("delivered_at", "ALTER TABLE webhook_outbox ADD COLUMN delivered_at TEXT"),
            ("dead_lettered_at", "ALTER TABLE webhook_outbox ADD COLUMN dead_lettered_at TEXT"),
        ]
        for col, ddl in migrations:
            if col not in cols:
                conn.execute(ddl)


def validate_envelope(raw: Any) -> Dict[str, Any]:
    """Validate and normalize a versioned event envelope."""
    if not isinstance(raw, dict):
        raise ValueError("envelope must be a JSON object")

    topic = raw.get("topic")
    event_id = raw.get("event_id")
    if not isinstance(topic, str) or not topic.strip():
        raise ValueError("envelope must include non-empty topic")
    if not isinstance(event_id, str) or not event_id.strip():
        raise ValueError("envelope must include non-empty event_id")

    version = raw.get("version", ENVELOPE_VERSION)
    if not isinstance(version, int) or version != ENVELOPE_VERSION:
        raise ValueError(f"unsupported envelope version: {version!r}")

    event_type = raw.get("event_type") or raw.get("type") or topic.strip()
    if not isinstance(event_type, str) or not event_type.strip():
        raise ValueError("envelope event_type must be a non-empty string")

    payload = raw.get("payload")
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        raise ValueError("envelope payload must be a JSON object")

    occurred_at = raw.get("occurred_at") or raw.get("observed_at") or utc_now_iso()
    correlation_id = raw.get("correlation_id") or f"corr_{uuid.uuid4().hex[:12]}"
    causation_id = raw.get("causation_id")

    return {
        "event_id": event_id.strip(),
        "topic": topic.strip(),
        "event_type": event_type.strip(),
        "version": version,
        "payload": payload,
        "occurred_at": str(occurred_at),
        "correlation_id": str(correlation_id) if correlation_id is not None else None,
        "causation_id": str(causation_id) if causation_id is not None else None,
    }


def append_event(conn: sqlite3.Connection, raw: Dict[str, Any]) -> Dict[str, Any]:
    """Validate and durably append an event to `events` (idempotent on event_id)."""
    ensure_event_tables(conn)
    env = validate_envelope(raw)
    payload_json = json.dumps(env["payload"], ensure_ascii=False)

    cur = conn.execute(
        """
        INSERT OR IGNORE INTO events
            (event_id, topic, event_type, version, payload, occurred_at, correlation_id, causation_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            env["event_id"],
            env["topic"],
            env["event_type"],
            env["version"],
            payload_json,
            env["occurred_at"],
            env["correlation_id"],
            env["causation_id"],
        ),
    )
    duplicate = cur.rowcount == 0
    row = conn.execute(
        "SELECT seq, event_id, topic, event_type, version, payload, occurred_at, correlation_id, causation_id "
        "FROM events WHERE event_id = ?",
        (env["event_id"],),
    ).fetchone()
    seq = int(row[0]) if row else 0
    return {
        "seq": seq,
        "duplicate": duplicate,
        "envelope": {
            **env,
            "seq": seq,
        },
    }


def replay_events(
    conn: sqlite3.Connection,
    *,
    after_seq: int = 0,
    limit: int = 100,
    topic: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return ordered events with seq > after_seq for Last-Event-ID replay."""
    ensure_event_tables(conn)
    if topic:
        rows = conn.execute(
            """
            SELECT seq, event_id, topic, event_type, version, payload, occurred_at, correlation_id, causation_id
            FROM events
            WHERE seq > ? AND topic = ?
            ORDER BY seq ASC
            LIMIT ?
            """,
            (after_seq, topic, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT seq, event_id, topic, event_type, version, payload, occurred_at, correlation_id, causation_id
            FROM events
            WHERE seq > ?
            ORDER BY seq ASC
            LIMIT ?
            """,
            (after_seq, limit),
        ).fetchall()

    out: List[Dict[str, Any]] = []
    for r in rows:
        try:
            payload = json.loads(r[5])
        except json.JSONDecodeError:
            payload = {}
        out.append(
            {
                "seq": int(r[0]),
                "event_id": r[1],
                "topic": r[2],
                "event_type": r[3],
                "version": int(r[4]),
                "payload": payload,
                "occurred_at": r[6],
                "correlation_id": r[7],
                "causation_id": r[8],
            }
        )
    return out


def ack_consumer_offset(conn: sqlite3.Connection, consumer_id: str, seq: int) -> None:
    """Persist consumer offset monotonically."""
    ensure_event_tables(conn)
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO consumer_offsets (consumer_id, last_seq, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(consumer_id) DO UPDATE SET
            last_seq = MAX(consumer_offsets.last_seq, excluded.last_seq),
            updated_at = excluded.updated_at
        """,
        (consumer_id, int(seq), now),
    )


def mark_event_processed(conn: sqlite3.Connection, consumer_id: str, event_id: str) -> bool:
    """Return True if newly marked processed, False if already processed (dedupe)."""
    ensure_event_tables(conn)
    cur = conn.execute(
        """
        INSERT OR IGNORE INTO processed_events (consumer_id, event_id, processed_at)
        VALUES (?, ?, ?)
        """,
        (consumer_id, event_id, utc_now_iso()),
    )
    return cur.rowcount > 0


def record_dlq(
    conn: sqlite3.Connection,
    *,
    source: str,
    payload: Any,
    error: str,
    event_id: Optional[str] = None,
    topic: Optional[str] = None,
    attempts: int = 1,
) -> int:
    ensure_event_tables(conn)
    payload_str = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    cur = conn.execute(
        """
        INSERT INTO dead_letter_queue (source, event_id, topic, payload, error, attempts, failed_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (source, event_id, topic, payload_str, error, int(attempts), utc_now_iso()),
    )
    return int(cur.lastrowid or 0)


def list_dlq(conn: sqlite3.Connection, include_resolved: bool = False, limit: int = 50) -> List[Dict[str, Any]]:
    ensure_event_tables(conn)
    where = "" if include_resolved else "WHERE resolved_at IS NULL"
    rows = conn.execute(
        f"""
        SELECT id, source, event_id, topic, payload, error, attempts, failed_at, resolved_at
        FROM dead_letter_queue
        {where}
        ORDER BY id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [
        {
            "id": int(r[0]),
            "source": r[1],
            "event_id": r[2],
            "topic": r[3],
            "payload": r[4],
            "error": r[5],
            "attempts": int(r[6]),
            "failed_at": r[7],
            "resolved_at": r[8],
        }
        for r in rows
    ]


def drain_webhook_outbox(
    conn: sqlite3.Connection,
    deliver_fn: Optional[Callable[[Dict[str, Any]], None]] = None,
    *,
    max_attempts: int = 3,
    limit: int = 50,
) -> Dict[str, int]:
    """Drain pending webhook_outbox rows with retry/backoff and DLQ fallback."""
    ensure_event_tables(conn)
    tbl = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='webhook_outbox'"
    ).fetchone()
    if tbl is None:
        return {"delivered": 0, "retried": 0, "dead_lettered": 0}

    now_dt = datetime.now(timezone.utc)
    now_str = now_dt.isoformat(timespec="seconds")
    rows = conn.execute(
        """
        SELECT id, package_id, event_type, payload, created_at, COALESCE(attempts, 0)
        FROM webhook_outbox
        WHERE delivered = 0
          AND dead_lettered_at IS NULL
          AND (next_retry_at IS NULL OR next_retry_at <= ?)
        ORDER BY created_at ASC
        LIMIT ?
        """,
        (now_str, limit),
    ).fetchall()

    delivered = 0
    retried = 0
    dead_lettered = 0

    for row in rows:
        oid, pkg_id, ev_type, raw_payload, created_at, attempts = row
        try:
            parsed_payload = json.loads(raw_payload) if isinstance(raw_payload, str) else {}
            if not isinstance(parsed_payload, dict):
                parsed_payload = {"raw": raw_payload}
        except json.JSONDecodeError:
            parsed_payload = {"raw": raw_payload}

        envelope = {
            "event_id": f"outbox_{oid}",
            "topic": "maldiv.custody.tracking",
            "event_type": str(ev_type),
            "version": ENVELOPE_VERSION,
            "payload": {"package_id": pkg_id, **parsed_payload},
            "occurred_at": str(created_at),
            "causation_id": str(oid),
        }

        try:
            if deliver_fn is not None:
                deliver_fn(envelope)
            append_event(conn, envelope)
            conn.execute(
                "UPDATE webhook_outbox SET delivered = 1, delivered_at = ?, last_error = NULL WHERE id = ?",
                (now_str, oid),
            )
            delivered += 1
        except Exception as exc:  # noqa: BLE001
            next_attempt = int(attempts) + 1
            err_msg = str(exc)
            if next_attempt >= max_attempts:
                conn.execute(
                    """
                    UPDATE webhook_outbox
                    SET attempts = ?, last_error = ?, dead_lettered_at = ?
                    WHERE id = ?
                    """,
                    (next_attempt, err_msg, now_str, oid),
                )
                record_dlq(
                    conn,
                    source="webhook_outbox",
                    event_id=envelope["event_id"],
                    topic=envelope["topic"],
                    payload=envelope,
                    error=err_msg,
                    attempts=next_attempt,
                )
                dead_lettered += 1
            else:
                backoff_secs = min(300, 2 ** next_attempt)
                retry_at = (now_dt + timedelta(seconds=backoff_secs)).isoformat(timespec="seconds")
                conn.execute(
                    """
                    UPDATE webhook_outbox
                    SET attempts = ?, last_error = ?, next_retry_at = ?
                    WHERE id = ?
                    """,
                    (next_attempt, err_msg, retry_at, oid),
                )
                retried += 1

    return {"delivered": delivered, "retried": retried, "dead_lettered": dead_lettered}


def rebuild_aggregator_projection(
    tracking_conn: sqlite3.Connection,
    agg_conn: sqlite3.Connection,
    *,
    consumer_id: str = "aggregator_projection",
    from_start: bool = False,
    source_record=None,
    now=None,
) -> Dict[str, int]:
    """Project `events` into aggregator.db idempotently using processed_events.

    Provenance-gated: an event's payload `source` (default
    `event_projection`) must be an approved registry source or the event is
    denied (counted in `denied`, nothing written). Denied events are marked
    processed; approve the source and call with `from_start=True` to replay.
    """
    ensure_event_tables(tracking_conn)
    if from_start:
        tracking_conn.execute("DELETE FROM processed_events WHERE consumer_id = ?", (consumer_id,))
        tracking_conn.execute("DELETE FROM consumer_offsets WHERE consumer_id = ?", (consumer_id,))

    row = tracking_conn.execute(
        "SELECT last_seq FROM consumer_offsets WHERE consumer_id = ?",
        (consumer_id,),
    ).fetchone()
    after_seq = int(row[0]) if row else 0

    events = replay_events(tracking_conn, after_seq=after_seq, limit=1000)
    applied = 0
    skipped = 0
    denied = 0
    max_seq = after_seq

    for ev in events:
        max_seq = max(max_seq, int(ev["seq"]))
        if not mark_event_processed(tracking_conn, consumer_id, ev["event_id"]):
            skipped += 1
            continue

        if ev["topic"] in ("maldiv.sellers.submissions", "maldiv.products.offers"):
            p = ev["payload"]
            title = p.get("title") or p.get("title_raw")
            if isinstance(title, str) and title.strip():
                source = str(p.get("source") or "event_projection").strip() \
                    or "event_projection"
                denial = provenance.denial_reason(
                    agg_conn, source, source_record=source_record, now=now)
                if denial is not None:
                    denied += 1
                    skipped += 1
                    continue
                seller_name = str(p.get("seller") or p.get("seller_name") or "Mal.Div Seller").strip()
                seller_id = f"sel_{abs(hash(seller_name)) % 10**10}"
                agg_conn.execute(
                    """
                    INSERT OR IGNORE INTO sellers (id, name, status)
                    VALUES (?, ?, ?)
                    """,
                    (seller_id, seller_name, "known"),
                )
                product_id = f"prd_{ev['event_id']}"
                sig = f"prj::{ev['event_id']}"
                agg_conn.execute(
                    """
                    INSERT OR IGNORE INTO products (id, brand, canonical_name, signature, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (product_id, p.get("brand"), title.strip(), sig, ev["occurred_at"]),
                )
                offer_id = f"prj_{ev['event_id']}"
                price = p.get("price_mvr")
                price_status = "listed" if price is not None else "not_listed"
                agg_conn.execute(
                    """
                    INSERT OR IGNORE INTO offers
                        (id, product_id, seller_id, title_raw, price_mvr, price_status, condition, island, source, observed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        offer_id,
                        product_id,
                        seller_id,
                        title.strip(),
                        price,
                        price_status,
                        p.get("condition") or "New",
                        p.get("island"),
                        source,
                        ev["occurred_at"],
                    ),
                )
        applied += 1

    if max_seq > after_seq:
        ack_consumer_offset(tracking_conn, consumer_id, max_seq)

    return {"applied": applied, "skipped": skipped, "denied": denied,
            "last_seq": max_seq}


def get_observability(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Return event log depth, outbox depth, DLQ count, and consumer lag."""
    ensure_event_tables(conn)
    events_total = int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])
    latest_seq = int(conn.execute("SELECT COALESCE(MAX(seq), 0) FROM events").fetchone()[0])

    outbox_pending = 0
    outbox_delivered = 0
    outbox_dlq = 0
    tbl = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='webhook_outbox'"
    ).fetchone()
    if tbl is not None:
        outbox_pending = int(
            conn.execute(
                "SELECT COUNT(*) FROM webhook_outbox WHERE delivered = 0 AND dead_lettered_at IS NULL"
            ).fetchone()[0]
        )
        outbox_delivered = int(
            conn.execute("SELECT COUNT(*) FROM webhook_outbox WHERE delivered = 1").fetchone()[0]
        )
        outbox_dlq = int(
            conn.execute(
                "SELECT COUNT(*) FROM webhook_outbox WHERE dead_lettered_at IS NOT NULL"
            ).fetchone()[0]
        )

    dlq_unresolved = int(
        conn.execute("SELECT COUNT(*) FROM dead_letter_queue WHERE resolved_at IS NULL").fetchone()[0]
    )

    consumers: Dict[str, Dict[str, Any]] = {}
    for r in conn.execute("SELECT consumer_id, last_seq, updated_at FROM consumer_offsets").fetchall():
        last_seq = int(r[1])
        consumers[str(r[0])] = {
            "last_seq": last_seq,
            "lag": max(0, latest_seq - last_seq),
            "updated_at": r[2],
        }

    return {
        "events_total": events_total,
        "latest_seq": latest_seq,
        "outbox_pending": outbox_pending,
        "outbox_delivered": outbox_delivered,
        "outbox_dead_lettered": outbox_dlq,
        "dlq_unresolved": dlq_unresolved,
        "consumers": consumers,
    }
