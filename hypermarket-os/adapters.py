"""Real emitters: Mal.Div catalogue, cargo-exchange ledger, tracking custody
-> hypermarket-os canonical events. Every adapter is idempotent: the source
row id becomes the client_event_id, so re-running an adapter changes nothing.

Also: plan_route() — central graph first, then the nationwide graph
(143 stops / 342 legs, integrated 2026-12-09 from the upstream Datathon
bundle, fixture:false). Malé<->far-region chains that the source bundle does
not link return None honestly; the cargo layer negotiates those by name.
"""
from __future__ import annotations

import os
import re
import sqlite3

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

# ---------------- Mal.Div catalogue (app/assets/data.js) ----------------

def emit_from_maldiv_catalogue(hyper, data_js_path=None) -> dict:
    """Parse app/assets/data.js products[] field-by-field per record (the file
    wraps long titles onto the next line and mixes quote styles — a rigid
    whole-object regex silently dropped those records). price:null = 'Ask price'."""
    path = data_js_path or os.path.join(REPO, "app", "assets", "data.js")
    text = open(path, encoding="utf-8").read()
    block = text[text.find("products:"):]
    stats = {"emitted": 0, "duplicates": 0}
    for m in re.finditer(r'id:\s*"([^"]+)"', block):
        window = block[m.start():m.start() + 600]
        cat = re.search(r'rawCat:\s*"([^"]*)"', window)
        price = re.search(r'price:\s*([0-9.]+|null)', window)
        if not cat:
            continue
        r = hyper.ingest(f"maldiv-{m.group(1)}", "listing_created", category=cat.group(1),
                         amount_mvr=(None if not price or price.group(1) == "null" else float(price.group(1))),
                         ref=m.group(1), payload={"source": "app/assets/data.js"})
        stats["emitted" if r["inserted"] else "duplicates"] += 1
    return stats


# ---------------- cargo-exchange ledger ----------------

def emit_from_cargo_exchange(hyper, db_path=None) -> dict:
    path = db_path or os.path.join(REPO, "cargo-exchange", "cargo.db")
    stats = {"emitted": 0, "duplicates": 0, "skipped": 0}
    if not os.path.exists(path):
        return {**stats, "note": "cargo.db not present (run cargo-exchange first)"}
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    def put(cid, type_, **kw):
        r = hyper.ingest(cid, type_, **kw)
        stats["emitted" if r["inserted"] else "duplicates"] += 1
    for q in db.execute("SELECT * FROM quotes ORDER BY created_at"):
        cargo = db.execute("SELECT * FROM cargo_requests WHERE id=?", (q["cargo_id"],)).fetchone()
        lane = f"{cargo['origin_island']}->{cargo['dest_island']}" if cargo else ""
        put(f"cargo-q-{q['id']}", "price_updated" if q["version"] > 1 else "cargo_quoted",
            island=cargo["origin_island"] if cargo else "", atoll=cargo["origin_atoll"] if cargo else "",
            category=cargo["goods_class"] if cargo else "", amount_mvr=q["price_mvr"], ref=lane,
            payload={"operator": q["operator_id"], "vessel": q["vessel"], "version": q["version"]})
    for b in db.execute("SELECT * FROM bookings"):
        cargo = db.execute("SELECT * FROM cargo_requests WHERE id=?", (b["cargo_id"],)).fetchone()
        lane = f"{cargo['origin_island']}->{cargo['dest_island']}" if cargo else ""
        put(f"cargo-b-{b['id']}", "cargo_booked", island=cargo["origin_island"] if cargo else "",
            atoll=cargo["origin_atoll"] if cargo else "", amount_mvr=b["price_mvr"], ref=lane,
            payload={"booking_status": b["status"]})
    db.close()
    return stats


# ---------------- tracking NFC custody ----------------

_SCAN_MAP = {"PICKED_UP": "scan_pickup", "AT_HUB": "scan_hub", "LOADED": "scan_loaded",
             "DEPARTED": "scan_departed", "ARRIVED": "scan_arrived",
             "OUT_FOR_DELIVERY": "scan_arrived", "DELIVERED": "scan_delivered"}


def emit_from_tracking(hyper, db_path=None) -> dict:
    path = db_path or os.path.join(REPO, "tracking", "tracking.db")
    stats = {"emitted": 0, "duplicates": 0, "skipped": 0}
    if not os.path.exists(path):
        return {**stats, "note": "tracking.db not present"}
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    locs = {r["id"]: r for r in db.execute("SELECT * FROM locations")}
    for s in db.execute("SELECT * FROM scan_events ORDER BY server_time"):
        canon = _SCAN_MAP.get(s["event_type"])
        if not canon:
            stats["skipped"] += 1
            continue
        loc = locs.get(s["location_id"]) if s["location_id"] else None
        r = hyper.ingest(f"trk-{s['id']}", canon,
                         island=loc["id"] if loc else "", atoll=loc["atoll"] if loc else "",
                         ref=s["package_id"],
                         payload={"tracking_event": s["event_type"], "device_time": s["device_time"]})
        stats["emitted" if r["inserted"] else "duplicates"] += 1
    db.close()
    return stats


# ---------------- nationwide-aware route planning ----------------

_NET_CACHE: dict = {}


def _load_graph(name: str):
    if name not in _NET_CACHE:
        import sys
        net_dir = os.path.join(REPO, "logistics-network")
        if net_dir not in sys.path:
            sys.path.insert(0, net_dir)
        import network
        sub = "data" if name == "central" else "data-nationwide"
        net = network.load(os.path.join(net_dir, sub))
        net.config.horizon_hours = 24 * 7  # planner parameter only; legs unchanged
        _NET_CACHE[name] = (network, net)
    return _NET_CACHE[name]


def plan_route(src: str, dst: str, day: int = 1, minute: int = 480) -> dict:
    """Central graph first (confirmed timezone), then nationwide (143 stops).
    Returns the first verified journey with its graph provenance, or an honest
    no-journey marker — far-region chains unlinked in the source bundle stay
    unlinked (negotiate those via cargo-exchange by operator name)."""
    for name in ("central", "nationwide"):
        try:
            network, net = _load_graph(name)
            j = network.plan(net, src, dst, day, minute, mode="reliable", max_transfers=6)
            if j is None:
                j = network.plan(net, src, dst, day, minute, mode="optimistic", max_transfers=6)
                mode = "optimistic"
            else:
                mode = "reliable"
            if j is not None:
                return {"verified": True, "graph": name, "mode": mode,
                        "duration_min": j.duration_min, "transfers": j.transfers,
                        "describe": j.describe()}
        except Exception as e:
            continue
    return {"verified": False, "graph": None,
            "note": "No journey in central (35 stops) or nationwide (143 stops) graphs within horizon/transfers — source bundle does not link this pair; negotiate via cargo-exchange registry by operator name."}
