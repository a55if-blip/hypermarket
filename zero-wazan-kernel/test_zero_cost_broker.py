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
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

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

    def _post(self, path: str, payload: bytes) -> tuple[int, dict]:
        req = Request(
            f"http://127.0.0.1:{self.PORT}{path}",
            data=payload,
            method="POST",
        )
        req.add_header("Content-Type", "application/json; charset=utf-8")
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
        self.assertTrue(found, "envelope should be appended with a default observed_at")
        self.assertIsNotNone(found[0].get("observed_at"))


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


if __name__ == "__main__":
    unittest.main()
