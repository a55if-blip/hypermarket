"""Tests for Zero-Cost Event-Driven Architecture (zero-wazan-kernel/event_log.py)."""

from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "zero-wazan-kernel"))
sys.path.insert(0, str(ROOT / "aggregator"))

import event_log  # noqa: E402
import provenance  # noqa: E402
import store as agg_store  # noqa: E402


def _approve_source(conn, source: str, category: str = "legacy") -> None:
    rec = provenance.register_source(
        source=source, lawful_basis="contract", retention_days=365,
        permitted_access=True, category=category)
    provenance.register_approved_source(
        conn, provenance.approve_source(rec, approved_by="ops_lead"))


class TestEventDrivenSubstrate(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tdb = Path(self.tmp.name) / "tracking.db"
        self.adb = Path(self.tmp.name) / "aggregator.db"
        self.tconn = sqlite3.connect(str(self.tdb), isolation_level=None)
        self.tconn.row_factory = sqlite3.Row
        (ROOT / "tracking" / "schema.sql").read_text()
        self.tconn.executescript((ROOT / "tracking" / "schema.sql").read_text())
        event_log.ensure_event_tables(self.tconn)

        self.aconn = agg_store.connect(self.adb)
        agg_store.init_db(self.aconn)

    def tearDown(self) -> None:
        self.tconn.close()
        self.aconn.close()
        self.tmp.cleanup()

    def test_contract_validation_rejects_invalid_envelopes(self) -> None:
        with self.assertRaises(ValueError):
            event_log.validate_envelope({"event_id": "e1"})  # missing topic
        with self.assertRaises(ValueError):
            event_log.validate_envelope({"topic": "t", "event_id": "e1", "version": 99})
        with self.assertRaises(ValueError):
            event_log.validate_envelope({"topic": "t", "event_id": "e1", "payload": "not-a-dict"})

    def test_durable_log_replay_and_idempotency(self) -> None:
        r1 = event_log.append_event(self.tconn, {
            "topic": "maldiv.sellers.submissions",
            "event_id": "ev_1",
            "event_type": "seller.submitted",
            "payload": {"title": "Solar Inverter", "price_mvr": 4500},
        })
        r2 = event_log.append_event(self.tconn, {
            "topic": "maldiv.sellers.submissions",
            "event_id": "ev_1",  # duplicate
            "payload": {"title": "Solar Inverter", "price_mvr": 4500},
        })
        r3 = event_log.append_event(self.tconn, {
            "topic": "maldiv.custody.tracking",
            "event_id": "ev_2",
            "payload": {"package_id": "pkg_1"},
        })

        self.assertFalse(r1["duplicate"])
        self.assertTrue(r2["duplicate"])
        self.assertEqual(r1["seq"], r2["seq"])
        self.assertGreater(r3["seq"], r1["seq"])

        replayed = event_log.replay_events(self.tconn, after_seq=r1["seq"])
        self.assertEqual(len(replayed), 1)
        self.assertEqual(replayed[0]["event_id"], "ev_2")

    def test_outbox_drain_retry_and_dlq(self) -> None:
        self.tconn.execute("INSERT INTO locations (id, name) VALUES ('MLE', 'Male')")
        self.tconn.execute("INSERT INTO orders (id, origin, destination, created_at) VALUES ('ord_1', 'MLE', 'MLE', '2026-12-07T00:00:00Z')")
        self.tconn.execute(
            "INSERT INTO packages (id, order_id, tracking_token, created_at) VALUES ('pkg_1', 'ord_1', 'tok_1', '2026-12-07T00:00:00Z')"
        )
        self.tconn.execute(
            "INSERT INTO webhook_outbox (id, package_id, event_type, payload, created_at, delivered) "
            "VALUES ('whk_ok', 'pkg_1', 'DELIVERED', '{\"ok\":true}', '2026-12-07T00:00:00Z', 0)"
        )
        res = event_log.drain_webhook_outbox(self.tconn)
        self.assertEqual(res["delivered"], 1)
        self.assertEqual(res["dead_lettered"], 0)

        # Now test failing delivery -> retry -> DLQ
        self.tconn.execute(
            "INSERT INTO webhook_outbox (id, package_id, event_type, payload, created_at, delivered) "
            "VALUES ('whk_fail', 'pkg_1', 'EXCEPTION', '{}', '2026-12-07T00:00:00Z', 0)"
        )

        def boom(_env):
            raise RuntimeError("downstream down")

        r_fail1 = event_log.drain_webhook_outbox(self.tconn, deliver_fn=boom, max_attempts=2)
        self.assertEqual(r_fail1["retried"], 1)
        # Clear next_retry_at to simulate backoff elapsed
        self.tconn.execute("UPDATE webhook_outbox SET next_retry_at = NULL WHERE id = 'whk_fail'")
        r_fail2 = event_log.drain_webhook_outbox(self.tconn, deliver_fn=boom, max_attempts=2)
        self.assertEqual(r_fail2["dead_lettered"], 1)

        dlq = event_log.list_dlq(self.tconn)
        self.assertEqual(len(dlq), 1)
        self.assertEqual(dlq[0]["event_id"], "outbox_whk_fail")

    def test_projection_rebuild_denies_unregistered_source(self) -> None:
        event_log.append_event(self.tconn, {
            "topic": "maldiv.products.offers",
            "event_id": "sub_unregistered_1",
            "payload": {"title": "Sneaky Widget", "seller": "Anon", "price_mvr": 10},
        })
        result = event_log.rebuild_aggregator_projection(self.tconn, self.aconn)
        self.assertEqual(result["denied"], 1, result)
        n = self.aconn.execute("SELECT COUNT(*) FROM offers").fetchone()[0]
        self.assertEqual(n, 0)

    def test_projection_rebuild_accepts_approved_payload_source(self) -> None:
        _approve_source(self.aconn, "approved_feed", category="seller_feed")
        event_log.append_event(self.tconn, {
            "topic": "maldiv.products.offers",
            "event_id": "sub_approved_1",
            "payload": {
                "title": "Legit Widget", "seller": "Shop", "price_mvr": 42,
                "island": "male", "source": "approved_feed",
            },
        })
        result = event_log.rebuild_aggregator_projection(self.tconn, self.aconn)
        self.assertEqual(result["applied"], 1, result)
        row = self.aconn.execute(
            "SELECT source FROM offers WHERE id = 'prj_sub_approved_1'").fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], "approved_feed")

    def test_projection_rebuild_and_observability(self) -> None:
        _approve_source(self.aconn, "event_projection")  # default projection source
        event_log.append_event(self.tconn, {
            "topic": "maldiv.sellers.submissions",
            "event_id": "sub_proj_1",
            "payload": {
                "title": "Dhoani Bilge Pump",
                "seller": "Male Marine",
                "price_mvr": 1250,
                "island": "male",
            },
        })
        p1 = event_log.rebuild_aggregator_projection(self.tconn, self.aconn)
        self.assertEqual(p1["applied"], 1)
        # Second run is idempotent (offset already at latest)
        p2 = event_log.rebuild_aggregator_projection(self.tconn, self.aconn)
        self.assertEqual(p2["applied"], 0)

        row = self.aconn.execute("SELECT title_raw, price_mvr FROM offers WHERE id = 'prj_sub_proj_1'").fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], "Dhoani Bilge Pump")
        self.assertEqual(row[1], 1250.0)

        obs = event_log.get_observability(self.tconn)
        self.assertEqual(obs["events_total"], 1)
        self.assertEqual(obs["consumers"]["aggregator_projection"]["lag"], 0)


if __name__ == "__main__":
    unittest.main()
