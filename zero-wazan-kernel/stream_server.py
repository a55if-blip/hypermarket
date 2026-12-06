#!/usr/bin/env python3
"""Zero-dependency HTTP + SSE micro-server for Mal.Div Zero Wazan Kernel.

Serves read-only aggregator data, topology verification, landed MVR quotes,
and low-latency Server-Sent Events (SSE) from public/authorized feeds.
"""

from __future__ import annotations

import argparse
import json
import os
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from kernel import (
    StreamEvent,
    TopologyAudit,
    ZeroWazanRingBuffer,
    calculate_landed_quote,
    query_aggregator_offers,
)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "aggregator" / "aggregator.db"
INGEST_OUT_DIR = ROOT / "zero-wazan-kernel" / "out" / "kafka_topics"
RING = ZeroWazanRingBuffer(capacity=256)

# ---------------------------------------------------------------------------
# SSE broadcast registry (fan-out for POST /api/streams/ingest -> GET /api/stream)
# Each subscriber is {"send": callable, "filters": dict} so sellers/providers
# receive only leads matching their category/scope, island/atoll, and MVR budget.
# ---------------------------------------------------------------------------
_SSE_SUBSCRIBERS: list = []
_SSE_LOCK = threading.Lock()


def _parse_filters(qs: dict) -> dict:
    """Extract SSE subscriber filters from query-string parameters."""
    categories_raw = qs.get("categories", [""])[0]
    categories = [c.strip() for c in categories_raw.split(",") if c.strip()] if categories_raw else []
    try:
        min_mvr = float(qs.get("min_mvr", [None])[0]) if qs.get("min_mvr", [None])[0] else None
    except (TypeError, ValueError):
        min_mvr = None
    try:
        max_mvr = float(qs.get("max_mvr", [None])[0]) if qs.get("max_mvr", [None])[0] else None
    except (TypeError, ValueError):
        max_mvr = None
    return {
        "categories": categories,
        "island": qs.get("island", [None])[0],
        "atoll": qs.get("atoll", [None])[0],
        "min_mvr": min_mvr,
        "max_mvr": max_mvr,
    }


def _intent_matches_filters(intent: dict, filters: dict) -> bool:
    """True when a buyer intent satisfies a subscriber's filters.

    Filter-relevant fields (categories, island, atoll, budget_mvr) live under
    the envelope's ``payload`` key, with a top-level fallback for backfill
    events. A missing intent field is treated as "flexible" (matches) unless
    the subscriber explicitly constrains that dimension.
    """
    payload = intent.get("payload") or {}

    def field(key: str):
        return payload.get(key, intent.get(key))

    if filters.get("categories"):
        intent_cats = field("categories") or []
        if isinstance(intent_cats, str):
            intent_cats = [intent_cats]
        if not any(c in intent_cats for c in filters["categories"]):
            return False
    if filters.get("island") and field("island") not in (None, "", filters["island"]):
        return False
    if filters.get("atoll") and field("atoll") not in (None, "", filters["atoll"]):
        return False
    budget = field("budget_mvr")
    if filters.get("min_mvr") is not None and budget is not None and budget < filters["min_mvr"]:
        return False
    if filters.get("max_mvr") is not None and budget is not None and budget > filters["max_mvr"]:
        return False
    return True


def _sse_broadcast(frame: str, intent: dict | None = None, filters_required: dict | None = None) -> None:
    """Fan out an SSE frame to subscribers whose filters match the intent."""
    dead = []
    with _SSE_LOCK:
        subscribers = list(_SSE_SUBSCRIBERS)
    for sub in subscribers:
        send = sub["send"]
        sub_filters = sub.get("filters") or {}
        if intent is not None and not _intent_matches_filters(intent, sub_filters):
            continue
        if filters_required is not None and not _intent_matches_filters(
            {"categories": [], "island": None, "atoll": None, "budget_mvr": None, **filters_required},
            sub_filters,
        ):
            continue
        try:
            send(frame)
        except (BrokenPipeError, ConnectionResetError, OSError):
            dead.append(sub)
    if dead:
        with _SSE_LOCK:
            _SSE_SUBSCRIBERS[:] = [s for s in _SSE_SUBSCRIBERS if s not in dead]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _topic_filename(topic: str) -> str:
    """Sanitise a topic name into a durable JSONL filename."""
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in topic)
    return f"{safe}.jsonl"


def _append_jsonl(topic: str, envelope: dict) -> Path:
    """Append one JSON object per line to the topic-partitioned JSONL sink."""
    INGEST_OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = INGEST_OUT_DIR / _topic_filename(topic)
    line = json.dumps(envelope, ensure_ascii=False) + "\n"
    with path.open("a", encoding="utf-8") as f:
        f.write(line)
    return path


def _envelope_to_stream_event(envelope: dict) -> StreamEvent:
    """Convert an ingest envelope into a ring-buffer StreamEvent."""
    topic = str(envelope.get("topic", "unknown"))
    event_id = str(envelope.get("event_id", ""))
    payload = envelope.get("payload", {}) or {}
    intensity = 0.9 if topic == "handyman.demand.signals" else 0.5
    return StreamEvent(
        event_id=event_id,
        chapter="AIR",
        source=topic,
        payload=payload,
        intensity=intensity,
        variation=0.5,
        validity="Reporting",
        observed_at=time.time(),
    )


