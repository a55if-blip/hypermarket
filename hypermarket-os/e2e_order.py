"""End-to-end order pipeline: Buyer pays full → Wholesaler → Godown → Transporter
(clearance/customs officer) → Vessel/Vehicle, under the transporter's guidance.

The transporter is the expert node: he knows every goods class — delivery conditions,
packaging grades, what authority must be presented — and he *lists his prices* (price book).
His dashboard is dynamically built from a fields/arrays registry: pick fields, get a
dashboard spec (JSON) or a rendered HTML page. No fixed forms anywhere.

Money rule: the buyer pays the FULL end-to-end total up front (goods + transport estimate
from the transporter's listed price book + godown handling + platform fee). Underpayment is
rejected. On delivery the held total settles into named parts that sum exactly.
Every transition also lands in the hypermarket canonical ledger (if wired).
Stdlib only. Tests: python3 test_e2e.py
"""
from __future__ import annotations

import html
import json
import sqlite3
import time
import uuid

from compliance import required_permits  # same-dir module (copied parity with cargo-exchange)

GOODS_KNOWLEDGE = {
    "general": {"conditions": ["keep dry", "stack ≤ 2.5 m", "general cargo area"],
                "packaging_grades": {"A": "carton/pallet, strapped", "B": "carton, taped", "C": "bagged/bundled (robust goods only)"}},
    "perishable": {"conditions": ["2–8 °C cold chain", "FEFO sell-first", "no ambient staging >30 min"],
                   "packaging_grades": {"A": "insulated box + gel packs + temp logger", "B": "insulated box + gel packs", "C": "NOT ACCEPTABLE for perishable"},
                   "temp_range_c": [2, 8]},
    "fragile": {"conditions": ["shock-monitor label", "no-drop handling", "this-side-up"],
                "packaging_grades": {"A": "double-wall + foam + crumple fill", "B": "double-wall + bubble wrap", "C": "single-wall (small robust items only)"}},
    "heavy-machinery": {"conditions": ["lift plan agreed", "center-of-gravity marked", "lashing points clear"],
                        "packaging_grades": {"A": "steel cradle + lashing", "B": "timber skid + straps", "C": "on own tracks/wheels, chocked"}},
    "vehicle": {"conditions": ["fuel ≤ ¼ tank", "handbrake + gear neutral spec recorded", "keys with transporter"],
                "packaging_grades": {"A": "driven aboard, chocked + lashed", "B": "crane-lifted (open dock)", "C": "towed — only at destination island"}},
    "boat-part": {"conditions": ["salt-rinse before packing", "no standing water", "shaft/prop protected"],
                  "packaging_grades": {"A": "wrapped + cradle", "B": "wrapped + pallet", "C": "loose robust metal only"}},
    "hazardous": {"conditions": ["MUST clear MNDF/Defense permit before movement", "segregate from food", "labels intact"],
                  "packaging_grades": {"A": "UN-rated drum/crate, sealed", "B": "manufacturer sealed packaging", "C": "NOT ACCEPTABLE"}},
    "liquid": {"conditions": ["upright only", "≤ 80% fill drums", "drip tray on leg"],
               "packaging_grades": {"A": "sealed drum in crate", "B": "sealed drum, palletised", "C": "bottles in cartons with dividers"}},
    "other": {"conditions": ["officer assesses before acceptance"],
              "packaging_grades": {"A": "officer-specified", "B": "officer-specified", "C": "officer-specified"}},
}

