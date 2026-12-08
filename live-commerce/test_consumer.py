"""Tests for the live intent -> escrow consumer. Run: python3 test_consumer.py"""
import json
import sqlite3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import consumer
import live_room as lr
import store


def _db_with_room():
    conn = sqlite3.connect(":memory:")
    store.ensure_tables(conn)
    consumer.ensure_tables(conn)
    room = lr.create_room(room_id="room_1", seller_id="seller_a", title="Dhoani deals",
                          actor_id="ops_platform", role=lr.ROLE_PLATFORM)
    room.start_stream("seller_a", lr.ROLE_SELLER)
    room.pin_product("seller_a", lr.ROLE_SELLER, "listing_priced", 1500)
    room.pin_product("seller_a", lr.ROLE_SELLER, "listing_unpriced", None)
    room.purchase_intent("buyer_1", "listing_priced", 2)
    room.purchase_intent("buyer_2", "listing_unpriced", 1)
    store.save_room(conn, room)
    return conn, room


def test_priced_intent_posts_exact_obligation_and_unpriced_is_quoted():
    conn, _room = _db_with_room()
    calls = []

    def fake_post(path, payload, idempotency_key=None):
        calls.append((path, payload, idempotency_key))
        return {"ok": True, "obligation": {"id": "esc_1"}}

    result = consumer.consume_once(conn, fake_post)
    assert result == {"posted": 1, "quotes": 1, "failed": 0}
    assert calls == [("/api/escrow/obligations",
                      {"package_id": "live-room_1-4", "amount_minor": 3000, "currency": "MVR"},
                      "room_1:4")]
    quote = conn.execute(
        "SELECT listing_id, qty, reason FROM live_quote_requests").fetchone()
    assert quote == ("listing_unpriced", 1, "price_not_listed")


def test_replay_is_idempotent():
    conn, _room = _db_with_room()
    calls = []
    post = lambda path, payload, idempotency_key=None: calls.append(payload) or {"ok": True}
    assert consumer.consume_once(conn, post) == {"posted": 1, "quotes": 1, "failed": 0}
    assert consumer.consume_once(conn, post) == {"posted": 0, "quotes": 0, "failed": 0}
    assert len(calls) == 1


def test_failed_submission_leaves_event_pending_for_retry():
    conn, _room = _db_with_room()
    attempts = []

    def flaky_post(path, payload, idempotency_key=None):
        attempts.append(payload)
        if len(attempts) == 1:
            raise OSError("escrow api down")
        return {"ok": True}

    assert consumer.consume_once(conn, flaky_post) == {"posted": 0, "quotes": 0, "failed": 1}
    receipts = conn.execute("SELECT COUNT(*) FROM live_consumer_receipts").fetchone()[0]
    assert receipts == 0, "no receipt may be written for a failed submission"
    assert consumer.consume_once(conn, flaky_post) == {"posted": 1, "quotes": 1, "failed": 0}
    assert conn.execute("SELECT COUNT(*) FROM live_consumer_receipts").fetchone()[0] == 2


def test_package_id_is_deterministic_and_event_scoped():
    assert consumer.package_id_for("room_1", 5) == "live-room_1-5"
    assert consumer.event_id("room_1", 5) == "room_1:5"


def test_receipt_detail_records_the_response():
    conn, _room = _db_with_room()
    consumer.consume_once(conn, lambda path, payload, idempotency_key=None: {"ok": True, "obligation": {"id": "esc_9"}})
    detail = conn.execute(
        "SELECT detail FROM live_consumer_receipts WHERE status='obligation'").fetchone()[0]
    assert json.loads(detail)["obligation"]["id"] == "esc_9"


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
