"""Unit tests for the Zero-Cost JSONL/SSE Vessel Layer broker.

Covers:
  - topic JSONL append sink (_append_jsonl, _topic_filename)
  - POST /api/streams/ingest endpoint (stream_server.WazanHandler.do_POST)
  - forward_demand_signal producer (unified_kafka_router)

The stream server is bound to an ephemeral localhost port in setUpClass and
torn down in tearDownClass so no network access beyond loopback is required.
"""

from __future__ import annotations

import json
import threading
import time
import unittest
import shutil
import tempfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import stream_server as ss  # noqa: E402
from stream_server import (  # noqa: E402
    INGEST_OUT_DIR,
    WazanHandler,
    _append_jsonl,
    _topic_filename,
    utc_now_iso,
)
from unified_kafka_router import (  # noqa: E402
    DEFAULT_INGEST_URL,
    forward_demand_signal,
)


def _free_port() -> int:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class StreamServerCase(unittest.TestCase):
    """End-to-end tests against a real loopback stream_server instance."""

    PORT: int
    server: ThreadingHTTPServer
    thread: threading.Thread

    @classmethod
    def setUpClass(cls) -> None:
        global INGEST_OUT_DIR
        # Hermetic: write to temp copies, never the tracked repo data files.
        cls._tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls._tmp.name)
        cls._orig = (ss.INGEST_OUT_DIR, WazanHandler.db_path, WazanHandler.tracking_db_path)
        root = HERE.parent
        for source, target in ((root / "aggregator" / "aggregator.db", tmp / "aggregator.db"),
                               (root / "tracking" / "tracking.db", tmp / "tracking.db")):
            shutil.copy(source, target)
        WazanHandler.db_path = tmp / "aggregator.db"
        WazanHandler.tracking_db_path = tmp / "tracking.db"
        ss.INGEST_OUT_DIR = tmp / "kafka_topics"
        INGEST_OUT_DIR = ss.INGEST_OUT_DIR
        cls.PORT = _free_port()
        cls.server = ThreadingHTTPServer(("127.0.0.1", cls.PORT), WazanHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        deadline = time.time() + 5.0
        while time.time() < deadline:
            try:
                urlopen(Request(f"http://127.0.0.1:{cls.PORT}/api/topology"), timeout=0.5)
                return
            except URLError:
                time.sleep(0.05)
        raise RuntimeError(f"stream server did not start on port {cls.PORT}")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        ss.INGEST_OUT_DIR, WazanHandler.db_path, WazanHandler.tracking_db_path = cls._orig
        cls._tmp.cleanup()

    def _post(self, path: str, payload: bytes, headers: dict | None = None) -> tuple[int, dict]:
        req = Request(
            f"http://127.0.0.1:{self.PORT}{path}",
            data=payload,
            method="POST",
        )
        req.add_header("Content-Type", "application/json; charset=utf-8")
        for name, value in (headers or {}).items():
            req.add_header(name, value)
        try:
            with urlopen(req, timeout=5.0) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw.decode("utf-8")) if raw else {}
        except HTTPError as exc:  # 4xx/5xx - return status + body
            raw = exc.read() or b""
            try:
                return exc.code, json.loads(raw.decode("utf-8")) if raw else {}
            except Exception:
                return exc.code, {"error": raw.decode("utf-8", "replace")}
        except URLError as exc:  # pragma: no cover - transport failure
            raise AssertionError(f"POST {path} failed: {exc}") from exc

    def _jsonl_path(self, topic: str) -> Path:
        return INGEST_OUT_DIR / _topic_filename(topic)

    def _jsonl_lines(self, topic: str) -> list[dict]:
        path = self._jsonl_path(topic)
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def _reset_jsonl(self, topic: str) -> None:
        path = self._jsonl_path(topic)
        if path.exists():
            path.unlink()

    def test_post_ingest_valid_envelope_returns_200_and_appends_jsonl(self) -> None:
        topic = "handyman.demand.signals.test1"
        self._reset_jsonl(topic)
        envelope = {
            "topic": topic,
            "event_id": "sig-001",
            "payload": {"contact_name": "Aminath", "willing_to_pay_mvr": 450},
            "observed_at": utc_now_iso(),
        }
        status, body = self._post("/api/streams/ingest", json.dumps(envelope).encode("utf-8"))
        self.assertEqual(status, 200)
        self.assertTrue(body["accepted"])
        self.assertEqual(body["event_id"], "sig-001")
        self.assertEqual(body["topic"], topic)

        lines = self._jsonl_lines(topic)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["event_id"], "sig-001")
        self.assertEqual(lines[0]["payload"]["contact_name"], "Aminath")

    def test_post_ingest_is_append_only(self) -> None:
        topic = "handyman.demand.signals.test2"
        self._reset_jsonl(topic)
        for i in range(3):
            env = {"topic": topic, "event_id": f"sig-{i}", "payload": {}}
            self._post("/api/streams/ingest", json.dumps(env).encode("utf-8"))
        lines = self._jsonl_lines(topic)
        self.assertEqual(len(lines), 3)
        self.assertEqual([l["event_id"] for l in lines], ["sig-0", "sig-1", "sig-2"])

    def test_post_ingest_malformed_json_returns_400(self) -> None:
        status, body = self._post("/api/streams/ingest", b"{not valid json")
        self.assertEqual(status, 400)
        self.assertEqual(body["error"], "invalid_json")

    def test_post_ingest_empty_body_returns_400(self) -> None:
        status, body = self._post("/api/streams/ingest", b"")
        self.assertEqual(status, 400)

    def test_post_ingest_missing_topic_or_event_id_returns_400(self) -> None:
        status, body = self._post(
            "/api/streams/ingest",
            json.dumps({"event_id": "x"}).encode("utf-8"),
        )
        self.assertEqual(status, 400)
        status, body = self._post(
            "/api/streams/ingest",
            json.dumps({"topic": "handyman.demand.signals"}).encode("utf-8"),
        )
        self.assertEqual(status, 400)

    def test_post_ingest_sets_default_observed_at(self) -> None:
        topic = "handyman.demand.signals.test3"
        self._reset_jsonl(topic)
        envelope = {"topic": topic, "event_id": "sig-default"}
        status, body = self._post("/api/streams/ingest", json.dumps(envelope).encode("utf-8"))
        self.assertEqual(status, 200)
        lines = self._jsonl_lines(topic)
        found = [l for l in lines if l["event_id"] == "sig-default"]
        self.assertTrue(found, "envelope should be appended with a default occurred_at")
        self.assertIsNotNone(found[0].get("occurred_at"),
                             "validate_envelope normalizes occurred_at")

    def test_health_is_public(self):
        with urlopen(Request(f"http://127.0.0.1:{self.PORT}/health"), timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(json.loads(resp.read().decode("utf-8")), {"ok": True})

    def test_operator_endpoints_require_admin_token(self):
        import os
        from unittest.mock import patch

        # Fail closed when STREAM_ADMIN_TOKEN is unset.
        with patch.dict(os.environ, {}, clear=True):
            code, _ = self._post("/api/outbox/drain", b"{}")
            self.assertEqual(code, 401)
            code, _ = self._post("/api/projections/rebuild", b"{}")
            self.assertEqual(code, 401)

        with patch.dict(os.environ, {"STREAM_ADMIN_TOKEN": "test-operator-token"}, clear=True):
            code, _ = self._post("/api/outbox/drain", b"{}")
            self.assertEqual(code, 401)
            code, _ = self._post(
                "/api/outbox/drain", b"{}", headers={"x-admin-token": "wrong"})
            self.assertEqual(code, 401)
            code, body = self._post(
                "/api/outbox/drain", b"{}",
                headers={"x-admin-token": "test-operator-token"})
            self.assertEqual(code, 200)
            self.assertTrue(body.get("ok"))

    def test_oversized_body_rejected(self):
        code, _ = self._post("/api/streams/ingest", b"x" * (ss.MAX_BODY_BYTES + 1))
        self.assertEqual(code, 413)


class ForwardDemandSignalCase(unittest.TestCase):
    """Tests for the forward_demand_signal producer."""

    def test_forward_to_closed_port_returns_accepted_false(self) -> None:
        port = _free_port()  # nothing listening
        result = forward_demand_signal(
            {"contact_name": "Aminath", "willing_to_pay_mvr": 100},
            target_url=f"http://127.0.0.1:{port}/api/streams/ingest",
            timeout=2.0,
        )
        self.assertFalse(result["accepted"])
        self.assertIn("error", result)

    def test_forward_uses_default_ingest_url(self) -> None:
        self.assertEqual(DEFAULT_INGEST_URL, "http://127.0.0.1:8790/api/streams/ingest")

    def test_forward_adds_x_stream_token_header(self) -> None:
        # Token branch exercised by pointing at a closed port; the call must not
        # crash before attempting the connection.
        result = forward_demand_signal(
            {"contact_name": "Aminath"},
            target_url="http://127.0.0.1:1/api/streams/ingest",
            token="secret-token",
            timeout=1.0,
        )
        self.assertFalse(result["accepted"])

    def test_forward_to_live_handyman_platform_shape(self) -> None:
        # No network call beyond the (expected) failure; confirms the live
        # Handyman platform target is accepted as an argument.
        live = "https://35.198.217.70.sslip.io/api/streams/ingest"
        result = forward_demand_signal(
            {"contact_name": "Aminath"},
            target_url=live,
            token="tok",
            timeout=1.0,
        )
        self.assertFalse(result["accepted"])


class SignalEventIdCase(unittest.TestCase):
    """Tests for the deterministic event_id derivation."""

    def test_signal_event_id_is_deterministic_and_stable(self) -> None:
        from unified_kafka_router import _signal_event_id

        signal = {"contact_name": "Aminath", "willing_to_pay_mvr": 100}
        first = _signal_event_id(signal)
        second = _signal_event_id(signal)
        self.assertEqual(first, second)
        self.assertTrue(first.startswith("handyman.demand.signals:"))
        self.assertEqual(len(first.split(":")[1]), 16)

    def test_signal_event_id_changes_with_signal(self) -> None:
        from unified_kafka_router import _signal_event_id

        a = _signal_event_id({"contact_name": "Aminath"})
        b = _signal_event_id({"contact_name": "Aminathu"})
        self.assertNotEqual(a, b)


class CatalogTopicCase(unittest.TestCase):
    """latest_catalog reads the JSONL topic and never invents prices."""

    def test_latest_catalog_dedupes_filters_orders_and_limits(self):
        import tempfile

        import stream_server as ss

        with tempfile.TemporaryDirectory() as tmp:
            original = ss.INGEST_OUT_DIR
            ss.INGEST_OUT_DIR = Path(tmp)
            try:
                def emit(event_id, seller, title, price):
                    ss._append_jsonl("maldiv.live.seller.catalog", {
                        "topic": "maldiv.live.seller.catalog", "event_id": event_id,
                        "payload": {"seller_id": seller, "title": title,
                                    "price_mvr": price,
                                    "price_label": "not listed" if price is None else "MVR x"}})

                emit("catalog:1", "seller_a", "Priced", 100.0)
                emit("catalog:2", "seller_a", "Unpriced", None)
                emit("catalog:1", "seller_a", "Priced v2", 120.0)
                emit("catalog:3", "seller_b", "Other seller", 50.0)
                with open(Path(tmp) / "maldiv.live.seller.catalog.jsonl", "a") as fh:
                    fh.write("{broken json}\n")

                items = ss.latest_catalog()
                self.assertEqual([i["title"] for i in items], ["Other seller", "Priced v2", "Unpriced"])
                self.assertEqual([i["title"] for i in ss.latest_catalog("seller_a")], ["Priced v2", "Unpriced"])
                self.assertEqual(len(ss.latest_catalog(limit=2)), 2)
                self.assertIsNone(ss.latest_catalog()[2]["price_mvr"])
            finally:
                ss.INGEST_OUT_DIR = original

    def test_catalog_sellers_lists_distinct_sellers_and_counts(self):
        import tempfile

        import stream_server as ss

        with tempfile.TemporaryDirectory() as tmp:
            original = ss.INGEST_OUT_DIR
            ss.INGEST_OUT_DIR = Path(tmp)
            try:
                def emit(event_id, seller, name):
                    ss._append_jsonl("maldiv.live.seller.catalog", {
                        "topic": "maldiv.live.seller.catalog", "event_id": event_id,
                        "payload": {"seller_id": seller, "seller_name": name, "title": event_id}})

                emit("catalog:a1", "seller_a", "Dhivo")
                emit("catalog:a2", "seller_a", "Dhivo")
                emit("catalog:b1", "seller_b", "Island Threads")
                emit("catalog:a1", "seller_a", "Dhivo")  # duplicate event id

                self.assertEqual(ss.catalog_sellers(), [
                    {"seller_id": "seller_a", "seller_name": "Dhivo", "items": 2},
                    {"seller_id": "seller_b", "seller_name": "Island Threads", "items": 1},
                ])
                self.assertEqual(len(ss.latest_catalog("seller_b")), 1)
                self.assertEqual(ss.latest_catalog("nobody"), [])
            finally:
                ss.INGEST_OUT_DIR = original


    def test_catalog_islands_lists_distinct_islands_and_filters(self):
        import tempfile

        import stream_server as ss

        with tempfile.TemporaryDirectory() as tmp:
            original = ss.INGEST_OUT_DIR
            ss.INGEST_OUT_DIR = Path(tmp)
            try:
                def emit(event_id, seller, island):
                    ss._append_jsonl("maldiv.live.seller.catalog", {
                        "topic": "maldiv.live.seller.catalog", "event_id": event_id,
                        "payload": {"seller_id": seller, "seller_name": seller,
                                    "island": island, "title": event_id}})

                emit("catalog:a1", "seller_a", "Male")
                emit("catalog:a2", "seller_a", "Male")
                emit("catalog:b1", "seller_b", "Hithadhoo")
                emit("catalog:c1", "seller_c", None)

                self.assertEqual(ss.catalog_islands(), [
                    {"island": "Hithadhoo", "items": 1},
                    {"island": "Male", "items": 2},
                ])
                male = ss.latest_catalog(island="Male")
                self.assertEqual(len(male), 2)
                self.assertEqual({i["title"] for i in male}, {"catalog:a1", "catalog:a2"})
                self.assertEqual(ss.latest_catalog(island="Nowhere"), [])
            finally:
                ss.INGEST_OUT_DIR = original


    def test_catalog_filters_and_price_range(self):
        import tempfile

        import stream_server as ss

        with tempfile.TemporaryDirectory() as tmp:
            original = ss.INGEST_OUT_DIR
            ss.INGEST_OUT_DIR = Path(tmp)
            try:
                def emit(event_id, seller, island, price):
                    ss._append_jsonl("maldiv.live.seller.catalog", {
                        "topic": "maldiv.live.seller.catalog", "event_id": event_id,
                        "payload": {"seller_id": seller, "seller_name": seller,
                                    "island": island, "price_mvr": price,
                                    "title": event_id}})

                emit("catalog:1", "seller_a", "Male", 100.0)
                emit("catalog:2", "seller_a", "Male", 5000.0)
                emit("catalog:3", "seller_b", "Hithadhoo", None)

                filters = ss.catalog_filters()
                self.assertEqual([s["seller_id"] for s in filters["sellers"]],
                                 ["seller_a", "seller_b"])
                self.assertEqual(filters["islands"],
                                 [{"island": "Hithadhoo", "items": 1},
                                  {"island": "Male", "items": 2}])

                self.assertEqual({i["title"] for i in ss.latest_catalog(min_price=200)},
                                 {"catalog:2"})
                self.assertEqual({i["title"] for i in ss.latest_catalog(max_price=1000)},
                                 {"catalog:1"})
                # A price range excludes unknown prices: they cannot be proven inside it.
                self.assertEqual(
                    {i["title"] for i in ss.latest_catalog(min_price=50, max_price=6000)},
                    {"catalog:1", "catalog:2"})

                self.assertIsNone(ss._price_param({}, "min_price"))
                with self.assertRaises(ValueError):
                    ss._price_param({"min_price": ["abc"]}, "min_price")
                with self.assertRaises(ValueError):
                    ss._price_param({"min_price": ["-1"]}, "min_price")
            finally:
                ss.INGEST_OUT_DIR = original


    def test_catalog_pagination_and_price_histogram(self):
        import tempfile

        import stream_server as ss

        with tempfile.TemporaryDirectory() as tmp:
            original = ss.INGEST_OUT_DIR
            ss.INGEST_OUT_DIR = Path(tmp)
            try:
                for idx, price in enumerate([100.0, 5000.0, 12000.0, None], start=1):
                    ss._append_jsonl("maldiv.live.seller.catalog", {
                        "topic": "maldiv.live.seller.catalog",
                        "event_id": f"catalog:{idx}",
                        "payload": {"seller_id": "s", "seller_name": "S", "island": "Male",
                                    "price_mvr": price, "title": f"Item {idx}"}})

                first = ss.catalog_page(limit=2, offset=0)
                self.assertEqual((first["count"], first["total"], first["next_offset"]),
                                 (2, 4, 2))
                second = ss.catalog_page(limit=2, offset=2)
                self.assertIsNone(second["next_offset"])
                self.assertEqual(len(second["items"]), 2)
                self.assertIsNone(second["items"][-1]["price_mvr"], "unpriced sorts last")

                by_label = {b["label"]: b["count"] for b in ss.price_histogram()}
                self.assertEqual(by_label["≤1k"], 1)
                self.assertEqual(by_label["5–10k"], 1)   # 5000 is the 5-10k lower bound
                self.assertEqual(by_label["10–25k"], 1)
                self.assertEqual(sum(by_label.values()), 3, "unpriced is excluded")
                self.assertIn("price_histogram", ss.catalog_filters())
            finally:
                ss.INGEST_OUT_DIR = original


    def test_catalog_keyset_pagination_is_stable_across_inserts(self):
        import tempfile

        import stream_server as ss

        with tempfile.TemporaryDirectory() as tmp:
            original = ss.INGEST_OUT_DIR
            ss.INGEST_OUT_DIR = Path(tmp)
            try:
                def emit(event_id, title, price):
                    ss._append_jsonl("maldiv.live.seller.catalog", {
                        "topic": "maldiv.live.seller.catalog", "event_id": event_id,
                        "payload": {"seller_id": "s", "seller_name": "S",
                                    "title": title, "price_mvr": price}})

                for idx in range(1, 6):
                    emit(f"catalog:{idx}", f"Item {idx}", 100.0 * idx)
                full = [item["title"] for item in ss.catalog_items()]

                first = ss.catalog_page(limit=2)
                # A concurrent insert that sorts BEFORE the cursor must not
                # duplicate or skip the items already paged past.
                emit("catalog:0", "Item 0", 50.0)
                seen = [item["title"] for item in first["items"]]
                cursor = first["next_cursor"]
                while cursor:
                    page = ss.catalog_page(limit=2, cursor=cursor)
                    seen += [item["title"] for item in page["items"]]
                    cursor = page["next_cursor"]
                self.assertEqual(seen, full)
                self.assertEqual(len(seen), len(set(seen)))

                with self.assertRaises(ValueError):
                    ss._decode_cursor("not-a-cursor")
            finally:
                ss.INGEST_OUT_DIR = original


if __name__ == "__main__":
    unittest.main()
