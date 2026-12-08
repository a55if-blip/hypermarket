"""Tests for live-commerce SQLite persistence. Run: python3 test_live_store.py"""
import sqlite3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import live_room as lr
import store


def _db():
    conn = sqlite3.connect(":memory:")
    store.ensure_tables(conn)
    return conn


def _room(live=True):
    room = lr.create_room(room_id="room_1", seller_id="seller_a", title="Dhoani deals",
                          actor_id="ops_platform", role=lr.ROLE_PLATFORM)
    if live:
        room.start_stream("seller_a", lr.ROLE_SELLER)
    return room


def test_round_trip_preserves_state():
    conn = _db()
    room = _room()
    room.pin_product("seller_a", lr.ROLE_SELLER, "listing_1", None)
    room.join("buyer_1")
    room.ban_viewer("ops_platform", lr.ROLE_PLATFORM, "buyer_2")
    store.save_room(conn, room)
    loaded = store.load_room(conn, "room_1")
    assert loaded.status == lr.ROOM_LIVE
    assert loaded.seq == room.seq == 4
    assert loaded.pins == room.pins
    assert loaded.banned == frozenset({"buyer_2"})
    assert loaded.events == room.events


def test_save_is_idempotent_for_events():
    conn = _db()
    room = _room()
    store.save_room(conn, room)
    store.save_room(conn, room)
    count = conn.execute("SELECT COUNT(*) FROM live_events").fetchone()[0]
    assert count == len(room.events) == 1


def test_unpin_is_reflected_in_projection():
    conn = _db()
    room = _room()
    room.pin_product("seller_a", lr.ROLE_SELLER, "listing_1", 100)
    store.save_room(conn, room)
    room.unpin_product("seller_a", lr.ROLE_SELLER, "listing_1")
    store.save_room(conn, room)
    assert store.load_room(conn, "room_1").pins == ()
    # The event log still keeps the pin history.
    assert [e["type"] for e in store.events_after(conn, "room_1", 0)] == [
        "stream.started", "product.pinned", "product.unpinned"]


def test_events_after_filters_by_seq():
    conn = _db()
    room = _room()
    room.join("buyer_1")
    room.join("buyer_2")
    store.save_room(conn, room)
    assert [e["seq"] for e in store.events_after(conn, "room_1", 2)] == [3]


def test_raw_backward_status_and_seq_decrease_are_rejected():
    conn = _db()
    room = _room(live=False)
    room.start_stream("seller_a", lr.ROLE_SELLER)
    room.end_stream("seller_a", lr.ROLE_SELLER)
    store.save_room(conn, room)
    for sql in ("UPDATE live_rooms SET status='live' WHERE room_id='room_1'",
                "UPDATE live_rooms SET seq=0 WHERE room_id='room_1'"):
        try:
            conn.execute(sql)
        except sqlite3.IntegrityError as err:
            assert "forward-only" in str(err)
        else:
            raise AssertionError(f"expected rejection: {sql}")


def test_live_events_are_append_only():
    conn = _db()
    store.save_room(conn, _room())
    for sql in ("UPDATE live_events SET actor_id='x'",
                "DELETE FROM live_events"):
        try:
            conn.execute(sql)
        except sqlite3.IntegrityError as err:
            assert "FR-012" in str(err)
        else:
            raise AssertionError(f"expected rejection: {sql}")


def test_unknown_room_is_none():
    assert store.load_room(_db(), "nope") is None


def test_load_detects_projection_drift():
    conn = _db()
    store.save_room(conn, _room())
    conn.execute("DROP TRIGGER trg_live_rooms_forward_only")
    conn.execute("UPDATE live_rooms SET seq=7 WHERE room_id='room_1'")
    try:
        store.load_room(conn, "room_1")
    except ValueError as err:
        assert "drift" in str(err)
    else:
        raise AssertionError("tampered seq must be detected")


def test_list_rooms_summarises():
    conn = _db()
    store.save_room(conn, _room())
    assert store.list_rooms(conn) == [
        {"room_id": "room_1", "seller_id": "seller_a", "title": "Dhoani deals",
         "status": "live", "seq": 1}]


def test_stale_same_seq_writer_is_rejected_and_projection_follows_log():
    conn = _db()
    room = _room()
    room.pin_product("seller_a", lr.ROLE_SELLER, "base", 100)
    store.save_room(conn, room)
    a = store.load_room(conn, "room_1")
    b = store.load_room(conn, "room_1")
    a.pin_product("seller_a", lr.ROLE_SELLER, "a", 10)
    b.pin_product("seller_a", lr.ROLE_SELLER, "b", 20)
    assert a.seq == b.seq, "both writers advanced independently to the same seq"
    store.save_room(conn, a)
    try:
        store.save_room(conn, b)
    except ValueError as err:
        assert "stale room write" in str(err), err
    else:
        raise AssertionError("a stale same-seq write must be rejected")
    final = store.load_room(conn, "room_1")
    assert {pin.listing_id for pin in final.pins} == {"base", "a"}
    log_pins, _ = store.project_events(store.events_after(conn, "room_1", 0))
    assert set(log_pins) == {pin.listing_id for pin in final.pins}


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
