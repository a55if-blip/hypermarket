"""Unit tests for Phase 1 — Unified Buyer-Seller Hub.

Covers:
  - stream_server SSE subscriber filtering (_parse_filters, _intent_matches_filters)
  - buyer-intent envelope validation (_buyer_intent_envelope)
  - Goods / Service / Bundle matchers (match_*_intent)
  - capture_buyer_intent validation + forwarding

No server bind is required: filter helpers are pure functions, and matchers
run against a temp aggregator.db.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from stream_server import (  # noqa: E402
    _intent_matches_filters,
    _parse_filters,
)
from unified_kafka_router import (  # noqa: E402
    BUYER_INTENT_KINDS,
    _buyer_intent_envelope,
    capture_buyer_intent,
    match_bundle_intent,
    match_goods_intent,
    match_service_intent,
)

AGGREGATOR_ROOT = HERE.parent / "aggregator"
sys.path.insert(0, str(AGGREGATOR_ROOT))
import provenance  # noqa: E402
import store  # noqa: E402


def _approve_seller_feed(conn) -> None:
    # Store boundary is default-deny: seed only via an approved registry source.
    rec = provenance.register_source(
        source="seller_feed", lawful_basis="contract", retention_days=180,
        permitted_access=True, category="seller_feed")
    provenance.register_approved_source(
        conn, provenance.approve_source(rec, approved_by="ops_lead"))


def fresh_agg_db() -> Path:
    db = Path(tempfile.mkdtemp()) / "agg.db"
    conn = store.connect(db)
    store.init_db(conn)
    conn.close()
    return db


def seed_offers(db: Path) -> None:
    conn = store.connect(db)
    store.init_db(conn)
    _approve_seller_feed(conn)
    store.upsert_offer(conn, title="Daikin 12,000 BTU Split AC", price=6500, seller="CoolTech", location="Hulhumalé", source="seller_feed")
    store.upsert_offer(conn, title="Mitsubishi 18,000 BTU Split AC", price=9500, seller="IslandCool", location="Malé", source="seller_feed")
    store.upsert_offer(conn, title="LG Window AC 12,000 BTU", price=None, seller="HomeMart", location="Hulhumalé", source="seller_feed")
    store.upsert_offer(conn, title="Kitchen Sink Plumbing Visit", price=400, seller="FixIt", location="Hithadhoo", source="seller_feed")
    conn.close()


class SSEFilterCase(unittest.TestCase):
    """Pure filter logic — no socket bind."""

    def test_parse_filters(self) -> None:
        qs = {
            "categories": ["AC & HVAC,goods"],
            "island": ["Hulhumalé"],
            "atoll": ["Kaafu"],
            "min_mvr": ["1000"],
            "max_mvr": ["8000"],
        }
        f = _parse_filters(qs)
        self.assertEqual(f["categories"], ["AC & HVAC", "goods"])
        self.assertEqual(f["island"], "Hulhumalé")
        self.assertEqual(f["atoll"], "Kaafu")
        self.assertEqual(f["min_mvr"], 1000.0)
        self.assertEqual(f["max_mvr"], 8000.0)

    def test_parse_filters_empty(self) -> None:
        f = _parse_filters({})
        self.assertEqual(f["categories"], [])
        self.assertIsNone(f["island"])
        self.assertIsNone(f["min_mvr"])
        self.assertIsNone(f["max_mvr"])

    def test_intent_matches_filters_all_match(self) -> None:
        intent = {"categories": ["goods"], "island": "Hulhumalé", "atoll": "Kaafu", "budget_mvr": 5000}
        filters = {"categories": ["goods"], "island": "Hulhumalé", "min_mvr": 1000, "max_mvr": 8000}
        self.assertTrue(_intent_matches_filters(intent, filters))

    def test_intent_category_mismatch(self) -> None:
        intent = {"categories": ["services"], "island": "Hulhumalé", "budget_mvr": 5000}
        filters = {"categories": ["goods"]}
        self.assertFalse(_intent_matches_filters(intent, filters))

    def test_intent_island_mismatch(self) -> None:
        intent = {"categories": ["goods"], "island": "Hithadhoo", "budget_mvr": 5000}
        filters = {"categories": ["goods"], "island": "Hulhumalé"}
        self.assertFalse(_intent_matches_filters(intent, filters))

    def test_intent_budget_over_max(self) -> None:
        intent = {"categories": ["goods"], "island": "Hulhumalé", "budget_mvr": 9000}
        filters = {"categories": ["goods"], "max_mvr": 8000}
        self.assertFalse(_intent_matches_filters(intent, filters))

    def test_intent_flexible_fields_match(self) -> None:
        # Missing island/budget on intent is treated as flexible.
        intent = {"categories": ["goods"]}
        filters = {"categories": ["goods"], "island": "Hulhumalé", "max_mvr": 8000}
        self.assertTrue(_intent_matches_filters(intent, filters))

    def test_intent_atoll_filter(self) -> None:
        intent = {"categories": ["goods"], "atoll": "Kaafu", "budget_mvr": 3000}
        filters = {"categories": ["goods"], "atoll": "Kaafu"}
        self.assertTrue(_intent_matches_filters(intent, filters))


class BuyerIntentEnvelopeCase(unittest.TestCase):
    """Envelope validation (FR-001)."""

    def test_valid_good_envelope(self) -> None:
        env = _buyer_intent_envelope({
            "intent_kind": "good",
            "contact": {"type": "mobile", "value": "+9607781234"},
            "query": "12,000 BTU AC",
            "island": "Hulhumalé",
            "budget_mvr": 6000,
        })
        self.assertEqual(env["topic"], "handyman.demand.signals")
        self.assertEqual(env["payload"]["intent_kind"], "good")
        self.assertEqual(env["payload"]["contact"], {"type": "mobile", "value": "+9607781234"})
        self.assertEqual(env["payload"]["budget_mvr"], 6000.0)
        self.assertIsNotNone(env["event_id"])
        self.assertIsNotNone(env["observed_at"])

    def test_valid_email_envelope(self) -> None:
        env = _buyer_intent_envelope({
            "intent_kind": "service",
            "contact": {"type": "email", "value": "user@example.com"},
            "query": "AC leaking",
        })
        self.assertEqual(env["payload"]["contact"]["type"], "email")

    def test_invalid_intent_kind(self) -> None:
        with self.assertRaises(ValueError):
            _buyer_intent_envelope({"intent_kind": "food", "contact": {"type": "mobile", "value": "1"}, "query": "x"})

    def test_missing_contact(self) -> None:
        with self.assertRaises(ValueError):
            _buyer_intent_envelope({"intent_kind": "good", "contact": {}, "query": "x"})

    def test_missing_query(self) -> None:
        with self.assertRaises(ValueError):
            _buyer_intent_envelope({"intent_kind": "good", "contact": {"type": "mobile", "value": "1"}})

    def test_intent_kinds(self) -> None:
        self.assertEqual(BUYER_INTENT_KINDS, {"good", "service", "bundle"})


class GoodsMatcherCase(unittest.TestCase):
    """Goods Matcher against a temp aggregator.db."""

    def test_goods_match_returns_price_range_and_offers(self) -> None:
        db = fresh_agg_db()
        seed_offers(db)
        result = match_goods_intent("Daikin 12,000 BTU Split AC", island="Hulhumalé", budget_mvr=7000, db_path=db)
        self.assertTrue(result["matched"])
        self.assertEqual(result["intent_kind"], "good")
        self.assertIsNotNone(result["price_range"])
        self.assertEqual(result["price_range"]["min_mvr"], 6500)
        self.assertEqual(result["price_range"]["max_mvr"], 6500)
        self.assertGreaterEqual(result["seller_count"], 1)

    def test_goods_match_includes_unpriced_offer(self) -> None:
        db = fresh_agg_db()
        seed_offers(db)
        # LG Window AC has price None; it must surface as not_listed, never invented.
        result = match_goods_intent("LG Window AC 12,000 BTU", db_path=db)
        self.assertTrue(result["matched"])
        self.assertTrue(any(o["price_status"] == "not_listed" and o["price_mvr"] is None for o in result["offers"]))

    def test_goods_budget_filters_out_overpriced(self) -> None:
        db = fresh_agg_db()
        seed_offers(db)
        result = match_goods_intent("Mitsubishi 18,000 BTU Split AC", budget_mvr=5000, db_path=db)
        # 9500 > 5000 so filtered out → no match.
        self.assertFalse(result["matched"])
        self.assertEqual(result["seller_count"], 0)

    def test_goods_island_filter(self) -> None:
        db = fresh_agg_db()
        seed_offers(db)
        result = match_goods_intent("AC", island="Hithadhoo", db_path=db)
        for o in result["offers"]:
            self.assertEqual(o["island"], "Hithadhoo")

    def test_goods_no_match(self) -> None:
        db = fresh_agg_db()
        seed_offers(db)
        result = match_goods_intent("nonexistent widget xyz", db_path=db)
        self.assertFalse(result["matched"])
        self.assertEqual(result["seller_count"], 0)


class ServiceMatcherCase(unittest.TestCase):
    """Service Matcher against in-repo taxonomy."""

    def test_service_match_ac_hvac(self) -> None:
        result = match_service_intent("split AC leaking", island="Hithadhoo", budget_mvr=550)
        self.assertTrue(result["matched"])
        scopes = [s["scope"] for s in result["scopes"]]
        self.assertIn("AC & HVAC", scopes)
        ac = next(s for s in result["scopes"] if s["scope"] == "AC & HVAC")
        self.assertEqual(ac["typical_rate_mvr"], 300)
        self.assertTrue(ac["affordable"])

    def test_service_budget_unaffordable(self) -> None:
        result = match_service_intent("AC repair", budget_mvr=100)
        ac = next(s for s in result["scopes"] if s["scope"] == "AC & HVAC")
        self.assertFalse(ac["affordable"])

    def test_service_no_match(self) -> None:
        result = match_service_intent("zzz unknowable thing")
        self.assertFalse(result["matched"])
        self.assertEqual(result["scopes"], [])


class BundleMatcherCase(unittest.TestCase):
    """Bundle Mode combines goods + services."""

    def test_bundle_combines(self) -> None:
        db = fresh_agg_db()
        seed_offers(db)
        result = match_bundle_intent("12,000 BTU AC", island="Hulhumalé", budget_mvr=7000, db_path=db)
        self.assertEqual(result["intent_kind"], "bundle")
        self.assertIsInstance(result["goods"], dict)
        self.assertIsInstance(result["services"], dict)


class CaptureBuyerIntentCase(unittest.TestCase):
    """capture_buyer_intent validation + forwarding (no local broker required)."""

    def test_capture_validation_error(self) -> None:
        result = capture_buyer_intent({"intent_kind": "bad", "contact": {}, "query": ""})
        self.assertFalse(result["accepted"])
        self.assertIn("error", result)

    def test_capture_happy_path_closed_port(self) -> None:
        # Nothing listening → forward accepted False, but match still runs.
        result = capture_buyer_intent({
            "intent_kind": "good",
            "contact": {"type": "mobile", "value": "+9607781234"},
            "query": "12,000 BTU AC",
            "island": "Hulhumalé",
            "budget_mvr": 7000,
        })
        self.assertTrue(result["accepted"])
        self.assertIn("match", result)
        self.assertIn("envelope", result)
        self.assertEqual(result["match"]["intent_kind"], "good")
        self.assertFalse(result["forwarded"])


if __name__ == "__main__":
    unittest.main()