def _sse_frame(envelope: dict, score: float) -> str:
    body = json.dumps(
        {
            "id": envelope.get("event_id"),
            "topic": envelope.get("topic"),
            "score": score,
            "payload": envelope.get("payload", {}),
            "observed_at": envelope.get("observed_at"),
        },
        ensure_ascii=False,
    )
    return f"data: {body}\n\n"


class WazanHandler(BaseHTTPRequestHandler):
    db_path: Path = DEFAULT_DB

    def _send_json(self, code: int, payload: object) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)

        if parsed.path == "/api/topology":
            audit = TopologyAudit()
            self._send_json(200, {
                "valid": audit.is_valid(),
                "defined": audit.defined,
                "undefined": audit.undefined,
                "coherence": audit.coherence,
                "silent_void": audit.silent_void,
                "total": audit.total,
                "core_ratio": audit.core_ratio,
                "mesh_ratio": audit.mesh_ratio,
                "zero_locks": audit.zero_locks,
            })
            return

        if parsed.path == "/api/offers":
            q = qs.get("q", [""])[0]
            limit = min(100, max(1, int(qs.get("limit", ["20"])[0])))
            stats, offers = query_aggregator_offers(self.db_path, search=q, limit=limit)
            self._send_json(200, {"stats": stats, "offers": offers})
            return

        if parsed.path == "/api/quote":
            price_raw = qs.get("price_mvr", [None])[0]
            price_status = qs.get("price_status", ["listed" if price_raw else "not_listed"])[0]
            gst = float(qs.get("gst", ["0.08"])[0])
            duty = float(qs.get("duty", ["0.0"])[0])
            freight = float(qs.get("ferry_freight_mvr", ["0.0"])[0])
            price = float(price_raw) if price_raw not in (None, "", "null") else None
            quote = calculate_landed_quote(
                price_mvr=price,
                price_status=price_status,
                gst_rate=gst,
                duty_rate=duty,
                ferry_freight_mvr=freight,
            )
            self._send_json(200, quote)
            return

        if parsed.path == "/api/stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Connection", "keep-alive")
            self.end_headers()

            def send(frame: str) -> None:
                self.wfile.write(frame.encode("utf-8"))
                self.wfile.flush()

            try:
                send(": connected\n\n")
                # Backfill: latest offers from the aggregator as opening events.
                _, offers = query_aggregator_offers(self.db_path, limit=5)
                for idx, offer in enumerate(offers):
                    ev = StreamEvent(
                        event_id=str(offer["id"]),
                        chapter="AIR",
                        source=str(offer.get("source") or "aggregator"),
                        payload=offer,
                        intensity=0.8 if offer["price_status"] == "listed" else 0.5,
                        variation=max(0.1, 1.0 - idx * 0.15),
                    )
                    RING.push(ev)
                    send(_sse_frame(
                        {
                            "id": ev.event_id,
                            "topic": "maldiv.products.offers",
                            "score": ev.resonance_score,
                            "payload": ev.payload,
                            "observed_at": ev.observed_at,
                        },
                        ev.resonance_score,
                    ))
                    time.sleep(0.05)
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

            # Register this connection as a live SSE subscriber. Filters (from
            # query params) restrict which buyer intents are broadcast here:
            # categories, island, atoll, min_mvr, max_mvr.
            subscriber_filters = _parse_filters(qs)
            subscriber = {"send": send, "filters": subscriber_filters}
            with _SSE_LOCK:
                _SSE_SUBSCRIBERS.append(subscriber)
            try:
                while True:
                    time.sleep(5)
                    try:
                        send(": ping\n\n")
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        return
            finally:
                with _SSE_LOCK:
                    if subscriber in _SSE_SUBSCRIBERS:
                        _SSE_SUBSCRIBERS.remove(subscriber)
            return

        self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)

        if parsed.path != "/api/streams/ingest":
            self._send_json(404, {"error": "Not found"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            length = 0
        raw = self.rfile.read(length) if length else b""

        try:
            envelope = json.loads(raw.decode("utf-8")) if raw else {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_json(400, {"error": "invalid_json"})
            return

        if not isinstance(envelope, dict) or not envelope.get("topic") or not envelope.get("event_id"):
            self._send_json(400, {"error": "envelope must include topic and event_id"})
            return

        envelope.setdefault("observed_at", utc_now_iso())

        try:
            sink_path = _append_jsonl(envelope["topic"], envelope)
            ev = _envelope_to_stream_event(envelope)
            RING.push(ev)
            _sse_broadcast(_sse_frame(envelope, ev.resonance_score), intent=envelope)
        except Exception as exc:  # noqa: BLE001
            self._send_json(502, {"error": f"ingest_failed: {exc}"})
            return

        self._send_json(
            200,
            {
                "accepted": True,
                "event_id": envelope["event_id"],
                "topic": envelope["topic"],
                "sink": str(sink_path),
            },
        )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8790")))
    ap.add_argument("--db", default=str(DEFAULT_DB))
    args = ap.parse_args()

    WazanHandler.db_path = Path(args.db)
    server = ThreadingHTTPServer((args.host, args.port), WazanHandler)
    print(f"Zero Wazan stream server listening on http://{args.host}:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
