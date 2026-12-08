"""Display a live room alongside the seller catalog topic.

Tails the Zero Wazan `maldiv.live.seller.catalog` JSONL topic from a durable
byte cursor, keeps the latest event per item, and merges it with a live room's
pins and status. Read-only against the room; the cursor lives in SQLite.

Usage:
    python3 catalog_consumer.py --db live.db --room room_1
    python3 catalog_consumer.py --db live.db --room room_1 --watch --polls 5
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import store

CONSUMER = "room_display"
TOPIC = "maldiv.live.seller.catalog"


def default_topic_path() -> Path:
    return (Path(__file__).resolve().parents[1] / "zero-wazan-kernel" / "out"
            / "kafka_topics" / f"{TOPIC}.jsonl")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_cursor_table(conn: sqlite3.Connection) -> None:
    # One cursor per (consumer, room): viewing room B must not consume room A.
    conn.execute(
        """CREATE TABLE IF NOT EXISTS catalog_room_cursors (
               consumer    TEXT NOT NULL,
               room_id     TEXT NOT NULL,
               byte_offset INTEGER NOT NULL,
               updated_at  TEXT NOT NULL,
               PRIMARY KEY (consumer, room_id)
           )"""
    )
    conn.commit()


def read_events(path: str | Path, offset: int = 0) -> tuple[list[dict], int]:
    """Read complete JSONL lines from a byte offset.

    Malformed complete lines are skipped; a trailing partial line is left
    unconsumed so the cursor never skips the rest of a later write.
    """
    with open(path, "rb") as handle:
        handle.seek(offset)
        data = handle.read()
    events: list[dict] = []
    position = 0
    while True:
        newline = data.find(b"\n", position)
        if newline == -1:
            break
        raw = data[position:newline + 1]
        position = newline + 1
        try:
            events.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return events, offset + position


def latest_by_event(events: list[dict]) -> list[dict]:
    """One event per event_id, keeping the newest occurrence."""
    latest: dict[str, dict] = {}
    for event in events:
        latest[event.get("event_id")] = event
    return list(latest.values())


def cursor_offset(conn: sqlite3.Connection, room_id: str,
                  consumer: str = CONSUMER) -> int:
    ensure_cursor_table(conn)
    row = conn.execute(
        "SELECT byte_offset FROM catalog_room_cursors WHERE consumer = ? AND room_id = ?",
        (consumer, room_id),
    ).fetchone()
    return row[0] if row else 0


def read_room_events(conn: sqlite3.Connection, path: str | Path, room_id: str,
                     consumer: str = CONSUMER) -> dict:
    """Read new events for one room without advancing the cursor."""
    offset = cursor_offset(conn, room_id, consumer)
    events, new_offset = read_events(path, offset)
    return {"events": events, "offset": new_offset, "read": len(events)}


def commit_cursor(conn: sqlite3.Connection, room_id: str, offset: int,
                  consumer: str = CONSUMER) -> None:
    with conn:
        conn.execute(
            """INSERT INTO catalog_room_cursors (consumer, room_id, byte_offset, updated_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(consumer, room_id) DO UPDATE SET
                   byte_offset = excluded.byte_offset,
                   updated_at  = excluded.updated_at""",
            (consumer, room_id, offset, _now()),
        )


def consume_once(conn: sqlite3.Connection, path: str | Path, room_id: str,
                 consumer: str = CONSUMER) -> dict:
    """Read and commit in one call; the CLI commits only after a successful view."""
    result = read_room_events(conn, path, room_id, consumer)
    commit_cursor(conn, room_id, result["offset"], consumer)
    return result


def room_view(conn: sqlite3.Connection, room_id: str, events: list[dict]) -> dict:
    room = store.load_room(conn, room_id)
    if room is None:
        raise ValueError(f"room {room_id} not found")
    catalog = []
    for event in latest_by_event(events):
        payload = event.get("payload") or {}
        if payload.get("seller_id") != room.seller_id:
            continue
        # Older topic lines predate the `kind` field; treat them as goods.
        catalog.append({"kind": "goods", **payload})
    catalog.sort(key=lambda item: (item.get("price_mvr") is None, item.get("title") or ""))
    return {
        "room": {"room_id": room.room_id, "seller_id": room.seller_id,
                 "title": room.title, "status": room.status, "seq": room.seq},
        "pinned": [{"listing_id": pin.listing_id,
                    "unit_price_minor": pin.unit_price_minor} for pin in room.pins],
        "catalog": catalog,
    }


def _pin_label(unit_price_minor: int | None) -> str:
    if unit_price_minor is None:
        return "not listed"
    return f"MVR {unit_price_minor / 100:,.2f}"


def render(view: dict) -> str:
    room = view["room"]
    lines = [f"Room {room['room_id']} · {room['title']} · {room['status']} "
             f"(seq {room['seq']}) · seller {room['seller_id']}", "", "Pinned:"]
    if view["pinned"]:
        lines += [f"  {_pin_label(p['unit_price_minor']):>14}  {p['listing_id']}"
                  for p in view["pinned"]]
    else:
        lines.append("  (none)")
    lines += ["", "Seller catalog:"]
    if view["catalog"]:
        lines += [f"  {item['price_label']:>14}  [{item['kind']}] {item['title'][:70]}"
                  for item in view["catalog"]]
    else:
        lines.append("  (no catalog events for this seller)")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--room", required=True)
    parser.add_argument("--topic", default=None)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--polls", type=int, default=1)
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--reset", action="store_true", help="drop the saved cursor")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    topic = Path(args.topic) if args.topic else default_topic_path()
    if not topic.exists():
        print(f"topic file not found: {topic}", file=sys.stderr)
        return 2
    conn = sqlite3.connect(args.db)
    try:
        ensure_cursor_table(conn)
        if args.reset:
            with conn:
                conn.execute(
                    "DELETE FROM catalog_room_cursors WHERE consumer = ? AND room_id = ?",
                    (CONSUMER, args.room),
                )
        for index in range(max(1, args.polls if args.watch else 1)):
            result = read_room_events(conn, topic, args.room)
            view = room_view(conn, args.room, result["events"])
            # Commit only after the view succeeds: a failed render must not lose events.
            commit_cursor(conn, args.room, result["offset"])
            print(json.dumps(view, indent=2) if args.json else render(view))
            if args.watch and index + 1 < args.polls:
                time.sleep(args.interval)
    except ValueError as err:
        print(str(err), file=sys.stderr)
        return 4
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
