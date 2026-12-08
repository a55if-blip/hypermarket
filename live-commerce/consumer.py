"""Consume live purchase-intent events into escrow obligations.

Reads `purchase.intent` events from the live event log, maps them through
`escrow_bridge`, submits priced intents to the admin-backend escrow API and
records unpriced ones as quote requests. A durable receipt per event makes
replays idempotent; an event without a receipt is retried.

Honest limit: the remote escrow call and the local receipt cannot share one
transaction, so a crash between them is at-least-once. A server-side
idempotency key on the escrow API would close that window.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

import escrow_bridge

STATUS_OBLIGATION = "obligation"
STATUS_QUOTE = "quote"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS live_consumer_receipts (
            event_id   TEXT PRIMARY KEY,
            room_id    TEXT NOT NULL,
            status     TEXT NOT NULL CHECK (status IN ('obligation','quote')),
            detail     TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS live_quote_requests (
            event_id   TEXT PRIMARY KEY REFERENCES live_consumer_receipts(event_id),
            room_id    TEXT NOT NULL,
            listing_id TEXT NOT NULL,
            qty        INTEGER NOT NULL,
            reason     TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )


def event_id(room_id: str, seq: int) -> str:
    return f"{room_id}:{seq}"


def package_id_for(room_id: str, seq: int) -> str:
    """Deterministic package id for a live purchase; never invents a real one."""
    return f"live-{room_id}-{seq}"


def pending_intents(conn: sqlite3.Connection, limit: int = 100) -> list[dict]:
    rows = conn.execute(
        """SELECT e.room_id, e.seq, e.payload
             FROM live_events e
             LEFT JOIN live_consumer_receipts r
                    ON r.event_id = e.room_id || ':' || e.seq
            WHERE e.type = 'purchase.intent' AND r.event_id IS NULL
            ORDER BY e.room_id, e.seq
            LIMIT ?""",
        (limit,),
    )
    return [
        {"event_id": event_id(room_id, seq), "room_id": room_id, "seq": seq,
         "payload": json.loads(payload)}
        for room_id, seq, payload in rows
    ]


def consume_once(conn: sqlite3.Connection, post, *, currency: str = "MVR",
                 limit: int = 100) -> dict:
    """Process pending intents once. Stops at the first failed submission."""
    posted = quotes = failed = 0
    for event in pending_intents(conn, limit):
        mapped = escrow_bridge.obligation_from_intent(
            event["payload"],
            package_id=package_id_for(event["room_id"], event["seq"]),
            currency=currency,
        )
        if mapped["action"] == escrow_bridge.ACTION_QUOTE_REQUEST:
            with conn:
                conn.execute(
                    """INSERT OR IGNORE INTO live_consumer_receipts
                         (event_id, room_id, status, detail, created_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    (event["event_id"], event["room_id"], STATUS_QUOTE,
                     mapped["reason"], _now()),
                )
                conn.execute(
                    """INSERT OR IGNORE INTO live_quote_requests
                         (event_id, room_id, listing_id, qty, reason, created_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (event["event_id"], event["room_id"], mapped["listing_id"],
                     mapped["qty"], mapped["reason"], _now()),
                )
            quotes += 1
            continue

        try:
            response = escrow_bridge.submit(
                mapped, post, idempotency_key=event["event_id"]
            )
        except Exception:
            # Leave the event un-receipted so a later run retries it.
            failed += 1
            break
        with conn:
            conn.execute(
                """INSERT OR IGNORE INTO live_consumer_receipts
                     (event_id, room_id, status, detail, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (event["event_id"], event["room_id"], STATUS_OBLIGATION,
                 json.dumps(response, sort_keys=True), _now()),
            )
        posted += 1
    return {"posted": posted, "quotes": quotes, "failed": failed}
