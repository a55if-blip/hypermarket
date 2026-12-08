"""End-to-end tests for NFC delivery tracking.

Run: python3 test_tracking.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import nfc  # noqa: E402
import store  # noqa: E402

TMP = tempfile.mkdtemp()
DB = Path(TMP) / "test.db"


def fresh():
    conn = store.connect(DB)
    store.init_db(conn)
    return conn


def seed(conn):
    hid = store.create_handler(conn, "Aisha", "courier", "key-courier")
    aid = store.create_handler(conn, "Admin", "admin", "key-admin")
    store.create_location(conn, "MALE", "Malé", "MLE", 4.1755, 73.5093)
    store.create_location(conn, "MAAFUSHI", "Maafushi", "K", 3.9417, 73.4903)
    oid = store.create_order(conn, "MALE", "MAAFUSHI", buyer_ref="BUYER-1")
    tok = nfc.new_token()
    pid = store.create_package(conn, oid, tok, label_code=nfc.label_code(tok))
    return hid, aid, oid, pid, tok


# --------------------------------------------------------------------------- #
# Token / NFC
# --------------------------------------------------------------------------- #

def test_token_is_unguessable_and_well_formed():
    toks = {nfc.new_token() for _ in range(200)}
    assert len(toks) == 200, "token collision"
    for t in toks:
        assert len(t) == 32 and nfc.validate_token(t)


def test_ndef_fits_ntag213():
    payload = nfc.ndef_uri_payload(nfc.new_token())
    assert len(payload) <= 144, f"NDEF {len(payload)}B exceeds NTAG213 144B"
    assert payload[3] == 0x55, "record type must be 'U' (URI)"


# --------------------------------------------------------------------------- #
# Custody chain
# --------------------------------------------------------------------------- #

def test_scan_updates_status():
    conn = fresh(); hid, _, _, pid, _ = seed(conn)
    r = store.record_scan(conn, package_id=pid, client_event_id="c1",
                          handler_id=hid, event_type="PICKED_UP",
                          device_time=store.now_iso(), location_id="MALE")
    assert r["status"] == "IN_TRANSIT"
    r = store.record_scan(conn, package_id=pid, client_event_id="c2",
                          handler_id=hid, event_type="DELIVERED",
                          device_time=store.now_iso(), location_id="MAAFUSHI")
    assert r["status"] == "DELIVERED"


def test_idempotent_replay():
    conn = fresh(); hid, _, _, pid, _ = seed(conn)
    a = store.record_scan(conn, package_id=pid, client_event_id="same",
                          handler_id=hid, event_type="PICKED_UP",
                          device_time=store.now_iso(), location_id="MALE")
    b = store.record_scan(conn, package_id=pid, client_event_id="same",
                          handler_id=hid, event_type="PICKED_UP",
                          device_time=store.now_iso(), location_id="MALE")
    assert a["duplicate"] is False and b["duplicate"] is True
    n = conn.execute("SELECT COUNT(*) c FROM scan_events WHERE package_id=?", (pid,)).fetchone()["c"]
    assert n == 1, "replay created a duplicate custody record"


def test_offline_batch_replay():
    conn = fresh(); hid, _, _, pid, _ = seed(conn)
    scans = [
        {"package_id": pid, "client_event_id": "b1", "event_type": "PICKED_UP",
         "device_time": "2026-11-30T03:00:00+00:00", "location_id": "MALE"},
        {"package_id": pid, "client_event_id": "b2", "event_type": "LOADED",
         "device_time": "2026-11-30T04:00:00+00:00", "location_id": "MALE"},
        {"package_id": pid, "client_event_id": "b3", "event_type": "ARRIVED",
         "device_time": "2026-11-30T06:30:00+00:00", "location_id": "MAAFUSHI"},
    ]
    r1 = store.record_batch(conn, hid, scans)
    assert r1["accepted"] == 3 and not r1["errors"]
    r2 = store.record_batch(conn, hid, scans)  # replay after reconnect
    assert r2["duplicates"] == 3 and r2["accepted"] == 0


def test_late_sync_flagged():
    conn = fresh(); hid, _, _, pid, _ = seed(conn)
    old = "2026-11-01T03:00:00+00:00"  # hours ago -> late
    r = store.record_scan(conn, package_id=pid, client_event_id="late1",
                          handler_id=hid, event_type="DEPARTED",
                          device_time=old, location_id="MALE")
    assert r["event"]["synced_late"] is True


def test_ordering_by_device_time_not_arrival():
    conn = fresh(); hid, _, _, pid, _ = seed(conn)
    # Inserted out of order (as if synced in the wrong sequence).
    store.record_scan(conn, package_id=pid, client_event_id="o2",
                      handler_id=hid, event_type="ARRIVED",
                      device_time="2026-11-30T06:00:00+00:00", location_id="MAAFUSHI")
    store.record_scan(conn, package_id=pid, client_event_id="o1",
                      handler_id=hid, event_type="PICKED_UP",
                      device_time="2026-11-30T03:00:00+00:00", location_id="MALE")
    tl = store.public_timeline(conn, _token(conn, pid))
    assert [e["event"] for e in tl["timeline"]] == ["PICKED_UP", "ARRIVED"]


def _token(conn, pid):
    return conn.execute("SELECT tracking_token FROM packages WHERE id=?", (pid,)).fetchone()[0]


def test_unknown_package_rejected():
    conn = fresh(); hid, _, _, _, _ = seed(conn)
    try:
        store.record_scan(conn, package_id="pkg_nope", client_event_id="x",
                          handler_id=hid, event_type="PICKED_UP",
                          device_time=store.now_iso())
    except ValueError:
        return
    raise AssertionError("expected ValueError for unknown package")


def test_invalid_event_rejected():
    conn = fresh(); hid, _, _, pid, _ = seed(conn)
    try:
        store.record_scan(conn, package_id=pid, client_event_id="x",
                          handler_id=hid, event_type="TELEPORTED",
                          device_time=store.now_iso())
    except ValueError:
        return
    raise AssertionError("expected ValueError for invalid event")


# --------------------------------------------------------------------------- #
# Privacy
# --------------------------------------------------------------------------- #

def test_public_timeline_has_no_pii():
    conn = fresh(); hid, _, _, pid, tok = seed(conn)
    store.record_scan(conn, package_id=pid, client_event_id="p1", handler_id=hid,
                      event_type="PICKED_UP", device_time=store.now_iso(),
                      location_id="MALE")
    tl = store.public_timeline(conn, tok)
    blob = json.dumps(tl)
    assert "BUYER-1" not in blob, "buyer_ref leaked"
    assert "Aisha" not in blob, "courier name leaked"
    assert hid not in blob, "handler id leaked"
    assert tl["status"] == "IN_TRANSIT"


def test_unknown_token_returns_none():
    conn = fresh(); seed(conn)
    assert store.public_timeline(conn, nfc.new_token()) is None


# --------------------------------------------------------------------------- #
# HTTP integration
# --------------------------------------------------------------------------- #

def test_http_end_to_end():
    os.environ["TRACKING_DB"] = str(DB)
    import importlib
    import store as store_module
    # store.DEFAULT_DB was bound at import; rebind it from the env before api runs.
    importlib.reload(store_module)
    import api
    importlib.reload(api)
    api.PORT = 0
    api.ensure_seed()

    from http.server import ThreadingHTTPServer
    srv = ThreadingHTTPServer(("127.0.0.1", 0), api.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    def req(path, method="GET", body=None, key=None):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(base + path, data=data, method=method)
        if data:
            r.add_header("Content-Type", "application/json")
        if key:
            r.add_header("X-Api-Key", key)
        try:
            with urllib.request.urlopen(r, timeout=10) as resp:
                return resp.status, resp.read().decode()
        except urllib.error.HTTPError as exc:  # non-2xx: surface status, not raise
            return exc.code, exc.read().decode()

    try:
        s, _ = req("/health")
        assert s == 200

        s, raw = req("/api/orders", "POST",
                     {"origin": "MALE", "destination": "MAAFUSHI"}, key="dev-admin-key")
        assert s == 201, raw
        order = json.loads(raw)
        tok, pid = order["tracking_token"], order["package_id"]
        assert order["tracking_url"].endswith("/t/" + tok)

        s, raw = req("/api/scans", "POST",
                     {"package_id": pid, "event_type": "PICKED_UP",
                      "location_id": "MALE"}, key="dev-courier-key")
        assert s == 200, raw

        s, raw = req(f"/api/track/{tok}")
        tl = json.loads(raw)
        assert s == 200 and tl["timeline"][0]["event"] == "PICKED_UP"

        s, raw = req(f"/t/{tok}")
        assert s == 200 and "Track your parcel" in raw

        s, _ = req("/api/orders", "POST", {"origin": "MALE", "destination": "K"},
                   key="wrong-key")
        assert s == 401
    finally:
        srv.shutdown()


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except Exception as exc:  # noqa: BLE001
                fails += 1
                print(f"FAIL {name}: {exc}")
    print(f"\n{'(all passed)' if not fails else str(fails)+' FAILED'}")
    sys.exit(1 if fails else 0)
