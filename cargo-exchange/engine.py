"""Cargo-exchange engine — atoll-to-atoll cargo negotiation, booking approval and
broker warehouse->jetty handoff for Mal.Div.

Design rules (from the verified existing layers, do not regress them):
- logistics-network/ is the route graph (central region; inferred legs are
  'probably goes', never a guarantee). This engine *interfaces* it for leg
  candidates and never invents fares, schedules or live positions.
- tracking/ custody vocabulary is the way cargo moves: append-only scan events
  (PICKED_UP, AT_HUB, LOADED, DEPARTED, ARRIVED, DELIVERED). Broker tasks emit
  events in that vocabulary; a custody record you can edit is not evidence.
- Prices are operator-owned. A quote is versioned; approval pins a version.
  If the operator pushes a newer price, the booking flags REPRICE_REQUIRED
  instead of silently changing money. "Live price" means versioned updates
  with timestamps — never a fabricated real-time feed (no operator API exists
  until an operator onboards one; booking channel = public contact on file).

Stdlib only, sqlite store. Run tests: python3 test_cargo.py
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(HERE, "cargo.db")
OPERATORS_PATH = os.path.join(HERE, "data", "operators.json")

# --- 99-narration hooks: every state transition carries its guiding Name (L1 customer / L2 owner / L3 supplier)
NARRATION = {
    "cargo_created": ("Al-Haqq", "truth in what the cargo is: size, weight, nature, packaging, photo"),
    "quoted": ("Al-Adl", "a just, itemised price the shipper can contest"),
    "countered": ("Al-Mujib", "the other side answers; negotiation is a conversation, not a wall"),
    "price_updated": ("As-Shahid", "the witness: every price change is timestamped and kept"),
    "approved": ("Al-Wakil", "trusteeship: approval pins an exact price version"),
    "reprice_required": ("Al-Hasib", "the reckoner intervenes when money would silently change"),
    "broker_assigned": ("Al-Jami", "the gatherer: warehouse, jetty, vessel folded into one task"),
    "handed_to_vessel": ("Al-Hafiz", "preservation: custody passes intact, scanned at handover"),
    "delivered": ("Al-Muqit", "sustenance arrives: the loop closes at the receiving island"),
}

CUSTODY_EVENTS = {"PICKED_UP", "AT_HUB", "LOADED", "DEPARTED", "ARRIVED", "DELIVERED", "HELD", "EXception".upper()}
GOODS_CLASSES = {"general", "perishable", "fragile", "heavy-machinery", "vehicle", "boat-part", "hazardous", "liquid", "other"}
PACKAGING = {"crate", "pallet", "carton", "bag", "loose", "drum", "bundle", "wrapped"}


def chargeable_weight_kg(weight_kg: float, dims_cm, sea_density_kg_per_m3: float = 333.0) -> float:
    """Sea-freight volumetric rule: 1 cbm counts as `sea_density_kg_per_m3` kg
    (default 333 = 3 cbm/t, the common w/m convention). Charge the greater."""
    if dims_cm:
        vol_m3 = (dims_cm[0] / 100) * (dims_cm[1] / 100) * (dims_cm[2] / 100)
        volumetric = vol_m3 * sea_density_kg_per_m3
        return max(weight_kg, volumetric)
    return weight_kg


def photo_digest(refs) -> str:
    """A photo set is identified by the hash of its ordered refs (proof the
    approved cargo is the photographed cargo). Content itself lives with the
    shipper/operator; we store refs + digest, never blobs in the ledger."""
    return hashlib.sha256(json.dumps(list(refs), sort_keys=True).encode()).hexdigest()[:32]


class CargoError(ValueError):
    pass


class Exchange:
    def __init__(self, db_path: str = DB_PATH):
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self._schema()
        self._seed_operators()

    # ---------- schema / seed ----------
    def _schema(self):
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS operators(
              id TEXT PRIMARY KEY, name TEXT, type TEXT, base TEXT,
              contact_json TEXT, vessels_json TEXT, cargo_kinds_json TEXT, source TEXT);
            CREATE TABLE IF NOT EXISTS cargo_requests(
              id TEXT PRIMARY KEY, shipper_role TEXT, shipper_name TEXT,
              origin_island TEXT, origin_atoll TEXT, dest_island TEXT, dest_atoll TEXT,
              goods_class TEXT, nature TEXT, packaging TEXT,
              weight_kg REAL, dims_cm TEXT, chargeable_kg REAL,
              photo_refs_json TEXT, photo_digest TEXT, photo_content_hash TEXT,
              handling_json TEXT, ready_at TEXT, declared_value_mvr REAL,
              status TEXT, created_at REAL);
            CREATE TABLE IF NOT EXISTS quotes(
              id TEXT PRIMARY KEY, cargo_id TEXT, operator_id TEXT, vessel TEXT,
              version INTEGER, price_mvr REAL, currency TEXT DEFAULT 'MVR',
              valid_until REAL, conditions TEXT, status TEXT, created_at REAL,
              UNIQUE(cargo_id, operator_id, vessel, version));
            CREATE TABLE IF NOT EXISTS negotiation_events(
              id INTEGER PRIMARY KEY AUTOINCREMENT, cargo_id TEXT, quote_id TEXT,
              kind TEXT, actor TEXT, amount_mvr REAL, note TEXT, narration TEXT, at REAL);
            CREATE TABLE IF NOT EXISTS bookings(
              id TEXT PRIMARY KEY, cargo_id TEXT, quote_id TEXT, quote_version INTEGER,
              price_mvr REAL, photo_digest TEXT, status TEXT, created_at REAL);
            CREATE TABLE IF NOT EXISTS broker_tasks(
              id TEXT PRIMARY KEY, booking_id TEXT, cargo_id TEXT, broker TEXT,
              warehouse TEXT, jetty TEXT, vessel TEXT, port_customs TEXT,
              status TEXT, created_at REAL);
            CREATE TABLE IF NOT EXISTS custody_events(
              id INTEGER PRIMARY KEY AUTOINCREMENT, booking_id TEXT, cargo_id TEXT,
              event TEXT, place TEXT, actor TEXT, note TEXT, at REAL);
            """
        )
        self.db.commit()

    def _seed_operators(self):
        if not os.path.exists(OPERATORS_PATH):
            return
        data = json.load(open(OPERATORS_PATH, encoding="utf-8"))
        for op in data["operators"]:
            self.db.execute(
                "INSERT OR IGNORE INTO operators(id,name,type,base,contact_json,vessels_json,cargo_kinds_json,source) VALUES (?,?,?,?,?,?,?,?)",
                (op["id"], op["name"], op["type"], op["base"],
                 json.dumps(op.get("contact", {})), json.dumps(op.get("vessels", [])),
                 json.dumps(op.get("cargo_kinds", [])), op.get("source", "")),
            )
        self.db.commit()

    # ---------- route interface (existing layer, honest limits) ----------
    def route_candidates(self, origin: str, dest: str, day: str | None = None, time_hhmm: str | None = None):
        """Delegate to the verified logistics-network graph. Returns its plan
        verbatim-shaped dict, or an honest unverified marker outside coverage.
        Never fabricates legs."""
        try:
            import sys
            net_dir = os.path.join(os.path.dirname(HERE), "logistics-network")
            if net_dir not in sys.path:
                sys.path.insert(0, net_dir)
            import network
            if not hasattr(self, "_net"):
                self._net = network.load(os.path.join(net_dir, "data"))
            day_idx = (network.DAY_NAMES.index(day[:3].title()) if day and day[:3].title() in network.DAY_NAMES else 1)
            hh, mm = (time_hhmm.split(":") + ["0"])[:2] if time_hhmm else ("8", "0")
            journey = network.plan(self._net, origin, dest, int(day_idx), int(hh) * 60 + int(mm))
            if journey is None:
                return {"verified": False, "source": "logistics-network",
                        "note": "In coverage area but no journey in horizon for that day/time — negotiate with an operator by name."}
            return {"verified": True, "source": "logistics-network (MTCC official + inferred speedboat legs)",
                    "plan": {"duration_min": journey.duration_min, "transfers": journey.transfers,
                             "describe": journey.describe()}}
        except Exception as e:  # outside central coverage / unknown stop / module absent
            return {"verified": False, "source": "logistics-network", "error": type(e).__name__,
                    "detail": str(e)[:200],
                    "note": "No confirmed legs in the verified graph for this pair — negotiate with an operator by name; do not promise a sailing."}

    # ---------- cargo ----------
    def create_cargo(self, *, shipper_role, shipper_name, origin_island, dest_island,
                     goods_class="general", nature="", packaging="carton",
                     weight_kg=0.0, dims_cm=None, photo_refs=(), handling=None,
                     ready_at=None, declared_value_mvr=None, origin_atoll="", dest_atoll="") -> str:
        if shipper_role not in ("wholesaler", "retailer", "individual", "resort", "broker"):
            raise CargoError(f"shipper_role must be wholesaler/retailer/individual/resort/broker, got {shipper_role!r}")
        if goods_class not in GOODS_CLASSES:
            raise CargoError(f"goods_class must be one of {sorted(GOODS_CLASSES)}")
        if packaging not in PACKAGING:
            raise CargoError(f"packaging must be one of {sorted(PACKAGING)}")
        if weight_kg <= 0:
            raise CargoError("weight_kg must be > 0 — operators price by weight/volume")
        if dims_cm and (len(dims_cm) != 3 or any(float(x) <= 0 for x in dims_cm)):
            raise CargoError("dims_cm must be [L,W,H] in cm, all > 0")
        refs = list(photo_refs)
        cid = "cargo-" + uuid.uuid4().hex[:10]
        self.db.execute(
            "INSERT INTO cargo_requests(id,shipper_role,shipper_name,origin_island,origin_atoll,dest_island,dest_atoll,"
            "goods_class,nature,packaging,weight_kg,dims_cm,chargeable_kg,photo_refs_json,photo_digest,"
            "photo_content_hash,handling_json,ready_at,declared_value_mvr,status,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, shipper_role, shipper_name, origin_island, origin_atoll, dest_island, dest_atoll,
             goods_class, nature, packaging, float(weight_kg),
             json.dumps(dims_cm) if dims_cm else None,
             round(chargeable_weight_kg(float(weight_kg), dims_cm), 2),
             json.dumps(refs), photo_digest(refs) if refs else "", "",
             json.dumps(handling or {}), ready_at, declared_value_mvr, "DRAFT", time.time()),
        )
        self.db.commit()
        return cid

    def add_photo(self, cargo_id: str, photo_ref: str, content_hash: str = "") -> str:
        row = self._cargo(cargo_id)
        refs = json.loads(row["photo_refs_json"] or "[]") + [photo_ref]
        digest = photo_digest(refs)
        self.db.execute("UPDATE cargo_requests SET photo_refs_json=?, photo_digest=?, photo_content_hash=? WHERE id=?",
                        (json.dumps(refs), digest, content_hash, cargo_id))
        self.db.commit()
        return digest

    # ---------- quotes & negotiation ----------
    def submit_quote(self, cargo_id, operator_id, vessel, price_mvr, valid_seconds=86400, conditions="") -> str:
        """Operator-side price. Repeat submissions increment the version =
        the 'live price update'. Approval pins one version (see approve())."""
        self._cargo(cargo_id)
        if not self.db.execute("SELECT 1 FROM operators WHERE id=?", (operator_id,)).fetchone():
            raise CargoError(f"unknown operator_id {operator_id!r} (see operators registry)")
        if price_mvr <= 0:
            raise CargoError("price_mvr must be > 0")
        cur = self.db.execute("SELECT COALESCE(MAX(version),0) v FROM quotes WHERE cargo_id=? AND operator_id=? AND vessel=?",
                              (cargo_id, operator_id, vessel)).fetchone()
        version = int(cur["v"]) + 1
        qid = f"q-{uuid.uuid4().hex[:10]}"
        self.db.execute("INSERT INTO quotes(id,cargo_id,operator_id,vessel,version,price_mvr,currency,valid_until,conditions,status,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (qid, cargo_id, operator_id, vessel, version, float(price_mvr), "MVR",
                         time.time() + valid_seconds, conditions, "ACTIVE", time.time()))
        kind = "quoted" if version == 1 else "price_updated"
        self._event(cargo_id, qid, kind, operator_id, float(price_mvr), conditions)
        self._reprice_check(cargo_id)
        self.db.commit()
        return qid

    def counter(self, cargo_id, quote_id, actor, amount_mvr, note="") -> None:
        self._cargo(cargo_id)
        self._event(cargo_id, quote_id, "countered", actor, float(amount_mvr), note)
        self.db.commit()

    def approve(self, cargo_id, quote_id) -> str:
        """Shipper approves one exact quote version. Requires cargo photo(s):
        the approval-with-photo rule — nobody books space for cargo nobody has seen."""
        cargo = self._cargo(cargo_id)
        if not json.loads(cargo["photo_refs_json"] or "[]"):
            raise CargoError("approval requires at least one cargo photo (photo_ref) — add_photo() first")
        q = self.db.execute("SELECT * FROM quotes WHERE id=? AND cargo_id=?", (quote_id, cargo_id)).fetchone()
        if not q:
            raise CargoError("quote not found for cargo")
        if q["status"] != "ACTIVE" or q["valid_until"] < time.time():
            raise CargoError("quote expired or superseded — request a live price update")
        bid = "booking-" + uuid.uuid4().hex[:10]
        self.db.execute("INSERT INTO bookings(id,cargo_id,quote_id,quote_version,price_mvr,photo_digest,status,created_at) VALUES (?,?,?,?,?,?,?,?)",
                        (bid, cargo_id, quote_id, q["version"], q["price_mvr"], cargo["photo_digest"], "APPROVED", time.time()))
        self.db.execute("UPDATE quotes SET status='APPROVED' WHERE id=?", (quote_id,))
        self.db.execute("UPDATE cargo_requests SET status='APPROVED' WHERE id=?", (cargo_id,))
        self._event(cargo_id, quote_id, "approved", cargo["shipper_name"], q["price_mvr"], f"v{q['version']}")
        self.db.commit()
        return bid

    def _reprice_check(self, cargo_id):
        """If an operator updated price after approval, money must not drift silently."""
        for b in self.db.execute("SELECT * FROM bookings WHERE cargo_id=? AND status='APPROVED'", (cargo_id,)).fetchall():
            latest = self.db.execute(
                "SELECT MAX(version) v FROM quotes WHERE cargo_id=? AND operator_id=(SELECT operator_id FROM quotes WHERE id=?) AND vessel=(SELECT vessel FROM quotes WHERE id=?)",
                (cargo_id, b["quote_id"], b["quote_id"])).fetchone()
            if latest and int(latest["v"]) > int(b["quote_version"]):
                self.db.execute("UPDATE bookings SET status='REPRICE_REQUIRED' WHERE id=?", (b["id"],))
                self._event(cargo_id, b["quote_id"], "reprice_required", "system", None,
                            "operator price moved after approval; re-approve required")

    # ---------- broker warehouse -> jetty -> vessel ----------
    def assign_broker(self, booking_id, broker, warehouse, jetty, vessel, port_customs="") -> str:
        b = self.db.execute("SELECT * FROM bookings WHERE id=?", (booking_id,)).fetchone()
        if not b:
            raise CargoError("booking not found")
        if b["status"] not in ("APPROVED",):
            raise CargoError(f"booking must be APPROVED to assign a broker (now {b['status']})")
        tid = "task-" + uuid.uuid4().hex[:10]
        self.db.execute("INSERT INTO broker_tasks(id,booking_id,cargo_id,broker,warehouse,jetty,vessel,port_customs,status,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (tid, booking_id, b["cargo_id"], broker, warehouse, jetty, vessel, port_customs, "ASSIGNED", time.time()))
        self._custody(booking_id, b["cargo_id"], "AT_HUB", warehouse, broker, "cargo pointed out in warehouse")
        self._event(b["cargo_id"], b["quote_id"], "broker_assigned", broker, None, f"{warehouse} -> {jetty} -> {vessel}")
        self.db.commit()
        return tid

    def broker_event(self, task_id, event, place, actor, note="") -> None:
        if event not in CUSTODY_EVENTS:
            raise CargoError(f"event must be tracking vocabulary {sorted(CUSTODY_EVENTS)}")
        t = self.db.execute("SELECT * FROM broker_tasks WHERE id=?", (task_id,)).fetchone()
        if not t:
            raise CargoError("broker task not found")
        self._custody(t["booking_id"], t["cargo_id"], event, place, actor, note)
        if event == "LOADED":
            self.db.execute("UPDATE broker_tasks SET status='HANDED_TO_VESSEL' WHERE id=?", (task_id,))
            self._event(t["cargo_id"], None, "handed_to_vessel", actor, None, f"loaded on {t['vessel']} at {place}")
        if event == "DELIVERED":
            self.db.execute("UPDATE broker_tasks SET status='DELIVERED' WHERE id=?", (task_id,))
            self._event(t["cargo_id"], None, "delivered", actor, None, place)
        self.db.commit()

    # ---------- views ----------
    def cargo_view(self, cargo_id):
        cargo = dict(self._cargo(cargo_id))
        cargo["dims_cm"] = json.loads(cargo["dims_cm"]) if cargo["dims_cm"] else None
        cargo["photo_refs"] = json.loads(cargo["photo_refs_json"] or "[]")
        cargo["handling"] = json.loads(cargo["handling_json"] or "{}")
        cargo["quotes"] = [dict(r) for r in self.db.execute("SELECT * FROM quotes WHERE cargo_id=? ORDER BY created_at", (cargo_id,))]
        cargo["negotiation"] = [dict(r) for r in self.db.execute("SELECT * FROM negotiation_events WHERE cargo_id=? ORDER BY at", (cargo_id,))]
        cargo["bookings"] = [dict(r) for r in self.db.execute("SELECT * FROM bookings WHERE cargo_id=?", (cargo_id,))]
        cargo["custody"] = [dict(r) for r in self.db.execute("SELECT * FROM custody_events WHERE cargo_id=? ORDER BY at", (cargo_id,))]
        from compliance import required_permits  # late import: same package dir, stdlib-only module
        cargo["compliance"] = required_permits(cargo["goods_class"], cargo["handling"])
        return cargo

    def operators(self):
        rows = self.db.execute("SELECT * FROM operators").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["contact"] = json.loads(d.pop("contact_json"))
            d["vessels"] = json.loads(d.pop("vessels_json"))
            d["cargo_kinds"] = json.loads(d.pop("cargo_kinds_json"))
            out.append(d)
        return out

    # ---------- internals ----------
    def _cargo(self, cargo_id):
        row = self.db.execute("SELECT * FROM cargo_requests WHERE id=?", (cargo_id,)).fetchone()
        if not row:
            raise CargoError(f"cargo {cargo_id!r} not found")
        return row

    def _event(self, cargo_id, quote_id, kind, actor, amount, note):
        name, gloss = NARRATION.get(kind, ("Al-Hasib", "accounted"))
        self.db.execute("INSERT INTO negotiation_events(cargo_id,quote_id,kind,actor,amount_mvr,note,narration,at) VALUES (?,?,?,?,?,?,?,?)",
                        (cargo_id, quote_id, kind, actor, amount, note, f"{name} — {gloss}", time.time()))

    def _custody(self, booking_id, cargo_id, event, place, actor, note):
        self.db.execute("INSERT INTO custody_events(booking_id,cargo_id,event,place,actor,note,at) VALUES (?,?,?,?,?,?,?)",
                        (booking_id, cargo_id, event, place, actor, note, time.time()))