# Dynamic dashboard registry: fields transporters can put on their own dashboard.
FIELD_REGISTRY = [
    {"key": "business_name", "label": "Business name", "section": "Identity", "type": "text"},
    {"key": "contact_phone", "label": "Phone", "section": "Identity", "type": "text"},
    {"key": "contact_email", "label": "Email", "section": "Identity", "type": "text"},
    {"key": "base_island", "label": "Base island", "section": "Identity", "type": "text"},
    {"key": "zones", "label": "Service zones (atolls)", "section": "Coverage", "type": "array"},
    {"key": "islands_served", "label": "Islands served", "section": "Coverage", "type": "array"},
    {"key": "goods_classes", "label": "Goods classes handled", "section": "Expertise", "type": "array"},
    {"key": "languages", "label": "Languages", "section": "Expertise", "type": "array"},
    {"key": "packaging_specialities", "label": "Packaging specialities", "section": "Expertise", "type": "array"},
    {"key": "vehicle_types", "label": "Vehicles / vessels guided", "section": "Expertise", "type": "array"},
    {"key": "clearance_fee_mvr", "label": "Clearance presentation fee (MVR)", "section": "Prices", "type": "number"},
    {"key": "price_book", "label": "Price book (per goods class)", "section": "Prices", "type": "price_book"},
    {"key": "mfda_presentable", "label": "Presents MFDA food-control docs", "section": "Clearance", "type": "bool"},
    {"key": "customs_presentable", "label": "Presents customs declarations", "section": "Clearance", "type": "bool"},
    {"key": "notes", "label": "Notes", "section": "About", "type": "text"},
]
FIELD_BY_KEY = {f["key"]: f for f in FIELD_REGISTRY}


class E2EError(ValueError):
    pass


def chargeable_kg(weight_kg, dims_cm=None, density=333.0):
    if dims_cm:
        vol = (dims_cm[0] / 100) * (dims_cm[1] / 100) * (dims_cm[2] / 100) * density
        return max(float(weight_kg), vol)
    return float(weight_kg)


