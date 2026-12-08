"""Tests for the operator loop + metrics. Run: python3 test_operator.py"""
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import consumer
import live_room as lr
import consumer_loop as operator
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
    return conn


def test_metrics_accumulate_and_second_run_is_idle():
    conn = _db_with_room()
    snapshot = operator.run_loop(conn, lambda path, payload, idempotency_key=None: {"ok": True}, runs=2)
    assert snapshot == {"runs": 2, "posted": 1, "quotes": 1, "failed": 0,
                        "errors": 0, "last_error": None}


def test_failed_submission_is_counted_then_retried():
    conn = _db_with_room()
    attempts = []

    def flaky(path, payload, idempotency_key=None):
        attempts.append(payload)
        if len(attempts) == 1:
            raise OSError("escrow api down")
        return {"ok": True}

    snapshot = operator.run_loop(conn, flaky, runs=2)
    assert snapshot["failed"] == 1
    assert snapshot["posted"] == 1
    assert snapshot["quotes"] == 1
    assert len(attempts) == 2, "the failed event must be retried"


def test_unexpected_errors_are_counted_without_stopping():
    conn = _db_with_room()
    conn.close()
    snapshot = operator.run_loop(conn, lambda path, payload: {}, runs=2)
    assert snapshot["runs"] == 2 and snapshot["errors"] == 2
    assert snapshot["last_error"] and "ProgrammingError" in snapshot["last_error"]


def test_sleep_only_between_runs():
    conn = _db_with_room()
    slept = []
    operator.run_loop(conn, lambda path, payload, idempotency_key=None: {"ok": True}, runs=3,
                      interval_seconds=5.0, sleep=slept.append)
    assert slept == [5.0, 5.0]


def test_metrics_file_and_callback_per_run():
    conn = _db_with_room()
    fd, path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    seen = []
    try:
        operator.run_loop(conn, lambda p, b, idempotency_key=None: {"ok": True}, runs=2,
                          on_metrics=seen.append, metrics_path=path)
        assert [s["runs"] for s in seen] == [1, 2]
        saved = json.loads(Path(path).read_text())
        assert saved["runs"] == 2 and saved["posted"] == 1
        assert not Path(path + ".tmp").exists(), "atomic write leaves no temp file"
    finally:
        os.unlink(path)


def test_api_key_prefers_env_over_argv():
    assert operator.resolve_api_key("argv-key", {"ADMIN_API_KEY": "env-key"}) == "argv-key"
    assert operator.resolve_api_key(None, {"ADMIN_API_KEY": "env-key"}) == "env-key"
    assert operator.resolve_api_key(None, {}) is None
    assert operator.resolve_api_key("  ", {"ADMIN_API_KEY": " "}) is None


def test_runs_must_be_positive():
    conn = _db_with_room()
    try:
        operator.run_loop(conn, lambda p, b, idempotency_key=None: {}, runs=0)
    except ValueError as err:
        assert "runs" in str(err)
    else:
        raise AssertionError("runs=0 must be rejected")


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
