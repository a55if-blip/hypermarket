"""Hypermarket OS — the umbrella over Mal.Div marketplace, cargo-exchange,
tracking custody and the logistics graph.

Chaos in, structure out:
  1. INGEST  — every facility emits canonical events (append-only, idempotent
     by client_event_id, exactly like tracking/'s offline scan rule). Duplicates
     and out-of-order chatter are absorbed, never double-counted.
  2. MEASURE — materialised counters (per-island demand/supply, category velocity,
     origin->dest cargo lanes) updated on ingest: speed without rescanning the ledger.
  3. STRUCTURING (self-building) — analyze() turns sustained signals into
     *proposals*: pickup points, micro-hubs, consolidation routes, replenishment.
     Proposals never execute themselves: PROPOSED -> APPROVED -> ACTIVE, with the
     approver recorded (Al-Wakil). The structure evolves from demand, audited by humans.
  4. HEALTH — reliability is a report, not a promise: dedupe hits, event ages,
     proposal backlog, counter freshness.

Stdlib only, sqlite. Tests: python3 test_hyper.py
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid

# Canonical event vocabulary — the umbrella speaks one language across facilities.
EVENT_TYPES = {
    "listing_created", "order_placed", "order_paid", "order_cancelled",
    "cargo_quoted", "cargo_approved", "cargo_booked",
    "scan_pickup", "scan_hub", "scan_loaded", "scan_departed", "scan_arrived", "scan_delivered",
    "price_updated", "stock_low", "proposal_approved", "proposal_activated",
    # e2e order pipeline (e2e_order.py emits these into the same ledger)
    "e2e_paid", "e2e_wholesaler_confirmed", "e2e_godown_packed",
    "e2e_clearance_cleared", "e2e_settled", "e2e_cancelled",
}

# 99-narration per facility (L1 customer / L2 owner / L3 supplier best-fit Name)
FACILITIES_99 = {
    "marketplace": ("Ar-Rahman", "Al-Malik", "Al-Muqsit"),
    "cargo_exchange": ("Al-Hafiz", "Al-Qayyum", "Ar-Razzaq"),
    "custody_tracking": ("Ash-Shahid", "Al-Muhsi", "Al-Khabir"),
    "route_graph": ("Al-Hadi", "Ar-Rashid", "Al-Jami"),
    "structure_engine": ("An-Nafi", "Al-Badi", "Al-Baith"),
    "compliance": ("As-Salam", "Al-Hasib", "Al-Mani"),
    "pricing": ("Al-Adl", "Al-Muqsit", "Al-Wajid"),
    "data_ledger": ("Al-Batin", "Al-Muhsi", "As-Sabur"),
}


class HyperError(ValueError):
    pass


class HyperOS:
    def __init__(self, db_path=":memory:"):
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self._schema()

    def _schema(self):
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS events(
              client_event_id TEXT PRIMARY KEY, type TEXT, island TEXT, atoll TEXT,
              category TEXT, amount_mvr REAL, ref TEXT, payload_json TEXT, ingested_at REAL);
            CREATE INDEX IF NOT EXISTS idx_events_island ON events(island);
            CREATE INDEX IF NOT EXISTS idx_events_type ON events(type);
            CREATE TABLE IF NOT EXISTS counters(
              kind TEXT, key TEXT, value INTEGER, updated_at REAL,
              PRIMARY KEY(kind, key));
            CREATE TABLE IF NOT EXISTS proposals(
              id TEXT PRIMARY KEY, kind TEXT, subject TEXT, rationale TEXT,
              evidence_json TEXT, status TEXT, approved_by TEXT, created_at REAL, decided_at REAL);
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
            """
        )
        self.db.commit()

    # ---------- ingest (chaos-tolerant, idempotent) ----------
    def ingest(self, client_event_id: str, type_: str, island="", atoll="", category="",
               amount_mvr=None, ref="", payload=None, at=None) -> dict:
        """`at` (epoch) may be supplied by adapters replaying history; defaults to now.
        Idempotency is by client_event_id regardless of timestamp."""
        ts = float(at) if at is not None else time.time()
        if type_ not in EVENT_TYPES:
            raise HyperError(f"unknown event type {type_!r}; canonical vocabulary: {sorted(EVENT_TYPES)}")
        if not client_event_id:
            raise HyperError("client_event_id required — idempotency is the reliability contract")
        cur = self.db.execute(
            "INSERT OR IGNORE INTO events VALUES (?,?,?,?,?,?,?,?,?)",
            (client_event_id, type_, island, atoll, category, amount_mvr, ref,
             json.dumps(payload or {}), ts))
        inserted = cur.rowcount == 1
        if inserted:
            self._bump("events_total", "all")
            if island:
                self._bump(f"{type_}_by_island", island)
            if island and type_ in ("order_placed", "order_paid"):
                self._bump("demand_by_island", island)
            if island and type_ == "listing_created":
                self._bump("supply_by_island", island)
            if category and type_ in ("order_placed", "stock_low"):
                self._bump("category_signal", category)
            # FEFO (cold-chain clock): perishable events expiring within 72h raise risk
            pl = payload or {}
            if pl.get("goods_class") == "perishable" and pl.get("expiry_at") and island:
                if float(pl["expiry_at"]) - ts <= 72 * 3600:
                    self._bump("fefo_risk", f"{island}:{category or 'perishable'}")
            # cargo lanes: ref carries 'ORIGIN->DEST' for cargo events
            if ref and "->" in ref and type_.startswith("cargo_"):
                self._bump("cargo_lane", ref)
        self.db.commit()
        return {"inserted": inserted, "duplicate": not inserted}

    def _bump(self, kind, key):
        self.db.execute(
            "INSERT INTO counters VALUES (?,?,1,?) ON CONFLICT(kind,key) DO UPDATE SET value=value+1, updated_at=excluded.updated_at",
            (kind, key, time.time()))

    # ---------- self-structuring analysis (deterministic, idempotent) ----------
    def analyze(self, *, pickup_threshold=20, hub_threshold=120, lane_threshold=8,
                category_threshold=15, fefo_threshold=5) -> list[dict]:
        """Turn sustained demand signals into structure proposals. Same ledger
        state -> same proposals; re-running creates no duplicates (open-proposal
        guard). Thresholds are parameters so pilots can tune them per cluster."""
        made = []
        counters = {(r["kind"], r["key"]): r["value"] for r in self.db.execute("SELECT * FROM counters")}
        open_subjects = {r["subject"] for r in self.db.execute(
            "SELECT subject FROM proposals WHERE status IN ('PROPOSED','APPROVED','ACTIVE')")}

        def propose(kind, subject, rationale, evidence):
            if subject in open_subjects:
                return
            pid = "prop-" + uuid.uuid4().hex[:10]
            self.db.execute("INSERT INTO proposals VALUES (?,?,?,?,?,?,NULL,?,NULL)",
                            (pid, kind, subject, rationale, json.dumps(evidence), "PROPOSED", time.time()))
            open_subjects.add(subject)
            made.append({"id": pid, "kind": kind, "subject": subject, "rationale": rationale})

        def island_value(island):
            r = self.db.execute("SELECT COALESCE(SUM(amount_mvr),0) s FROM events WHERE island=? AND type IN ('order_placed','order_paid')", (island,)).fetchone()
            return round(float(r["s"]), 2)

        for (kind, key), val in counters.items():
            if kind == "fefo_risk" and val >= fefo_threshold:
                isl, cat = key.split(":", 1)
                propose("FEFO_REVIEW", f"fefo:{key}",
                        f"{val} perishable events for '{cat}' on {isl} expire within 72h — propose FEFO review (sell-first/markdown/expedite before write-off).",
                        {"risk_events": val, "island": isl, "category": cat, "estimated_value_mvr": island_value(isl)})
            if kind == "demand_by_island" and val >= pickup_threshold:
                propose("PROMOTE_PICKUP_POINT", f"pickup:{key}",
                        f"{key} sustains {val} orders with no owned structure yet — propose a pickup/collection point.",
                        {"demand_events": val, "estimated_value_mvr": island_value(key), "cost_note": "observed ledger value; operator quote required before activation"})
            if kind == "demand_by_island" and val >= hub_threshold:
                propose("OPEN_MICRO_HUB", f"hub:{key}",
                        f"{key} demand {val} crosses hub threshold — propose a micro-hub (warehouse rack + broker desk).",
                        {"demand_events": val, "estimated_value_mvr": island_value(key), "cost_note": "observed ledger value; operator quote required before activation"})
            if kind == "cargo_lane" and val >= lane_threshold:
                propose("CONSOLIDATION_ROUTE", f"route:{key}",
                        f"Lane {key} carried {val} cargo events — propose a scheduled consolidation sailing/leg (operator by name from registry, never assumed).",
                        {"lane_events": val})
            if kind == "category_signal" and val >= category_threshold:
                propose("REPLENISH_CATEGORY", f"replenish:{key}",
                        f"Category '{key}' signal {val} (orders/stock-low) — propose wholesale replenishment review.",
                        {"signal_events": val})
        self.db.commit()
        return made

    def decide(self, proposal_id: str, approve: bool, actor: str) -> None:
        p = self.db.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
        if not p:
            raise HyperError("proposal not found")
        if p["status"] != "PROPOSED":
            raise HyperError(f"proposal is {p['status']}, cannot decide")
        self.db.execute("UPDATE proposals SET status=?, approved_by=?, decided_at=? WHERE id=?",
                        ("APPROVED" if approve else "REJECTED", actor, time.time(), proposal_id))
        if approve:
            self.ingest(f"sys-{proposal_id}-approved", "proposal_approved", ref=proposal_id, payload={"actor": actor})
        self.db.commit()

    def activate(self, proposal_id: str, actor: str) -> None:
        p = self.db.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
        if not p or p["status"] != "APPROVED":
            raise HyperError("only APPROVED proposals can activate (Al-Wakil: no silent self-execution)")
        self.db.execute("UPDATE proposals SET status='ACTIVE' WHERE id=?", (proposal_id,))
        self.ingest(f"sys-{proposal_id}-activated", "proposal_activated", ref=proposal_id, payload={"actor": actor})
        self.db.commit()

    # ---------- reliability / speed surface ----------
    def health(self) -> dict:
        total = self.db.execute("SELECT COUNT(*) c FROM events").fetchone()["c"]
        backlog = self.db.execute("SELECT COUNT(*) c FROM proposals WHERE status='PROPOSED'").fetchone()["c"]
        latest = self.db.execute("SELECT MAX(ingested_at) m FROM events").fetchone()["m"]
        top_demand = [dict(r) for r in self.db.execute(
            "SELECT key island, value demand FROM counters WHERE kind='demand_by_island' ORDER BY value DESC LIMIT 5")]
        return {"events": total, "open_proposals": backlog,
                "last_ingested_at": latest, "top_demand_islands": top_demand,
                "facilities_99": FACILITIES_99}

    def proposals(self, status=None):
        q = "SELECT * FROM proposals" + (f" WHERE status='{status}'" if status else "") + " ORDER BY created_at"
        return [dict(r) for r in self.db.execute(q)]