class E2E:
    def __init__(self, db_path=":memory:", hyper=None, platform_fee_pct=3.0, godown_handling_mvr=1500):
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.hyper = hyper
        self.platform_fee_pct = platform_fee_pct
        self.godown_handling_mvr = godown_handling_mvr
        self._schema()

    def _schema(self):
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS transporters(
              id TEXT PRIMARY KEY, profile_json TEXT, price_book_json TEXT, created_at REAL);
            CREATE TABLE IF NOT EXISTS e2e_orders(
              id TEXT PRIMARY KEY, buyer_name TEXT, buyer_contact TEXT,
              dest_island TEXT, dest_atoll TEXT, items_json TEXT,
              goods_value_mvr REAL, transport_estimate_mvr REAL, handling_fee_mvr REAL,
              platform_fee_mvr REAL, total_mvr REAL, transporter_id TEXT,
              payment_json TEXT, wholesaler_json TEXT, godown_json TEXT,
              clearance_json TEXT, booking_json TEXT, settlement_json TEXT,
              status TEXT, created_at REAL, updated_at REAL);
            CREATE TABLE IF NOT EXISTS e2e_events(
              id INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT, kind TEXT, actor TEXT, note TEXT, at REAL);
            """)
        self.db.commit()

    # ---------- transporter profile + price book + dynamic dashboard ----------
    def create_transporter(self, profile: dict, price_book: list) -> str:
        unknown = set(profile) - set(FIELD_BY_KEY)
        if unknown:
            raise E2EError(f"unknown dashboard fields {sorted(unknown)}; registry: {sorted(FIELD_BY_KEY)}")
        for k, v in profile.items():
            t = FIELD_BY_KEY[k]["type"]
            if t == "array" and not isinstance(v, list):
                raise E2EError(f"field {k!r} is an array field — value must be a list")
            if t == "number" and not isinstance(v, (int, float)):
                raise E2EError(f"field {k!r} is numeric")
            if t == "bool" and not isinstance(v, bool):
                raise E2EError(f"field {k!r} is a bool field")
        if not isinstance(price_book, list) or not price_book:
            raise E2EError("price_book must be a non-empty array (the transporter lists his prices)")
        for row in price_book:
            gc = row.get("goods_class")
            if gc not in GOODS_KNOWLEDGE:
                raise E2EError(f"price_book goods_class {gc!r} not in knowledge base {sorted(GOODS_KNOWLEDGE)}")
            for f in ("per_kg_mvr", "per_cbm_mvr", "min_fee_mvr"):
                if not isinstance(row.get(f), (int, float)) or row[f] < 0:
                    raise E2EError(f"price_book[{gc}].{f} must be a number ≥ 0")
        tid = "tr-" + uuid.uuid4().hex[:10]
        self.db.execute("INSERT INTO transporters VALUES (?,?,?,?)",
                        (tid, json.dumps(profile), json.dumps(price_book), time.time()))
        self.db.commit()
        return tid

    def build_dashboard(self, transporter_id: str, fields=None) -> dict:
        row = self.db.execute("SELECT * FROM transporters WHERE id=?", (transporter_id,)).fetchone()
        if not row:
            raise E2EError("transporter not found")
        profile, book = json.loads(row["profile_json"]), json.loads(row["price_book_json"])
        wanted = fields or [f["key"] for f in FIELD_REGISTRY]
        bad = [f for f in wanted if f not in FIELD_BY_KEY]
        if bad:
            raise E2EError(f"unknown dashboard fields {bad}; available: {sorted(FIELD_BY_KEY)}")
        sections: dict[str, list] = {}
        for key in wanted:
            meta = FIELD_BY_KEY[key]
            value = book if key == "price_book" else profile.get(key)
            sections.setdefault(meta["section"], []).append(
                {"key": key, "label": meta["label"], "type": meta["type"], "value": value})
        return {"transporter_id": transporter_id,
                "title": f"{profile.get('business_name', transporter_id)} — transporter dashboard",
                "sections": [{"section": s, "fields": fs} for s, fs in sections.items()]}

    @staticmethod
    def render_dashboard_html(spec: dict) -> str:
        parts = [f"<!doctype html><title>{html.escape(spec['title'])}</title>",
                 f"<h1>{html.escape(spec['title'])}</h1>"]
        for sec in spec["sections"]:
            parts.append(f"<h2>{html.escape(sec['section'])}</h2><dl>")
            for f in sec["fields"]:
                v = f["value"]
                if f["type"] == "price_book" and isinstance(v, list):
                    rows = "".join(f"<tr><td>{html.escape(r['goods_class'])}</td><td>{r['per_kg_mvr']}</td>"
                                   f"<td>{r['per_cbm_mvr']}</td><td>{r['min_fee_mvr']}</td></tr>" for r in v)
                    parts.append(f"<dt>{html.escape(f['label'])}</dt><dd><table><tr><th>Goods</th><th>MVR/kg</th>"
                                 f"<th>MVR/cbm</th><th>Min fee</th></tr>{rows}</table></dd>")
                elif isinstance(v, list):
                    parts.append(f"<dt>{html.escape(f['label'])}</dt><dd>{html.escape(', '.join(map(str, v)))}</dd>")
                else:
                    parts.append(f"<dt>{html.escape(f['label'])}</dt><dd>{html.escape('' if v is None else str(v))}</dd>")
            parts.append("</dl>")
        return "\n".join(parts)

    def estimate_transport(self, transporter_id: str, items: list) -> float:
        row = self.db.execute("SELECT price_book_json FROM transporters WHERE id=?", (transporter_id,)).fetchone()
        if not row:
            raise E2EError("transporter not found (choose from listed price books to see the full price before paying)")
        book = {r["goods_class"]: r for r in json.loads(row[0])}
        total = 0.0
        for it in items:
            gc = it.get("goods_class", "general")
            if gc not in book:
                raise E2EError(f"transporter has no listed price for goods class {gc!r}")
            kg = chargeable_kg(it.get("weight_kg", 0), it.get("dims_cm"))  # per unit
            cbm = ((it["dims_cm"][0] / 100) * (it["dims_cm"][1] / 100) * (it["dims_cm"][2] / 100)) if it.get("dims_cm") else 0.0
            p = book[gc]
            qty = int(it.get("qty", 1))
            total += qty * max(p["min_fee_mvr"], kg * p["per_kg_mvr"], cbm * p["per_cbm_mvr"])
        return round(total, 2)

    # ---------- order pipeline ----------
    def create_order(self, buyer_name, buyer_contact, dest_island, items, transporter_id,
                     dest_atoll="") -> str:
        if not items:
            raise E2EError("order needs ≥1 item")
        goods = 0.0
        for it in items:
            if it.get("goods_class", "general") not in GOODS_KNOWLEDGE:
                raise E2EError(f"unknown goods_class {it.get('goods_class')!r}")
            if not isinstance(it.get("unit_price_mvr"), (int, float)) or it.get("qty", 1) < 1:
                raise E2EError("each item needs unit_price_mvr and qty ≥ 1")
            goods += float(it["unit_price_mvr"]) * int(it.get("qty", 1))
        transport = self.estimate_transport(transporter_id, items)
        platform = round(goods * self.platform_fee_pct / 100.0, 2)
        total = round(goods + transport + self.godown_handling_mvr + platform, 2)
        oid = "order-" + uuid.uuid4().hex[:10]
        self.db.execute(
            "INSERT INTO e2e_orders(id,buyer_name,buyer_contact,dest_island,dest_atoll,items_json,"
            "goods_value_mvr,transport_estimate_mvr,handling_fee_mvr,platform_fee_mvr,total_mvr,transporter_id,"
            "payment_json,wholesaler_json,godown_json,clearance_json,booking_json,settlement_json,status,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (oid, buyer_name, buyer_contact, dest_island, dest_atoll, json.dumps(items), goods, transport,
             self.godown_handling_mvr, platform, total, transporter_id, "{}", "{}", "{}", "{}", "{}", "{}", "CREATED", time.time(), time.time()))
        self._emit(oid, "order_placed", buyer_name, f"total MVR {total} (goods {goods} + transport {transport} + handling {self.godown_handling_mvr} + platform {platform})", dest_island, items[0].get("goods_class", "general"), total)
        self.db.commit()
        return oid

    def pay(self, order_id, amount_mvr, method="bml_transfer", reference="") -> None:
        o = self._order(order_id)
        self._need(o, "CREATED")
        if method not in ("bml_transfer", "card", "cod"):
            raise E2EError("method must be bml_transfer/card/cod")
        if method != "cod" and float(amount_mvr) < o["total_mvr"]:
            raise E2EError(f"buyer pays the FULL end-to-end total up front: {o['total_mvr']} MVR (tendered {amount_mvr})")
        status = "PAID" if method != "cod" else "CREATED"  # COD: cash settles on delivery; order cannot advance unpaid-prepaid
        if method == "cod":
            raise E2EError("COD orders cannot advance the pipeline before delivery payment — prepaid (bml_transfer/card) required for full E2E flow")
        self.db.execute("UPDATE e2e_orders SET status='PAID', payment_json=?, updated_at=? WHERE id=?",
                        (json.dumps({"amount_mvr": float(amount_mvr), "method": method, "reference": reference, "at": time.time()}), time.time(), order_id))
        self._emit(order_id, "e2e_paid", o["buyer_name"], f"{amount_mvr} MVR via {method}", o["dest_island"], None, float(amount_mvr))
        self.db.commit()

    def wholesaler_confirm(self, order_id, wholesaler_name, stock_ref="") -> None:
        o = self._order(order_id); self._need(o, "PAID")
        self._set(order_id, "WHOLESALER_CONFIRMED", wholesaler_json=json.dumps(
            {"wholesaler": wholesaler_name, "stock_ref": stock_ref, "at": time.time()}))
        self._emit(order_id, "e2e_wholesaler_confirmed", wholesaler_name, stock_ref, o["dest_island"], None, o["goods_value_mvr"])

    def godown_pack(self, order_id, warehouse, packaging_grade, photo_refs, packed_by) -> None:
        o = self._order(order_id); self._need(o, "WHOLESALER_CONFIRMED")
        items = json.loads(o["items_json"])
        for it in items:
            gc = it.get("goods_class", "general")
            grades = GOODS_KNOWLEDGE[gc]["packaging_grades"]
            if packaging_grade not in grades:
                raise E2EError(f"grade {packaging_grade!r} unknown for {gc}")
            if grades[packaging_grade].startswith("NOT ACCEPTABLE"):
                raise E2EError(f"grade {packaging_grade} is NOT ACCEPTABLE for {gc} — transporter knowledge base forbids it")
        if not photo_refs:
            raise E2EError("godown pack requires cargo photos (evidence before movement)")
        self._set(order_id, "GODOWN_PACKED", godown_json=json.dumps(
            {"warehouse": warehouse, "packaging_grade": packaging_grade, "photo_refs": list(photo_refs),
             "packed_by": packed_by, "at": time.time(),
             "conditions": [GOODS_KNOWLEDGE[it.get("goods_class", "general")]["conditions"] for it in items]}))
        self._emit(order_id, "e2e_godown_packed", packed_by, f"{warehouse} grade {packaging_grade}", o["dest_island"], None, None)

    def clearance(self, order_id, presented_authorities) -> dict:
        """Transporter-as-clearance-officer presents each required authority.
        Required set is derived per item via compliance.required_permits."""
        o = self._order(order_id); self._need(o, "GODOWN_PACKED")
        required = {}
        for it in json.loads(o["items_json"]):
            for r in required_permits(it.get("goods_class", "general"), it.get("handling") or {}):
                required[r["authority"]] = r
        missing = [a for a in required if a not in presented_authorities]
        if missing:
            raise E2EError(f"clearance incomplete — not presented: {missing}")
        rec = {"transporter_id": o["transporter_id"], "presented": list(presented_authorities),
               "required": list(required.values()), "at": time.time()}
        self._set(order_id, "CLEARANCE_CLEARED", clearance_json=json.dumps(rec))
        self._emit(order_id, "e2e_clearance_cleared", o["transporter_id"], f"presented {len(presented_authorities)} authorities", o["dest_island"], None, None)
        return rec

    def book_vessel(self, order_id, operator_id, vessel, price_mvr) -> None:
        o = self._order(order_id); self._need(o, "CLEARANCE_CLEARED")
        if float(price_mvr) > o["transport_estimate_mvr"]:
            raise E2EError(f"vessel price {price_mvr} exceeds the transporter's listed estimate {o['transport_estimate_mvr']} — reprice via cargo-exchange first, never silently")
        self._set(order_id, "VESSEL_BOOKED", booking_json=json.dumps(
            {"operator_id": operator_id, "vessel": vessel, "price_mvr": float(price_mvr), "at": time.time()}))
        items = json.loads(o["items_json"])
        self._emit(order_id, "cargo_booked", o["transporter_id"], f"{operator_id}/{vessel}", o["dest_island"], items[0].get("goods_class", "general"), float(price_mvr))

    def custody(self, order_id, event, actor, place="") -> None:
        o = self._order(order_id)
        flow = {"LOADED": ("VESSEL_BOOKED", "LOADED", "scan_loaded"), "DEPARTED": ("LOADED", "IN_TRANSIT", "scan_departed"),
                "DELIVERED": ("IN_TRANSIT", "DELIVERED", "scan_delivered")}
        if event not in flow:
            raise E2EError(f"custody event must be one of {sorted(flow)} here")
        need, nxt, canon = flow[event]
        self._need(o, need)
        self._set(order_id, nxt)
        self._emit(order_id, canon, actor, place, o["dest_island"], None, None)

    def settle(self, order_id) -> dict:
        o = self._order(order_id); self._need(o, "DELIVERED")
        booking = json.loads(o["booking_json"] or "{}")
        transporter_fee = float(booking.get("price_mvr", o["transport_estimate_mvr"]))
        settlement = {"wholesaler_mvr": o["goods_value_mvr"], "transporter_mvr": transporter_fee,
                      "godown_handling_mvr": o["handling_fee_mvr"], "platform_fee_mvr": o["platform_fee_mvr"],
                      "total_mvr": o["total_mvr"], "variance_mvr": round(o["transport_estimate_mvr"] - transporter_fee, 2)}
        # parts actually paid out + variance refunded to buyer == amount tendered
        assert round(settlement["wholesaler_mvr"] + settlement["transporter_mvr"] + settlement["godown_handling_mvr"] + settlement["platform_fee_mvr"] + settlement["variance_mvr"], 2) == round(o["total_mvr"], 2)
        self._set(order_id, "SETTLED", settlement_json=json.dumps(settlement))
        self._emit(order_id, "e2e_settled", "system", f"split of MVR {o['total_mvr']}", o["dest_island"], None, o["goods_value_mvr"])
        return settlement

    def cancel(self, order_id, actor, reason="") -> dict:
        o = self._order(order_id)
        if o["status"] in ("LOADED", "IN_TRANSIT", "DELIVERED", "SETTLED"):
            raise E2EError("cannot cancel after loading — exception queue handles it")
        refund = o["total_mvr"] if o["status"] != "CREATED" else 0.0
        self._set(order_id, "CANCELLED")
        self._emit(order_id, "e2e_cancelled", actor, reason, o["dest_island"], None, refund)
        return {"refund_due_mvr": refund}

    def list_orders(self, status=None, limit=50) -> list:
        q = "SELECT id,status,dest_island,total_mvr,transporter_id,updated_at FROM e2e_orders"
        params = []
        if status:
            q += " WHERE status=?"; params.append(status)
        q += " ORDER BY updated_at DESC LIMIT ?"; params.append(limit)
        return [dict(r) for r in self.db.execute(q, params)]

    def order_view(self, order_id) -> dict:
        o = dict(self._order(order_id))
        for k in ("items_json", "payment_json", "wholesaler_json", "godown_json", "clearance_json", "booking_json", "settlement_json"):
            o[k[:-5] if k.endswith("_json") else k] = json.loads(o.pop(k) or "{}")
        o["events"] = [dict(r) for r in self.db.execute("SELECT * FROM e2e_events WHERE order_id=? ORDER BY at", (order_id,))]
        o["goods_knowledge"] = {it.get("goods_class", "general"): GOODS_KNOWLEDGE[it.get("goods_class", "general")]
                               for it in o["items"]}
        return o

    # ---------- internals ----------
    def _order(self, oid):
        r = self.db.execute("SELECT * FROM e2e_orders WHERE id=?", (oid,)).fetchone()
        if not r:
            raise E2EError("order not found")
        return r

    def _need(self, row, status):
        if row["status"] != status:
            raise E2EError(f"order is {row['status']}, need {status}")

    def _set(self, oid, status, **cols):
        sets = ", ".join([f"{k}=?" for k in cols] + ["status=?", "updated_at=?"])
        self.db.execute(f"UPDATE e2e_orders SET {sets} WHERE id=?", (*cols.values(), status, time.time(), oid))
        self.db.commit()

    def _emit(self, oid, kind, actor, note, island, category, amount):
        self.db.execute("INSERT INTO e2e_events(order_id,kind,actor,note,at) VALUES (?,?,?,?,?)",
                        (oid, kind, actor, note, time.time()))
        self.db.commit()
        if self.hyper is not None:
            self.hyper.ingest(f"e2e-{oid}-{kind}", kind, island=island or "", category=category or "",
                              amount_mvr=amount, ref=oid, payload={"actor": actor, "note": note})
