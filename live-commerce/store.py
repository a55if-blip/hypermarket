"""SQLite persistence for live-commerce rooms (projection + append-only events).

The event log is the source of truth: `save_room` appends new events and
refreshes the read projections (room row, pins, bans). Triggers keep the same
discipline as the escrow store: room status is forward-only and the event log
is append-only (FR-012).
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from live_room import LiveRoom, ProductPin

ROOM_RANK = {
    "scheduled": 0,
    "live": 1,
    "ended": 2,
    "cancelled": 2,
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_tables(conn: sqlite3.Connection) -> None:
    rank_sql = " ".join(f"WHEN '{status}' THEN {rank}" for status, rank in ROOM_RANK.items())
    conn.executescript(
        f"""
        CREATE TABLE IF NOT EXISTS live_rooms (
            room_id    TEXT PRIMARY KEY,
            seller_id  TEXT NOT NULL,
            title      TEXT NOT NULL,
            status     TEXT NOT NULL
                       CHECK (status IN ('scheduled','live','ended','cancelled')),
            seq        INTEGER NOT NULL DEFAULT 0 CHECK (seq >= 0),
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS live_events (
            room_id    TEXT NOT NULL REFERENCES live_rooms(room_id),
            seq        INTEGER NOT NULL CHECK (seq > 0),
            type       TEXT NOT NULL,
            actor_id   TEXT NOT NULL,
            payload    TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (room_id, seq)
        );
        CREATE TABLE IF NOT EXISTS live_pins (
            room_id          TEXT NOT NULL,
            listing_id       TEXT NOT NULL,
            unit_price_minor INTEGER,
            pinned_at_seq    INTEGER NOT NULL,
            PRIMARY KEY (room_id, listing_id)
        );
        CREATE TABLE IF NOT EXISTS live_bans (
            room_id   TEXT NOT NULL,
            viewer_id TEXT NOT NULL,
            PRIMARY KEY (room_id, viewer_id)
        );
        CREATE TRIGGER IF NOT EXISTS trg_live_rooms_forward_only
        BEFORE UPDATE ON live_rooms
        WHEN (CASE NEW.status {rank_sql} ELSE 99 END)
           < (CASE OLD.status {rank_sql} ELSE 99 END)
           OR NEW.seq < OLD.seq
        BEGIN
            SELECT RAISE(ABORT, 'live room status is forward-only and seq cannot decrease');
        END;
        CREATE TRIGGER IF NOT EXISTS trg_live_events_no_update
        BEFORE UPDATE ON live_events
        BEGIN
            SELECT RAISE(ABORT, 'FR-012: live_events is append-only');
        END;
        CREATE TRIGGER IF NOT EXISTS trg_live_events_no_delete
        BEFORE DELETE ON live_events
        BEGIN
            SELECT RAISE(ABORT, 'FR-012: live_events is append-only');
        END;
        """
    )


def save_room(conn: sqlite3.Connection, room: LiveRoom) -> None:
    """Persist a room: upsert projection, append events, refresh pins/bans."""
    now = _now()
    with conn:
        conn.execute(
            """INSERT INTO live_rooms (room_id, seller_id, title, status, seq, created_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(room_id) DO UPDATE SET
                   seller_id = excluded.seller_id,
                   title     = excluded.title,
                   status    = excluded.status,
                   seq       = excluded.seq""",
            (room.room_id, room.seller_id, room.title, room.status, room.seq, now),
        )
        for event in room.events:
            conn.execute(
                """INSERT OR IGNORE INTO live_events
                     (room_id, seq, type, actor_id, payload, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (room.room_id, event["seq"], event["type"], event["actor_id"],
                 json.dumps(event.get("payload", {}), sort_keys=True), now),
            )
        conn.execute("DELETE FROM live_pins WHERE room_id = ?", (room.room_id,))
        conn.executemany(
            """INSERT INTO live_pins (room_id, listing_id, unit_price_minor, pinned_at_seq)
               VALUES (?, ?, ?, ?)""",
            [(room.room_id, pin.listing_id, pin.unit_price_minor, pin.pinned_at_seq)
             for pin in room.pins],
        )
        conn.execute("DELETE FROM live_bans WHERE room_id = ?", (room.room_id,))
        conn.executemany(
            "INSERT INTO live_bans (room_id, viewer_id) VALUES (?, ?)",
            [(room.room_id, viewer_id) for viewer_id in sorted(room.banned)],
        )


def load_room(conn: sqlite3.Connection, room_id: str) -> LiveRoom | None:
    row = conn.execute(
        "SELECT seller_id, title, status, seq FROM live_rooms WHERE room_id = ?",
        (room_id,),
    ).fetchone()
    if row is None:
        return None
    seller_id, title, status, seq = row
    events = events_after(conn, room_id, 0)
    if (events and events[-1]["seq"] != seq) or (not events and seq != 0):
        raise ValueError(f"room {room_id} projection drift: seq={seq}, events={len(events)}")
    pins = tuple(
        ProductPin(listing_id, unit_price_minor, pinned_at_seq)
        for listing_id, unit_price_minor, pinned_at_seq in conn.execute(
            """SELECT listing_id, unit_price_minor, pinned_at_seq
                 FROM live_pins WHERE room_id = ? ORDER BY listing_id""",
            (room_id,),
        )
    )
    banned = frozenset(
        viewer_id
        for (viewer_id,) in conn.execute(
            "SELECT viewer_id FROM live_bans WHERE room_id = ? ORDER BY viewer_id",
            (room_id,),
        )
    )
    return LiveRoom(
        room_id=room_id,
        seller_id=seller_id,
        title=title,
        status=status,
        seq=seq,
        pins=pins,
        banned=banned,
        events=events,
    )


def events_after(conn: sqlite3.Connection, room_id: str, seq: int) -> list[dict]:
    """Replay feed: events with seq greater than the last one the client saw."""
    rows = conn.execute(
        """SELECT seq, type, actor_id, payload
             FROM live_events WHERE room_id = ? AND seq > ? ORDER BY seq""",
        (room_id, seq),
    )
    return [
        {"seq": row_seq, "type": event_type, "actor_id": actor_id,
         "room_id": room_id, "payload": json.loads(payload)}
        for row_seq, event_type, actor_id, payload in rows
    ]


def list_rooms(conn: sqlite3.Connection) -> list[dict]:
    return [
        {"room_id": room_id, "seller_id": seller_id, "title": title,
         "status": status, "seq": seq}
        for room_id, seller_id, title, status, seq in conn.execute(
            "SELECT room_id, seller_id, title, status, seq FROM live_rooms ORDER BY room_id"
        )
    ]
