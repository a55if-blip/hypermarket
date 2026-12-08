"""Tests for the live-commerce SSE endpoint. Run: python3 test_sse_server.py"""
import json
import os
import sqlite3
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import auth
import live_room as lr
import sse_server
import store

API_KEY = "test-admin-key"


def _seeded_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    conn = sqlite3.connect(path)
    store.ensure_tables(conn)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS handlers (id TEXT PRIMARY KEY, name TEXT, role TEXT,"
        " api_key_hash TEXT, active INTEGER, created_at TEXT)")
    conn.execute(
        "INSERT OR REPLACE INTO handlers VALUES ('hnd_test','test','admin',?,1,'2026-12-07')",
        (auth.sha256_hex(API_KEY),))
    room = lr.create_room(room_id="room_1", seller_id="seller_a", title="Dhoani deals",
                          actor_id="ops_platform", role=lr.ROLE_PLATFORM)
    room.start_stream("seller_a", lr.ROLE_SELLER)
    room.join("buyer_1")
    store.save_room(conn, room)
    conn.close()
    return path, room


def _get(url, key=API_KEY, timeout=10):
    request = urllib.request.Request(url)
    if key:
        request.add_header("x-api-key", key)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status, response.read().decode()


def test_health_and_room_list():
    path, _room = _seeded_db()
    server = sse_server.serve(path, poll_seconds=0, max_events=1)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        status, body = _get(base + "/health")
        assert status == 200 and json.loads(body) == {"ok": True}
        status, body = _get(base + "/rooms")
        rooms = json.loads(body)["rooms"]
        assert status == 200 and rooms[0]["room_id"] == "room_1" and rooms[0]["seq"] == 2
    finally:
        server.shutdown()


def test_unknown_room_is_404():
    path, _room = _seeded_db()
    server = sse_server.serve(path, poll_seconds=0, max_events=1)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        try:
            _get(base + "/rooms/nope/events")
        except urllib.error.HTTPError as err:
            assert err.code == 404
        else:
            raise AssertionError("unknown room must be 404")
    finally:
        server.shutdown()


def test_sse_streams_events_with_ids_and_filters_since():
    path, _room = _seeded_db()
    server = sse_server.serve(path, poll_seconds=0, max_events=1)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        status, body = _get(base + "/rooms/room_1/events?since=0")
        assert status == 200
        assert "retry: 2000" in body
        assert "id: 1" in body and "event: stream.started" in body
        assert "id: 2" not in body, "max_events must bound the stream"

        status, body = _get(base + "/rooms/room_1/events?since=1")
        assert "id: 2" in body and "event: viewer.joined" in body
        data_line = [line for line in body.splitlines() if line.startswith("data: ")][0]
        event = json.loads(data_line[len("data: "):])
        assert event["room_id"] == "room_1" and event["seq"] == 2
    finally:
        server.shutdown()


def test_two_server_instances_fan_out_the_same_events():
    # Fan-out is the file-backed event log: independent server instances each
    # poll the same DB, so this works across processes as well as threads.
    path, _room = _seeded_db()
    first = sse_server.serve(path, poll_seconds=0, max_events=2)
    second = sse_server.serve(path, poll_seconds=0, max_events=2)
    try:
        a = f"http://127.0.0.1:{first.server_address[1]}"
        b = f"http://127.0.0.1:{second.server_address[1]}"
        _, body_a = _get(a + "/rooms/room_1/events?since=0")
        _, body_b = _get(b + "/rooms/room_1/events?since=0")
        assert body_a == body_b
        assert "id: 1" in body_a and "id: 2" in body_a
    finally:
        first.shutdown()
        second.shutdown()


def test_auth_without_handlers_table_is_401_not_crash():
    # A fresh deployment DB has live tables but no tracking `handlers` table.
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    conn = sqlite3.connect(path)
    store.ensure_tables(conn)
    conn.close()
    server = sse_server.serve(path, poll_seconds=0, max_events=1)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        for url in (base + "/rooms", base + "/rooms/room_1/events"):
            try:
                _get(url)
            except urllib.error.HTTPError as err:
                assert err.code == 401, (url, err.code)
            else:
                raise AssertionError(f"expected a clean 401 for {url}")
    finally:
        server.shutdown()


def test_rooms_and_events_require_admin_key():
    path, _room = _seeded_db()
    server = sse_server.serve(path, poll_seconds=0, max_events=1)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        for url in (base + "/rooms", base + "/rooms/room_1/events"):
            for key in (None, "wrong-key"):
                try:
                    _get(url, key=key)
                except urllib.error.HTTPError as err:
                    assert err.code == 401, (url, key, err.code)
                else:
                    raise AssertionError(f"expected 401 for {url} key={key}")
        assert _get(base + "/health", key=None)[0] == 200
    finally:
        server.shutdown()


def test_bad_since_is_400():
    path, _room = _seeded_db()
    server = sse_server.serve(path, poll_seconds=0, max_events=1)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        for query in ("since=x", "since=-1"):
            try:
                _get(f"{base}/rooms/room_1/events?{query}")
            except urllib.error.HTTPError as err:
                assert err.code == 400, query
            else:
                raise AssertionError(f"expected 400 for {query}")
    finally:
        server.shutdown()


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
