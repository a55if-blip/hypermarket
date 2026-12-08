import json
import sqlite3
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from unified_kafka_router import (
    CONTAINER_TOPIC_REGISTRY,
    _buyer_intent_envelope,
    correlate_demand_spikes,
    correlate_products_from_db,
    correlate_tracking_and_audit,
    emit_jsonl,
    forward_demand_signal,
)


class UnifiedKafkaRouterTests(unittest.TestCase):
    def test_atoll_desk_and_jev_remain_isolated_from_internal_topics(self) -> None:
        scopes = {item["container"]: item["market_scope"] for item in CONTAINER_TOPIC_REGISTRY}
        self.assertEqual(scopes["sojern-combined/atoll-desk"], "external_isolated")
        self.assertEqual(scopes["jev-maldives-intelligence"], "external_isolated")
        self.assertEqual(scopes["ibay-com-mv/aggregator"], "internal")
        self.assertEqual(scopes["ibay-com-mv/admin-backend"], "internal")

    def test_correlate_products_from_real_aggregator_db_without_fabricating_prices(self) -> None:
        db_path = Path(__file__).resolve().parent.parent / "aggregator" / "aggregator.db"
        if not db_path.exists():
            self.skipTest("aggregator.db not present")
        records = correlate_products_from_db(
            db_path=db_path,
            maldives_data_dir=Path("/Users/asifm/sojern-combined/maldives-data"),
            limit=10,
        )
        self.assertGreater(len(records), 0)
        for rec in records:
            self.assertEqual(rec["customs_hs_manifest"], "not_connected")
            self.assertEqual(rec["search_trend_signal"], "not_connected")
            self.assertIsNone(rec["marketing_cost_mvr"])
            quote = rec["entry_to_endpoint_quote"]
            if quote["price_status"] == "not_listed":
                self.assertIsNone(quote["landed_total_mvr"])

    def test_correlate_demand_spikes_uses_abc_and_escalation_rules(self) -> None:
        synthetic_products = [
            {
                "product_id": "p_high",
                "product_name": "High Margin Single Supplier",
                "supply_signal": "single_supplier_concentration",
                "entry_to_endpoint_quote": {"landed_total_mvr": 10000.0},
                "suppliers": ["Supplier A"],
            },
            {
                "product_id": "p_gap",
                "product_name": "Unpriced Gap Item",
                "supply_signal": "unpriced_supply_gap",
                "entry_to_endpoint_quote": {"landed_total_mvr": None},
                "suppliers": ["Supplier B"],
            },
        ]
        spikes = correlate_demand_spikes(synthetic_products)
        self.assertEqual(len(spikes), 2)
        high = next(s for s in spikes if s["product_id"] == "p_high")
        self.assertEqual(high["abc_class"], "A")
        self.assertEqual(high["severity"], "S1")
        self.assertEqual(high["escalation_level"], 3)
        gap = next(s for s in spikes if s["product_id"] == "p_gap")
        self.assertEqual(gap["severity"], "S2")

    def test_correlate_tracking_and_audit_reads_scan_events_and_admin_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "tracking.db"
            conn = sqlite3.connect(db_path)
            conn.execute(
                """CREATE TABLE scan_events (
                    id TEXT PRIMARY KEY, package_id TEXT, client_event_id TEXT,
                    handler_id TEXT, location_id TEXT, event_type TEXT,
                    device_time TEXT, server_time TEXT, synced_late INTEGER
                )"""
            )
            conn.execute(
                """CREATE TABLE admin_audit (
                    id TEXT PRIMARY KEY, actor_id TEXT, action TEXT,
                    target TEXT, outcome TEXT, created_at TEXT
                )"""
            )
            conn.execute(
                "INSERT INTO scan_events VALUES ('s1','pkg1','ce1','h1',NULL,'PICKED_UP','t1','t1',0)"
            )
            conn.execute(
                "INSERT INTO admin_audit VALUES ('au1','h1','set_seller_status','seller:s1','success','t1')"
            )
            conn.commit()
            conn.close()

            scans, audits = correlate_tracking_and_audit(db_path, limit=10)
            self.assertEqual(len(scans), 1)
            self.assertEqual(scans[0]["topic"], "maldiv.custody.tracking")
            self.assertEqual(len(audits), 1)
            self.assertEqual(audits[0]["topic"], "maldiv.admin.audit")

    def test_emit_jsonl_writes_topic_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = emit_jsonl(Path(tmp), "maldiv.products.offers", [{"id": 1}])
            self.assertTrue(path.exists())
            self.assertIn('"id": 1', path.read_text(encoding="utf-8"))

    def test_forward_demand_signal_posts_handyman_envelope_to_ingest_endpoint(self) -> None:
        received: dict = {}

        class IngestHandler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                received["path"] = self.path
                received["body"] = json.loads(self.rfile.read(length) or b"{}")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"accepted":true}')

            def log_message(self, *args: object) -> None:
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), IngestHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = forward_demand_signal(
                {"product_id": "p1", "demand_index": 0.5},
                target_url=f"http://127.0.0.1:{port}/api/streams/ingest",
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

        self.assertTrue(result["accepted"])
        self.assertEqual(result["status"], 200)
        self.assertEqual(received["path"], "/api/streams/ingest")
        self.assertEqual(received["body"]["topic"], "handyman.demand.signals")
        self.assertEqual(received["body"]["payload"]["product_id"], "p1")

    def test_forward_demand_signal_reports_failure_on_unreachable_target(self) -> None:
        result = forward_demand_signal(
            {"product_id": "p1", "demand_index": 0.5},
            target_url="http://127.0.0.1:1",
            timeout=2.0,
        )
        self.assertFalse(result["accepted"])

    def test_buyer_intent_envelope_builds_handyman_demand_signal_envelope(self) -> None:
        env = _buyer_intent_envelope({
            "intent_kind": "service",
            "query": "Split AC deep clean",
            "contact": {"type": "mobile", "value": "+9600000000"},
            "budget_mvr": 800,
            "island": "Hithadhoo",
        })
        self.assertEqual(env["topic"], "handyman.demand.signals")
        self.assertTrue(str(env["event_id"]).startswith("handyman.demand.signals:"))
        self.assertEqual(env["payload"]["intent_kind"], "service")
        self.assertEqual(env["payload"]["query"], "Split AC deep clean")

    def test_buyer_intent_envelope_rejects_invalid_intent_kind(self) -> None:
        with self.assertRaises(ValueError):
            _buyer_intent_envelope(
                {
                    "intent_kind": "bogus",
                    "query": "x",
                    "contact": {"type": "mobile", "value": "+960"},
                }
            )


if __name__ == "__main__":
    unittest.main()
