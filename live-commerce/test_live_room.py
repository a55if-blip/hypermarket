"""Tests for the live-commerce room state. Run: python3 test_live_room.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import live_room as lr


def _room(status=lr.ROOM_SCHEDULED):
    room = lr.create_room(room_id="room_1", seller_id="seller_a", title="Dhoani deals",
                          actor_id="ops_platform", role=lr.ROLE_PLATFORM)
    if status == lr.ROOM_LIVE:
        room.start_stream("seller_a", lr.ROLE_SELLER)
    return room


def _expect_error(fn, needle):
    try:
        fn()
    except lr.LiveRoomError as err:
        assert needle in str(err), f"expected {needle!r} in {err}"
    else:
        raise AssertionError(f"expected LiveRoomError containing {needle!r}")


def test_platform_creates_scheduled_room():
    room = _room()
    assert room.status == lr.ROOM_SCHEDULED
    assert room.events == []


def test_seller_cannot_create_room_for_another_seller():
    _expect_error(lambda: lr.create_room(
        room_id="room_2", seller_id="seller_b", title="x",
        actor_id="seller_a", role=lr.ROLE_SELLER), "cannot create")


def test_buyer_cannot_start_stream():
    room = _room()
    _expect_error(lambda: room.start_stream("buyer_1", lr.ROLE_BUYER), "cannot control")


def test_host_starts_and_ends_stream():
    room = _room()
    started = room.start_stream("seller_a", lr.ROLE_SELLER)
    ended = room.end_stream("seller_a", lr.ROLE_SELLER)
    assert room.status == lr.ROOM_ENDED
    assert (started["seq"], ended["seq"]) == (1, 2)
    assert [e["type"] for e in room.events] == ["stream.started", "stream.ended"]


def test_products_only_pin_while_live():
    room = _room()
    _expect_error(lambda: room.pin_product(
        "seller_a", lr.ROLE_SELLER, "listing_1", 1000), "while live")


def test_pin_preserves_null_price_and_rejects_duplicates():
    room = _room(lr.ROOM_LIVE)
    event = room.pin_product("seller_a", lr.ROLE_SELLER, "listing_1", None)
    assert event["payload"]["unit_price_minor"] is None
    assert room.pin("listing_1").unit_price_minor is None
    _expect_error(lambda: room.pin_product(
        "seller_a", lr.ROLE_SELLER, "listing_1", 500), "already pinned")


def test_purchase_intent_uses_pinned_price():
    room = _room(lr.ROOM_LIVE)
    room.pin_product("seller_a", lr.ROLE_SELLER, "listing_1", 1500)
    intent = room.purchase_intent("buyer_1", "listing_1", 3)
    assert intent == {"listing_id": "listing_1", "qty": 3,
                      "unit_price_minor": 1500, "amount_minor": 4500}


def test_purchase_intent_preserves_null_price():
    room = _room(lr.ROOM_LIVE)
    room.pin_product("seller_a", lr.ROLE_SELLER, "listing_1", None)
    intent = room.purchase_intent("buyer_1", "listing_1", 2)
    assert intent["unit_price_minor"] is None
    assert intent["amount_minor"] is None


def test_purchase_intent_rejects_non_integer_qty():
    room = _room(lr.ROOM_LIVE)
    room.pin_product("seller_a", lr.ROLE_SELLER, "listing_1", 100)
    for qty in ("2", 1.5, True, 0, -1):
        _expect_error(lambda q=qty: room.purchase_intent("buyer_1", "listing_1", q), "qty")


def test_purchase_intent_requires_pinned_listing_and_live_stream():
    room = _room(lr.ROOM_LIVE)
    _expect_error(lambda: room.purchase_intent("buyer_1", "listing_x", 1), "not pinned")
    scheduled = _room()
    _expect_error(lambda: scheduled.purchase_intent("buyer_1", "listing_x", 1), "live")


def test_banned_viewer_cannot_join_chat_or_buy():
    room = _room(lr.ROOM_LIVE)
    room.pin_product("seller_a", lr.ROLE_SELLER, "listing_1", 100)
    room.ban_viewer("ops_platform", lr.ROLE_PLATFORM, "buyer_1")
    _expect_error(lambda: room.join("buyer_1"), "banned")
    _expect_error(lambda: room.post_chat("buyer_1", "hi"), "banned")
    _expect_error(lambda: room.purchase_intent("buyer_1", "listing_1", 1), "banned")


def test_platform_can_force_end_and_ended_is_terminal():
    room = _room(lr.ROOM_LIVE)
    room.end_stream("ops_platform", lr.ROLE_PLATFORM)
    assert room.status == lr.ROOM_ENDED
    _expect_error(lambda: room.join("buyer_1"), "cannot be reopened")
    _expect_error(lambda: room.start_stream("seller_a", lr.ROLE_SELLER), "cannot be reopened")


def test_event_replay_is_monotonic_and_filterable():
    room = _room(lr.ROOM_LIVE)
    room.join("buyer_1")
    room.pin_product("seller_a", lr.ROLE_SELLER, "listing_1", 100)
    room.post_chat("buyer_1", "is it available?")
    seqs = [e["seq"] for e in room.events]
    assert seqs == sorted(seqs) == list(range(1, len(seqs) + 1))
    tail = room.events_since(2)
    assert [e["seq"] for e in tail] == [3, 4]


def test_chat_is_bounded_and_non_empty():
    room = _room(lr.ROOM_LIVE)
    _expect_error(lambda: room.post_chat("buyer_1", "   "), "chat text")
    _expect_error(lambda: room.post_chat("buyer_1", "x" * (lr.MAX_CHAT_CHARS + 1)), "exceeds")


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
