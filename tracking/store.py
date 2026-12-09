"""Data layer for NFC delivery tracking.

Rules enforced here:
  * scan_events is append-only (insert only; no update/delete paths exist).
  * A scan is idempotent on (package_id, client_event_id), so an offline queue
    can be replayed safely after a boat comes back into signal.
  * Ordering is by device_time (captured at the tap), not server_time, because
    scans made at sea may sync hours later.
  * Late syncs are flagged, not rejected.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
DEFAULT_DB = Path(os.environ.get("TRACKING_DB", HERE / "tracking.db"))
SCHEMA = HERE / "schema.sql"

LATE_SYNC_SECONDS = int(os.environ.get("LATE_SYNC_SECONDS", "900"))  # 15 min

EVENT_TO_STATUS = {
    "PICKED_UP": "IN_TRANSIT",
    "AT_HUB": "AT_HUB",
    "LOADED": "LOADED",
    "DEPARTED": "IN_TRANSIT",
    "ARRIVED": "ARRIVED",
    "OUT_FOR_DELIVERY": "OUT_FOR_DELIVERY",
    "DELIVERED": "DELIVERED",
    "EXCEPTION": "EXCEPTION",
}

EVENT_LABEL = {
    "PICKED_UP": "Collected from sender",
    "AT_HUB": "At the hub",
    "LOADED": "Loaded for departure",
    "DEPARTED": "Departed",
    "ARRIVED": "Arrived",
    "OUT_FOR_DELIVERY": "Out for delivery",
    "DELIVERED": "Delivered",
    "EXCEPTION": "Problem reported",
}

VALID_EVENTS = set(EVENT_TO_STATUS)


# --------------------------------------------------------------------------- #
# Connection
# --------------------------------------------------------------------------- #

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path: Path | str = DEFAULT_DB) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA.read_text())
    # Additive migration: optional temperature at scan (cold-chain evidence).
    # Existing DBs gain the column on next init; old rows read NULL.
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(scan_events)")}
    if "temp_c" not in cols:
        conn.execute("ALTER TABLE scan_events ADD COLUMN temp_c REAL")


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:20]}"


# --------------------------------------------------------------------------- #
# Provisioning
# --------------------------------------------------------------------------- #

def create_handler(conn, name: str, role: str, api_key: str) -> str:
    hid = _id("hnd")
    conn.execute(
        "INSERT INTO handlers (id,name,role,api_key_hash,active,created_at) VALUES (?,?,?,?,1,?)",
        (hid, name, role, hash_key(api_key), now_iso()),
    )
    return hid


def create_location(conn, loc_id: str, name: str, atoll: str | None = None,
                    lat: float | None = None, lon: float | None = None,
                    kind: str = "island") -> str:
    conn.execute(
        "INSERT OR REPLACE INTO locations (id,name,atoll,lat,lon,kind) VALUES (?,?,?,?,?,?)",
        (loc_id.upper(), name, atoll, lat, lon, kind),
    )
    return loc_id.upper()


def create_order(conn, origin: str, destination: str, buyer_ref: str | None = None) -> str:
    oid = _id("ord")
    conn.execute(
        "INSERT INTO orders (id,buyer_ref,origin,destination,created_at) VALUES (?,?,?,?,?)",
        (oid, buyer_ref, origin.upper(), destination.upper(), now_iso()),
    )
    return oid


def create_package(conn, order_id: str, token: str, tag_uid: str | None = None,
                   label_code: str | None = None) -> str:
    pid = _id("pkg")
    conn.execute(
        "INSERT INTO packages (id,order_id,tag_uid,tracking_token,label_code,status,created_at)"
        " VALUES (?,?,?,?,?,'CREATED',?)",
        (pid, order_id, tag_uid, token, label_code, now_iso()),
    )
    return pid


# --------------------------------------------------------------------------- #
# Auth
# --------------------------------------------------------------------------- #

def authenticate(conn, api_key: str) -> sqlite3.Row | None:
    if not api_key:
        return None
    digest = hash_key(api_key)
    for row in conn.execute("SELECT * FROM handlers WHERE active=1"):
        if hmac.compare_digest(row["api_key_hash"], digest):
            return row
    return None


# --------------------------------------------------------------------------- #
# Scans
# --------------------------------------------------------------------------- #

def _parse_iso(s: str) -> datetime:
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)


def record_scan(conn, *, package_id: str, client_event_id: str, handler_id: str,
                event_type: str, device_time: str, location_id: str | None = None,
                lat: float | None = None, lon: float | None = None,
                note: str | None = None, temp_c: float | None = None) -> dict:
    """Insert one scan. Idempotent on (package_id, client_event_id)."""
    if event_type not in VALID_EVENTS:
        raise ValueError(f"invalid event_type: {event_type!r}")

    pkg = conn.execute("SELECT * FROM packages WHERE id=?", (package_id,)).fetchone()
    if pkg is None:
        raise ValueError(f"unknown package: {package_id}")

    server_time = now_iso()
    late = 0
    try:
        delta = (_parse_iso(server_time) - _parse_iso(device_time)).total_seconds()
        late = 1 if delta > LATE_SYNC_SECONDS else 0
    except Exception:
        late = 0

    eid = _id("evt")
    try:
        conn.execute(
            "INSERT INTO scan_events (id,package_id,client_event_id,handler_id,location_id,"
            "event_type,device_time,server_time,lat,lon,note,synced_late,temp_c)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (eid, package_id, client_event_id, handler_id, location_id,
             event_type, device_time, server_time, lat, lon, note, late, temp_c),
        )
    except sqlite3.IntegrityError:
        existing = conn.execute(
            "SELECT * FROM scan_events WHERE package_id=? AND client_event_id=?",
            (package_id, client_event_id),
        ).fetchone()
        return {"duplicate": True, "event": dict(existing) if existing else None}

    status = derive_status(conn, package_id)
    conn.execute("UPDATE packages SET status=? WHERE id=?", (status, package_id))

    conn.execute(
        "INSERT INTO webhook_outbox (id,package_id,event_type,payload,created_at)"
        " VALUES (?,?,?,?,?)",
        (_id("whk"), package_id, event_type,
         f'{{"package_id":"{package_id}","event":"{event_type}"}}', server_time),
    )

    return {
        "duplicate": False,
        "event": {
            "id": eid, "package_id": package_id, "event_type": event_type,
            "device_time": device_time, "server_time": server_time,
            "synced_late": bool(late), "location_id": location_id, "temp_c": temp_c,
        },
        "status": status,
    }


def record_batch(conn, handler_id: str, scans: list[dict]) -> dict:
    """Offline queue replay. Each item processed independently."""
    accepted, duplicates, errors = [], [], []
    for s in scans:
        try:
            r = record_scan(
                conn,
                package_id=s["package_id"],
                client_event_id=s.get("client_event_id") or str(uuid.uuid4()),
                handler_id=handler_id,
                event_type=s["event_type"],
                device_time=s.get("device_time") or now_iso(),
                location_id=s.get("location_id"),
                lat=s.get("lat"), lon=s.get("lon"), note=s.get("note"), temp_c=s.get("temp_c"),
            )
            (duplicates if r["duplicate"] else accepted).append(s.get("client_event_id"))
        except Exception as exc:  # noqa: BLE001
            errors.append({"client_event_id": s.get("client_event_id"), "error": str(exc)})
    return {"accepted": len(accepted), "duplicates": len(duplicates), "errors": errors}


def derive_status(conn, package_id: str) -> str:
    row = conn.execute(
        "SELECT event_type FROM scan_events WHERE package_id=?"
        " ORDER BY device_time DESC, server_time DESC LIMIT 1",
        (package_id,),
    ).fetchone()
    if row is None:
        return "CREATED"
    return EVENT_TO_STATUS.get(row["event_type"], "IN_TRANSIT")


# --------------------------------------------------------------------------- #
# Public timeline (no PII)
# --------------------------------------------------------------------------- #

def public_timeline(conn, token: str) -> dict | None:
    pkg = conn.execute("SELECT * FROM packages WHERE tracking_token=?", (token,)).fetchone()
    if pkg is None:
        return None
    order = conn.execute("SELECT * FROM orders WHERE id=?", (pkg["order_id"],)).fetchone()

    rows = conn.execute(
        "SELECT e.*, l.name AS loc_name, l.atoll AS loc_atoll, h.role AS h_role"
        " FROM scan_events e"
        " LEFT JOIN locations l ON l.id = e.location_id"
        " LEFT JOIN handlers  h ON h.id = e.handler_id"
        " WHERE e.package_id=?"
        " ORDER BY e.device_time ASC, e.server_time ASC",
        (pkg["id"],),
    ).fetchall()

    def loc_name(lid):
        if not lid:
            return None
        r = conn.execute("SELECT name FROM locations WHERE id=?", (lid,)).fetchone()
        return r["name"] if r else lid

    timeline = []
    for r in rows:
        timeline.append({
            "event": r["event_type"],
            "label": EVENT_LABEL.get(r["event_type"], r["event_type"]),
            "at": r["device_time"],
            "place": r["loc_name"] or loc_name(r["location_id"]),
            "atoll": r["loc_atoll"],
            "by_role": r["h_role"],
            "note": r["note"],
            "synced_late": bool(r["synced_late"]),
        })

    return {
        "package": pkg["label_code"] or pkg["id"],
        "status": pkg["status"],
        "origin": {"id": order["origin"], "name": loc_name(order["origin"])},
        "destination": {"id": order["destination"], "name": loc_name(order["destination"])},
        "created_at": pkg["created_at"],
        "last_update": timeline[-1]["at"] if timeline else None,
        "timeline": timeline,
    }
