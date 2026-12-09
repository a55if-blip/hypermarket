#!/usr/bin/env python3
"""Non-destructive Kafka Topic Allocator & Supply-Chain Correlator.

Audits and routes the connected containers/repositories into dedicated Kafka
topics without modifying or merging the original folders:
  - Internal market share: ibay-com-mv, maldives-data, sojern, sojern-enhanced
  - External market (kept isolated): atoll-desk, jev-maldives-intelligence
  - External APIs (explicitly marked not_connected): Search Trends, Marketing Cost, Customs HS Manifests
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from kernel import calculate_landed_quote, open_vqram_readonly

IBAY_ROOT = Path(__file__).resolve().parent.parent
SOJERN_COMBINED_ROOT = Path("/Users/asifm/sojern-combined")
KAFKA_BOOTSTRAP = os.environ.get("KAFKA_BOOTSTRAP", "localhost:9092")
DEFAULT_INGEST_URL = "http://127.0.0.1:8790/api/streams/ingest"

CONTAINER_TOPIC_REGISTRY: List[Dict[str, Any]] = [
    {
        "container": "ibay-com-mv/aggregator",
        "market_scope": "internal",
        "topic": "maldiv.products.offers",
        "status": "connected",
        "role": "Local products, sellers/suppliers, listed & not_listed offers",
    },
    {
        "container": "ibay-com-mv/maldives-online-businesses",
        "market_scope": "internal",
        "topic": "maldives.online_businesses.osm",
        "status": "connected",
        "role": "0-cost public OSM POIs for online-capable Maldives shops (ODbL), routed by osm_pass.py",
    },
    {
        "container": "ibay-com-mv/demand-planning + logistics-exceptions",
        "market_scope": "internal",
        "topic": "maldiv.demand.spikes",
        "status": "connected",
        "role": "ABC-XYZ margin classification, stockout & lead-time spike alerts",
    },
    {
        "container": "ibay-com-mv/tracking",
        "market_scope": "internal",
        "topic": "maldiv.custody.tracking",
        "status": "connected",
        "role": "NFC custody chain from entry hub to local island",
    },
    {
        "container": "ibay-com-mv/admin-backend",
        "market_scope": "internal",
        "topic": "maldiv.admin.audit",
        "status": "connected",
        "role": "Admin mutations: seller status, scan_events append, handler key rotation",
    },
    {
        "container": "ibay-com-mv/admin-backend",
        "market_scope": "internal",
        "topic": "maldiv.logistics.registry",
        "status": "connected",
        "role": "Godowns/warehouses and shipping lines registry",
    },
    {
        "container": "sojern-combined/maldives-data",
        "market_scope": "internal",
        "topic": "maldives.imports",
        "status": "connected",
        "role": "MMA Series 3457 import macro + customs duty/TP breakeven",
    },
    {
        "container": "sojern-combined/maldives-data",
        "market_scope": "internal",
        "topic": "maldives.arrivals",
        "status": "connected",
        "role": "MMA MOSAC 3.2 arrivals & Visitor Survey 2025 channel demand",
    },
    {
        "container": "sojern-combined/sojern",
        "market_scope": "internal",
        "topic": "sojern.provider.correlation",
        "status": "connected",
        "role": "ISLANDIUS provider intelligence & 50/99 correlation graph",
    },
    {
        "container": "sojern-combined/sojern-enhanced",
        "market_scope": "internal",
        "topic": "ui.replica.events",
        "status": "connected",
        "role": "React + Vite + TanStack internal analytics UI",
    },
    {
        "container": "sojern-combined/atoll-desk",
        "market_scope": "external_isolated",
        "topic": "atolldesk.external.ops",
        "status": "isolated",
        "role": "External B2B resort commercial ops (kept separate from internal market)",
    },
    {
        "container": "jev-maldives-intelligence",
        "market_scope": "external_isolated",
        "topic": "jev.guest.intelligence",
        "status": "isolated",
        "role": "External resort & guest intelligence plugin skills",
    },
    {
        "container": "customs-hs-manifests",
        "market_scope": "internal",
        "topic": "customs.hs.manifests",
        "status": "not_connected",
        "role": "Item-level Maldives Customs HS-code supplier-to-retailer manifest (requires export/API)",
    },
    {
        "container": "search-trends-api",
        "market_scope": "internal",
        "topic": "trends.search.signals",
        "status": "not_connected",
        "role": "Live search trend & consumer urge signals (requires Google Trends/Ads API key)",
    },
    {
        "container": "marketing-attribution-api",
        "market_scope": "internal",
        "topic": "marketing.attribution",
        "status": "not_connected",
        "role": "Campaign marketing cost & effort per SKU/blob (requires Ads API key)",
    },
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_macro_import_context(maldives_data_dir: Path) -> Dict[str, Any]:
    """Reads verified visitor survey and macro import/registry summaries if present."""
    ctx: Dict[str, Any] = {
        "imports_macro": {"source": "MMA_Series_3457", "year_2025_usd_bn": 3.62},
        "customs_hs_manifests": "not_connected",
        "search_trends_api": "not_connected",
        "marketing_cost_api": "not_connected",
    }
    survey_path = maldives_data_dir / "data" / "visitor_survey_2025.json"
    if survey_path.exists():
        with survey_path.open("r", encoding="utf-8") as f:
            survey = json.load(f)
        kf = survey.get("key_findings", {})
        ctx["demand_channels"] = list(kf.get("communication_channels_by_nationality", {}).keys())
    return ctx


def correlate_products_from_db(
    db_path: Path,
    maldives_data_dir: Path,
    duty_rate: float = 0.0,
    gst_rate: float = 0.08,
    ferry_freight_mvr: float = 0.0,
    limit: int = 25,
) -> List[Dict[str, Any]]:
    """Correlates local products/suppliers from aggregator.db with landed duty/GST math."""
    macro = load_macro_import_context(maldives_data_dir)
    conn: sqlite3.Connection = open_vqram_readonly(db_path)
    try:
        rows = conn.execute(
            """
            SELECT p.id AS product_id,
                   p.canonical_name,
                   p.brand,
                   COUNT(o.id) AS offer_count,
                   SUM(CASE WHEN o.price_status = 'listed' THEN 1 ELSE 0 END) AS listed_count,
                   MIN(CASE WHEN o.price_status = 'listed' THEN o.price_mvr END) AS min_price_mvr,
                   MAX(CASE WHEN o.price_status = 'listed' THEN o.price_mvr END) AS max_price_mvr,
                   GROUP_CONCAT(DISTINCT s.name) AS suppliers
            FROM products p
            LEFT JOIN offers o ON o.product_id = p.id
            LEFT JOIN sellers s ON s.id = o.seller_id
            GROUP BY p.id
            ORDER BY offer_count DESC, p.id ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    finally:
        conn.close()

    correlated: List[Dict[str, Any]] = []
    for r in rows:
        listed_count = int(r["listed_count"] or 0)
        min_p = r["min_price_mvr"]
        price_status = "listed" if (listed_count > 0 and min_p is not None) else "not_listed"
        landed = calculate_landed_quote(
            price_mvr=min_p,
            price_status=price_status,
            gst_rate=gst_rate,
            duty_rate=duty_rate,
            ferry_freight_mvr=ferry_freight_mvr,
        )
        supply_alert = (
            "unpriced_supply_gap"
            if price_status == "not_listed"
            else ("single_supplier_concentration" if int(r["offer_count"] or 0) <= 1 else "multi_supplier")
        )
        correlated.append(
            {
                "topic": "maldiv.products.offers",
                "product_id": r["product_id"],
                "product_name": r["canonical_name"],
                "brand": r["brand"],
                "suppliers": [s for s in (r["suppliers"] or "").split(",") if s],
                "offer_count": int(r["offer_count"] or 0),
                "listed_count": listed_count,
                "supply_signal": supply_alert,
                "entry_to_endpoint_quote": landed,
                "customs_hs_manifest": macro["customs_hs_manifests"],
                "search_trend_signal": macro["search_trends_api"],
                "marketing_cost_mvr": None,
                "observed_at": utc_now_iso(),
            }
        )
    return correlated


