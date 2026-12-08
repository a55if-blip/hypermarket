"""Tests for the deployable SSE entrypoint. Run: python3 test_server.py"""
import os
import sqlite3
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import server


def test_parse_args_defaults_and_env():
    args = server.parse_args([], env={})
    assert (args.host, args.port, args.db) == ("127.0.0.1", 8080, "live.db")
    env = {"HOST": "0.0.0.0", "PORT": "9099", "LIVE_DB": "/data/live.db"}
    args = server.parse_args([], env=env)
    assert (args.host, args.port, args.db) == ("0.0.0.0", 9099, "/data/live.db")
    args = server.parse_args(["--port", "1234", "--db", "x.db"], env=env)
    assert (args.port, args.db) == (1234, "x.db"), "flags beat the environment"


def test_build_server_creates_a_missing_db_directory():
    with tempfile.TemporaryDirectory() as tmp:
        db = os.path.join(tmp, "nested", "live.db")
        httpd = server.build_server(db, port=0, poll_seconds=0, max_events=1)
        httpd.server_close()
        assert os.path.exists(db)


def test_build_server_creates_schema_and_serves_health():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    httpd = server.build_server(path, port=0, poll_seconds=0, max_events=1)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        import threading
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        with urllib.request.urlopen(base + "/health", timeout=10) as response:
            assert response.status == 200
        # A fresh DB has no handlers table: a clean 401, not a crash.
        try:
            urllib.request.urlopen(base + "/rooms", timeout=10)
        except urllib.error.HTTPError as err:
            assert err.code == 401
        else:
            raise AssertionError("expected 401")
    finally:
        httpd.shutdown()
        httpd.server_close()
        conn = sqlite3.connect(path)
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}
        conn.close()
        assert {"live_rooms", "live_events"} <= tables, "schema created on boot"


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
