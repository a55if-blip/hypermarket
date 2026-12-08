"""Tests for the live-room catalog display consumer. Run: python3 test_catalog_consumer.py"""
import json
import sqlite3
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import catalog_consumer as display
import live_room as lr
import store


def _event(event_id, seller_id, title, price_label="MVR 100.00", kind="goods"):
    return {"topic": display.TOPIC, "event_id": event_id,
            "payload": {"kind": kind, "offer_id": event_id.split(":")[-1],
                        "seller_id": seller_id, "seller_name": seller_id,
                        "title": title, "price_label": price_label,
                        "price_mvr": None if price_label == "not listed" else 100.0}}


def _room_db():
    conn = sqlite3.connect(":memory:")
    store.ensure_tables(conn)
    room = lr.create_room(room_id="room_1", seller_id="seller_a", title="Dhoani deals",
                          actor_id="ops_platform", role=lr.ROLE_PLATFORM)
    room.start_stream("seller_a", lr.ROLE_SELLER)
    room.pin_product("seller_a", lr.ROLE_SELLER, "listing_priced", 1500)
    room.pin_product("seller_a", lr.ROLE_SELLER, "listing_unpriced", None)
    store.save_room(conn, room)
    return conn


def _topic(tmp, events, partial=False):
    path = Path(tmp) / "topic.jsonl"
    with open(path, "w", encoding="utf-8") as handle:
        for event in events:
            handle.write(json.dumps(event) + "\n")
        handle.write("{not json}\n")
        if partial:
            handle.write('{"event_id": "catalog:partial"')  # no newline yet
    return path


def test_read_events_skips_malformed_and_keeps_partial():
    with tempfile.TemporaryDirectory() as tmp:
        path = _topic(tmp, [_event("catalog:a", "seller_a", "A")], partial=True)
        events, offset = display.read_events(path)
        assert [e["event_id"] for e in events] == ["catalog:a"]
        assert offset == path.stat().st_size - len('{"event_id": "catalog:partial"')
        # Completing the partial line is picked up on the next read.
        with open(path, "a", encoding="utf-8") as handle:
            handle.write('}\n')
        events, _ = display.read_events(path, offset)
        assert [e["event_id"] for e in events] == ["catalog:partial"]


def test_cursor_resumes_and_second_pass_is_empty():
    with tempfile.TemporaryDirectory() as tmp:
        path = _topic(tmp, [_event("catalog:a", "seller_a", "A")])
        conn = _room_db()
        first = display.consume_once(conn, path, "room_1")
        assert first["read"] == 1
        second = display.consume_once(conn, path, "room_1")
        assert second["read"] == 0 and second["offset"] == first["offset"]


def test_two_rooms_have_independent_cursors():
    with tempfile.TemporaryDirectory() as tmp:
        path = _topic(tmp, [_event("catalog:a", "seller_a", "A")])
        conn = _room_db()
        display.consume_once(conn, path, "room_1")
        assert display.cursor_offset(conn, "room_1") == path.stat().st_size
        assert display.cursor_offset(conn, "room_2") == 0
        second = display.read_room_events(conn, path, "room_2")
        assert second["read"] == 1


def test_cursor_is_not_committed_before_the_view_succeeds():
    with tempfile.TemporaryDirectory() as tmp:
        path = _topic(tmp, [_event("catalog:a", "seller_a", "A")])
        conn = _room_db()
        result = display.read_room_events(conn, path, "missing_room")
        try:
            display.room_view(conn, "missing_room", result["events"])
        except ValueError:
            pass
        else:
            raise AssertionError("expected the view to fail")
        assert display.cursor_offset(conn, "missing_room") == 0, "failed view must not advance"
        display.commit_cursor(conn, "missing_room", result["offset"])
        assert display.cursor_offset(conn, "missing_room") == result["offset"]


def test_latest_by_event_keeps_newest():
    events = [_event("catalog:a", "seller_a", "old"), _event("catalog:a", "seller_a", "new")]
    latest = display.latest_by_event(events)
    assert len(latest) == 1 and latest[0]["payload"]["title"] == "new"


def test_room_view_filters_to_room_seller_and_keeps_pins():
    conn = _room_db()
    events = [_event("catalog:a", "seller_a", "Mine"),
              _event("catalog:b", "seller_b", "Other"),
              _event("catalog:c", "seller_a", "Unpriced", price_label="not listed")]
    view = display.room_view(conn, "room_1", events)
    assert view["room"]["status"] == "live"
    assert [item["title"] for item in view["catalog"]] == ["Mine", "Unpriced"]
    assert view["pinned"] == [{"listing_id": "listing_priced", "unit_price_minor": 1500},
                             {"listing_id": "listing_unpriced", "unit_price_minor": None}]


def test_room_view_unknown_room_raises():
    conn = _room_db()
    try:
        display.room_view(conn, "nope", [])
    except ValueError as err:
        assert "not found" in str(err)
    else:
        raise AssertionError("unknown room must raise")


def test_render_shows_room_pins_and_catalog():
    conn = _room_db()
    events = [_event("catalog:a", "seller_a", "Mine", price_label="not listed")]
    text = display.render(display.room_view(conn, "room_1", events))
    assert "Room room_1 · Dhoani deals · live" in text
    assert "not listed" in text
    assert "MVR 15.00" in text  # 1500 minor units
    assert "[goods] Mine" in text


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