def correlate_tracking_and_audit(
    tracking_db_path: Path,
    limit: int = 25,
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Reads scan_events (maldiv.custody.tracking) and admin_audit (maldiv.admin.audit) read-only."""
    if not tracking_db_path.exists():
        return [], []
    conn = open_vqram_readonly(tracking_db_path)
    try:
        tables = {
            r["name"]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        scans: List[Dict[str, Any]] = []
        if "scan_events" in tables:
            for r in conn.execute(
                """
                SELECT id, package_id, client_event_id, handler_id, location_id,
                       event_type, device_time, server_time
                FROM scan_events
                ORDER BY server_time DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall():
                scans.append(
                    {
                        "topic": "maldiv.custody.tracking",
                        "scan_id": r["id"],
                        "package_id": r["package_id"],
                        "client_event_id": r["client_event_id"],
                        "handler_id": r["handler_id"],
                        "location_id": r["location_id"],
                        "event_type": r["event_type"],
                        "device_time": r["device_time"],
                        "server_time": r["server_time"],
                    }
                )

        audits: List[Dict[str, Any]] = []
        if "admin_audit" in tables:
            for r in conn.execute(
                """
                SELECT id, actor_id, action, target, outcome, created_at
                FROM admin_audit
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall():
                audits.append(
                    {
                        "topic": "maldiv.admin.audit",
                        "audit_id": r["id"],
                        "actor_id": r["actor_id"],
                        "action": r["action"],
                        "target": r["target"],
                        "outcome": r["outcome"],
                        "created_at": r["created_at"],
                    }
                )
        return scans, audits
    finally:
        conn.close()


def _load_module(name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(name, file_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {name} from {file_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def correlate_demand_spikes(
    product_records: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Applies demand-planning ABC classification and logistics-exceptions escalation rules."""
    classify_mod = _load_module("dp_classify", IBAY_ROOT / "demand-planning" / "classify.py")
    rules_mod = _load_module("le_rules", IBAY_ROOT / "logistics-exceptions" / "rules.py")

    margin_inputs: List[tuple[str, float]] = []
    for rec in product_records:
        quote = rec.get("entry_to_endpoint_quote", {})
        val = quote.get("landed_total_mvr")
        margin_inputs.append((str(rec["product_id"]), float(val) if val is not None else 0.0))

    abc_map = classify_mod.abc_class(margin_inputs)
    spikes: List[Dict[str, Any]] = []

    for rec in product_records:
        pid = str(rec["product_id"])
        abc = abc_map.get(pid, "C")
        is_a = abc == "A"
        signal = rec.get("supply_signal")

        severity: Optional[str] = None
        exception_type: Optional[str] = None
        if signal == "single_supplier_concentration" and is_a:
            severity = rules_mod.trigger_stockout_risk(5, is_a_item=True)
            exception_type = "STOCKOUT_RISK"
        elif signal == "unpriced_supply_gap":
            severity = "S2"
            exception_type = "VENDOR_LATE"

        if severity is not None and exception_type is not None:
            sla = rules_mod.SEVERITY_SLA[severity]
            level = rules_mod.raise_level(severity, is_a)
            spikes.append(
                {
                    "topic": "maldiv.demand.spikes",
                    "product_id": pid,
                    "product_name": rec.get("product_name"),
                    "abc_class": abc,
                    "supply_signal": signal,
                    "exception_type": exception_type,
                    "severity": severity,
                    "escalation_level": level,
                    "ack_hours": sla["ack_hours"],
                    "resolve_hours": sla["resolve_hours"],
                    "suppliers": rec.get("suppliers", []),
                    "observed_at": utc_now_iso(),
                }
            )
    return spikes


def emit_jsonl(out_dir: Path, topic: str, records: List[Dict[str, Any]]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{topic.replace('.', '_')}.jsonl"
    with path.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


def forward_demand_signal(
    signal_dict: Dict[str, Any],
    target_url: Optional[str] = None,
    token: Optional[str] = None,
    timeout: float = 10.0,
) -> Dict[str, Any]:
    """Post a handyman.demand.signals envelope to a streams ingest endpoint.

    Uses stdlib urllib only (no external HTTP client). Defaults to the local
    Zero Wazan Vessel Layer ``POST /api/streams/ingest``; can target the live
    Handyman platform
    (https://35.198.217.70.sslip.io/api/streams/ingest) with an
    ``x-stream-token`` header when the edge broker is not the sink.
    """
    url = target_url or DEFAULT_INGEST_URL
    envelope = {
        "topic": "handyman.demand.signals",
        "event_id": signal_dict.get("event_id") or _signal_event_id(signal_dict),
        "payload": signal_dict,
        "observed_at": utc_now_iso(),
    }
    body = json.dumps(envelope, ensure_ascii=False).encode("utf-8")
    req = Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/json; charset=utf-8")
    if token:
        req.add_header("x-stream-token", token)
    try:
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            status = resp.status
    except HTTPError as exc:
        raw = exc.read() or b""
        status = exc.code
        return {"accepted": False, "status": status, "body": raw.decode("utf-8", "replace")}
    except URLError as exc:
        return {"accepted": False, "error": str(exc)}
    try:
        decoded = json.loads(raw.decode("utf-8")) if raw else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        decoded = {"raw": raw.decode("utf-8", "replace")}
    return {"accepted": 200 <= status < 300, "status": status, "body": decoded}


def _signal_event_id(signal_dict: Dict[str, Any]) -> str:
    """Derive a stable event_id from a demand signal when none is supplied."""
    key = json.dumps(signal_dict, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return "handyman.demand.signals:" + hashlib.sha256(key).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Phase 1 — Unified Buyer-Seller Hub: buyer-intent capture + matching
# ---------------------------------------------------------------------------
BUYER_INTENT_KINDS = {"good", "service", "bundle"}


# In-repo mirror of the Handyman service taxonomy (16 scopes). Consumed only;
# the Handyman platform at 35.198.217.70.sslip.io is the source of truth and is
# never written to from here. Keywords let us match a free-text buyer query to
# a service scope without network calls in Phase 1.
SERVICE_TAXONOMY: Dict[str, Dict[str, Any]] = {
    "AC & HVAC": {
        "keywords": ["ac", "aircon", "air conditioner", "split ac", "hvac", "cooling", "refrigeration"],
        "typical_rate_mvr": 300,
    },
    "Plumbing": {
        "keywords": ["plumb", "leak", "pipe", "tap", "toilet", "water tank", "drain", "sewage"],
        "typical_rate_mvr": 250,
    },
    "Electrical": {
        "keywords": ["electr", "wiring", "socket", "switch", "light", "fan", "circuit", "generator"],
        "typical_rate_mvr": 250,
    },
    "Carpentry": {
        "keywords": ["carpent", "wood", "furniture", "cabinet", "door", "window", "shelf"],
        "typical_rate_mvr": 200,
    },
    "Painting": {
        "keywords": ["paint", "painting", "repaint", "wall", "ceiling"],
        "typical_rate_mvr": 200,
    },
    "Cleaning": {
        "keywords": ["clean", "cleaning", "deep clean", "housekeeping", "wash"],
        "typical_rate_mvr": 150,
    },
    "Pest Control": {
        "keywords": ["pest", "rat", "cockroach", "termite", "mosquito", "spray"],
        "typical_rate_mvr": 200,
    },
    "Appliance Repair": {
        "keywords": ["fridge", "refrigerator", "washing machine", "microwave", "oven", "appliance"],
        "typical_rate_mvr": 250,
    },
    "Mobile Phone Repair": {
        "keywords": ["phone", "mobile", "screen", "battery", "charging port", "samsung", "iphone"],
        "typical_rate_mvr": 150,
    },
    "Computer / IT": {
        "keywords": ["laptop", "computer", "pc", "printer", "router", "wifi", "software", "virus"],
        "typical_rate_mvr": 300,
    },
    "Automotive": {
        "keywords": ["car", "van", "pickup", "tyre", "tire", "battery", "oil change", "mechanic"],
        "typical_rate_mvr": 300,
    },
    "Boat / Marine": {
        "keywords": ["boat", "dhoni", "yacht", "outboard", "engine", "marine", "fiberglass"],
        "typical_rate_mvr": 400,
    },
    "Construction": {
        "keywords": ["build", "construction", "concrete", "block", "cement", "roof", "house"],
        "typical_rate_mvr": 350,
    },
    "Landscaping": {
        "keywords": ["garden", "landscap", "plant", "tree", "grass", "lawn"],
        "typical_rate_mvr": 200,
    },
    "Event Services": {
        "keywords": ["event", "cater", "decor", "tent", "stage", "sound", "party"],
        "typical_rate_mvr": 400,
    },
    "Beauty & Wellness": {
        "keywords": ["salon", "beauty", "hair", "spa", "massage", "wellness"],
        "typical_rate_mvr": 150,
    },
}


def _load_aggregator_modules() -> tuple[Any, Any] | tuple[None, None]:
    """Lazily load aggregator/store.py and aggregator/normalize.py (sibling modules).

    Returns (store, normalize) or (None, None) if unavailable, so the router
    never hard-fails when the aggregator DB is absent.
    """
    try:
        store_path = IBAY_ROOT / "aggregator" / "store.py"
        norm_path = IBAY_ROOT / "aggregator" / "normalize.py"
        mods: list[Any] = []
        for path in (store_path, norm_path):
            name = f"agg_{path.stem}"
            spec = importlib.util.spec_from_file_location(name, path)
            if spec is None or spec.loader is None:
                return None, None
            mod = importlib.util.module_from_spec(spec)
            sys.modules[name] = mod
            spec.loader.exec_module(mod)
            mods.append(mod)
        return mods[0], mods[1]
    except Exception:  # noqa: BLE001
        return None, None


def _buyer_intent_envelope(intent_dict: Dict[str, Any]) -> Dict[str, Any]:
    """Build a validated buyer-intent envelope for the Zero-Cost broker."""
    intent_kind = str(intent_dict.get("intent_kind", "")).strip().lower()
    if intent_kind not in BUYER_INTENT_KINDS:
        raise ValueError(f"intent_kind must be one of {sorted(BUYER_INTENT_KINDS)}")

    contact = intent_dict.get("contact") or {}
    contact_type = str(contact.get("type", "")).strip().lower()
    contact_value = str(contact.get("value", "")).strip()
    if contact_type not in {"mobile", "email"} or not contact_value:
        raise ValueError("contact must include type (mobile|email) and a non-empty value")

    query = str(intent_dict.get("query", "")).strip()
    if not query:
        raise ValueError("query is required")

    budget_mvr = intent_dict.get("budget_mvr")
    if budget_mvr is not None:
        try:
            budget_mvr = float(budget_mvr)
        except (TypeError, ValueError):
            budget_mvr = None

    envelope = {
        "topic": "handyman.demand.signals",
        "event_id": intent_dict.get("event_id") or _signal_event_id(intent_dict),
        "payload": {
            "intent_kind": intent_kind,
            "categories": [_intent_category(intent_kind, query)],
            "contact": {"type": contact_type, "value": contact_value},
            "island": str(intent_dict.get("island", "")).strip() or None,
            "atoll": str(intent_dict.get("atoll", "")).strip() or None,
            "budget_mvr": budget_mvr,
            "query": query,
        },
        "observed_at": utc_now_iso(),
    }
    return envelope


def _intent_category(intent_kind: str, query: str) -> str:
    """Derive a category/scope label for SSE filtering."""
    if intent_kind == "service":
        q = query.lower()
        for scope, meta in SERVICE_TAXONOMY.items():
            if any(k in q for k in meta["keywords"]):
                return scope
        return "service"
    if intent_kind == "good":
        return "goods"
    return "bundle"


def match_goods_intent(
    query: str,
    island: Optional[str] = None,
    budget_mvr: Optional[float] = None,
    limit: int = 10,
    db_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Goods Matcher: match a buyer query to aggregator inventory via product signature.

    Returns price range (min–max MVR), seller count, and per-seller offer list.
    Never invents a price; unpriced offers are reported as "not_listed".
    """
    store, _nz = _load_aggregator_modules()
    if store is None:
        return {"matched": False, "reason": "aggregator store unavailable", "offers": [], "price_range": None}

    conn = store.connect(Path(db_path) if db_path else store.DEFAULT_DB)
    try:
        brand, sig = store.nz.signature(query)
        rows = store.offers_for_product(conn, sig)
        offers = []
        priced = []
        for r in rows:
            if island and r["island"] and r["island"] != island:
                continue
            price = r["price_mvr"] if r["price_status"] == "listed" else None
            if price is not None:
                if budget_mvr is not None and price > budget_mvr:
                    continue
                priced.append(price)
            offers.append({
                "seller": r["seller_name"],
                "seller_status": r["seller_status"],
                "island": r["island"],
                "price_mvr": price,
                "price_status": r["price_status"],
                "condition": r["condition"],
                "url": r["url"],
                "title": r["title_raw"],
            })
        offers.sort(key=lambda o: (o["price_mvr"] is None, o["price_mvr"] or 0))
        price_range = None
        if priced:
            price_range = {"min_mvr": min(priced), "max_mvr": max(priced), "spread_mvr": round(max(priced) - min(priced), 2)}
        return {
            "matched": len(offers) > 0,
            "intent_kind": "good",
            "query": query,
            "signature": sig,
            "brand": brand,
            "seller_count": len(offers),
            "price_range": price_range,
            "offers": offers[:limit],
            "island": island,
            "budget_mvr": budget_mvr,
        }
    finally:
        conn.close()


def match_service_intent(
    query: str,
    island: Optional[str] = None,
    budget_mvr: Optional[float] = None,
    limit: int = 10,
) -> Dict[str, Any]:
    """Service Matcher: match a buyer query to a Handyman service scope.

    Consumes the in-repo service taxonomy mirroring Handyman's 16 scopes.
    Returns matched scope(s) with typical MVR rates; the Handyman platform
    (35.198.217.70.sslip.io) is the source of truth for live provider quotes.
    """
    q = query.lower()
    matched_scopes = []
    for scope, meta in SERVICE_TAXONOMY.items():
        if any(k in q for k in meta["keywords"]):
            rate = meta["typical_rate_mvr"]
            affordable = True if budget_mvr is None else rate <= budget_mvr
            matched_scopes.append({
                "scope": scope,
                "typical_rate_mvr": rate,
                "affordable": affordable,
                "keywords": meta["keywords"],
            })

    # Filter by island is noted but provider-level island data lives on the
    # Handyman platform; here we record the buyer's island for the lead.
    return {
        "matched": len(matched_scopes) > 0,
        "intent_kind": "service",
        "query": query,
        "scopes": matched_scopes[:limit],
        "island": island,
        "budget_mvr": budget_mvr,
        "note": "Live provider quotes streamed from Handyman GET /api/leads/stream",
    }


def match_bundle_intent(
    query: str,
    island: Optional[str] = None,
    budget_mvr: Optional[float] = None,
    limit: int = 10,
    db_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Bundle Mode: run Goods Matcher + Service Matcher together.

    Lets a customer buy an appliance/part from a Maldivian seller and book a
    technician to install or repair it in the same flow.
    """
    goods = match_goods_intent(query, island=island, budget_mvr=budget_mvr, limit=limit, db_path=db_path)
    service = match_service_intent(query, island=island, budget_mvr=budget_mvr, limit=limit)
    return {
        "matched": goods["matched"] or service["matched"],
        "intent_kind": "bundle",
        "query": query,
        "island": island,
        "budget_mvr": budget_mvr,
        "goods": goods,
        "services": service,
    }


def capture_buyer_intent(
    intent_dict: Dict[str, Any],
    target_url: Optional[str] = None,
    token: Optional[str] = None,
) -> Dict[str, Any]:
    """Capture a buyer intent and route it through the Zero-Cost broker.

    1. Validates the buyer-intent envelope (intent_kind, contact, query).
    2. Posts the envelope via forward_demand_signal to the local broker
       (POST /api/streams/ingest) or the Handyman platform when target_url is set.
    3. Runs the Goods / Service / Bundle matchers locally and returns the
       matched result so the buyer sees sellers/providers immediately.

    This is the single entry point: one buyer request, one envelope, routed to
    both goods and services. Returns {"accepted": bool, "match": {...}}.
    """
    try:
        envelope = _buyer_intent_envelope(intent_dict)
    except ValueError as exc:
        return {"accepted": False, "error": str(exc)}

    # Forward the demand signal into the broker (local or Handyman platform).
    forward = forward_demand_signal(
        {
            "event_id": envelope["event_id"],
            "intent_kind": envelope["payload"]["intent_kind"],
            "query": envelope["payload"]["query"],
            "island": envelope["payload"]["island"],
            "atoll": envelope["payload"]["atoll"],
            "budget_mvr": envelope["payload"]["budget_mvr"],
            "contact": envelope["payload"]["contact"],
        },
        target_url=target_url,
        token=token,
    )

    # Run the local matchers so the buyer gets an immediate match view.
    intent_kind = envelope["payload"]["intent_kind"]
    query = envelope["payload"]["query"]
    island = envelope["payload"]["island"]
    budget_mvr = envelope["payload"]["budget_mvr"]

    if intent_kind == "good":
        match = match_goods_intent(query, island=island, budget_mvr=budget_mvr)
    elif intent_kind == "service":
        match = match_service_intent(query, island=island, budget_mvr=budget_mvr)
    else:  # bundle
        match = match_bundle_intent(query, island=island, budget_mvr=budget_mvr)

    match["event_id"] = envelope["event_id"]
    match["forwarded"] = forward.get("accepted", False)
    match["forward_status"] = forward.get("status")
    return {"accepted": True, "forwarded": match["forwarded"], "match": match, "envelope": envelope}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sink", choices=["file", "stdout", "auto"], default="auto")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--duty-rate", type=float, default=0.0)
    ap.add_argument("--db", default=os.environ.get(
        "AGGREGATOR_DB", str(IBAY_ROOT / "aggregator" / "aggregator.db")),
        help="aggregator DB path (env AGGREGATOR_DB)")
    ap.add_argument("--tracking-db", default=os.environ.get(
        "TRACKING_DB", str(IBAY_ROOT / "tracking" / "tracking.db")),
        help="tracking DB path (env TRACKING_DB)")
    args = ap.parse_args()

    db_path = Path(args.db)
    tracking_db_path = Path(args.tracking_db)
    out_dir = IBAY_ROOT / "zero-wazan-kernel" / "out" / "kafka_topics"

    if not db_path.exists():
        print(f"aggregator.db not found at {db_path}", file=sys.stderr)
        return 2

    product_records = correlate_products_from_db(
        db_path=db_path,
        maldives_data_dir=SOJERN_COMBINED_ROOT / "maldives-data",
        duty_rate=args.duty_rate,
        limit=args.limit,
    )
    spike_records = correlate_demand_spikes(product_records)
    scan_records, audit_records = correlate_tracking_and_audit(
        tracking_db_path=tracking_db_path,
        limit=args.limit,
    )

    if args.sink == "stdout":
        print(
            json.dumps(
                {
                    "registry": CONTAINER_TOPIC_REGISTRY,
                    "sample_products": product_records[:5],
                    "sample_spikes": spike_records[:5],
                    "sample_scans": scan_records[:5],
                    "sample_audits": audit_records[:5],
                },
                indent=2,
            )
        )
        return 0

    reg_path = emit_jsonl(out_dir, "kafka.topic.registry", CONTAINER_TOPIC_REGISTRY)
    prod_path = emit_jsonl(out_dir, "maldiv.products.offers", product_records)
    spike_path = emit_jsonl(out_dir, "maldiv.demand.spikes", spike_records)
    scan_path = emit_jsonl(out_dir, "maldiv.custody.tracking", scan_records)
    audit_path = emit_jsonl(out_dir, "maldiv.admin.audit", audit_records)
    print(f"Wrote {len(CONTAINER_TOPIC_REGISTRY)} topic allocations -> {reg_path}")
    print(f"Wrote {len(product_records)} correlated product records -> {prod_path}")
    print(f"Wrote {len(spike_records)} demand spike alerts -> {spike_path}")
    print(f"Wrote {len(scan_records)} scan custody records -> {scan_path}")
    print(f"Wrote {len(audit_records)} admin audit records -> {audit_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
