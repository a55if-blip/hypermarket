#!/usr/bin/env python3
"""Zero-dependency HTTP + SSE micro-server for Mal.Div Zero Wazan Kernel.

Serves read-only aggregator data, topology verification, landed MVR quotes,
durable SQLite event log + Last-Event-ID replay, outbox relay, DLQ/observability,
and low-latency Server-Sent Events (SSE) from public/authorized feeds.
"""

from __future__ import annotations

import argparse
import base64
import hmac
import json
import math
import os
import sqlite3
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import event_log
from kernel import (
    StreamEvent,
    TopologyAudit,
    ZeroWazanRingBuffer,
    calculate_landed_quote,
    query_aggregator_offers,
)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "aggregator") not in sys.path:
    sys.path.insert(0, str(ROOT / "aggregator"))

import feed_ingest  # noqa: E402
import store as agg_store  # noqa: E402

DEFAULT_DB = Path(os.environ.get("AGGREGATOR_DB", ROOT / "aggregator" / "aggregator.db"))
DEFAULT_TRACKING_DB = Path(os.environ.get("TRACKING_DB", ROOT / "tracking" / "tracking.db"))
INGEST_OUT_DIR = ROOT / "zero-wazan-kernel" / "out" / "kafka_topics"
RING = ZeroWazanRingBuffer(capacity=256)

# Operator endpoints (outbox drain, projection rebuild) mutate durable state,
# so they fail closed: without STREAM_ADMIN_TOKEN set they return 401 to
# everyone. Public intake (/api/streams/ingest, /api/sellers/submit) stays
# open by design — those paths are provenance-gated and idempotent downstream.
MAX_BODY_BYTES = 1_000_000
ADMIN_TOKEN_ENV = "STREAM_ADMIN_TOKEN"
OPERATOR_PATHS = ("/api/outbox/drain", "/api/projections/rebuild")


def _operator_authorized(headers) -> bool:
    expected = (os.environ.get(ADMIN_TOKEN_ENV) or "").strip()
    if not expected:
        return False
    supplied = (headers.get("x-admin-token") or headers.get("x-stream-token") or "").strip()
    return bool(supplied) and hmac.compare_digest(supplied, expected)

# ---------------------------------------------------------------------------
# SSE broadcast registry (fan-out for POST /api/streams/ingest -> GET /api/stream)
# Each subscriber is {"send": callable, "filters": dict} so sellers/providers
# receive only leads matching their category/scope, island/atoll, and MVR budget.
# ---------------------------------------------------------------------------
_SSE_SUBSCRIBERS: list = []
_SSE_LOCK = threading.Lock()


def _open_tracking_db(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    event_log.ensure_event_tables(conn)
    return conn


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
    """True when a buyer intent satisfies a subscriber's filters."""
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


def _read_topic(topic: str) -> list[dict]:
    """Read every complete line of a topic's JSONL sink; skip malformed lines."""
    path = INGEST_OUT_DIR / _topic_filename(topic)
    if not path.exists():
        return []
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def catalog_entries(seller: str | None = None, island: str | None = None,
                    min_price: float | None = None,
                    max_price: float | None = None) -> list[tuple[str, dict]]:
    """(event_id, payload) for the latest event per item, filtered and sorted.

    Sort order is (unpriced last, title, event_id), so a keyset cursor is stable.
    A price range only matches priced items: an unlisted price is unknown, so it
    cannot be proven inside a numeric range.
    """
    latest: dict[str, dict] = {}
    for event in _read_topic("maldiv.live.seller.catalog"):
        payload = event.get("payload") or {}
        if seller and payload.get("seller_id") != seller:
            continue
        if island and payload.get("island") != island:
            continue
        price = payload.get("price_mvr")
        if min_price is not None or max_price is not None:
            if not isinstance(price, (int, float)):
                continue
            if min_price is not None and price < min_price:
                continue
            if max_price is not None and price > max_price:
                continue
        latest[event.get("event_id")] = payload
    entries = list(latest.items())
    entries.sort(key=_entry_key)
    return entries


def _entry_key(entry: tuple[str, dict]) -> tuple[int, str, str]:
    event_id, payload = entry
    return (1 if payload.get("price_mvr") is None else 0,
            payload.get("title") or "", event_id)


def _encode_cursor(entry: tuple[str, dict]) -> str:
    event_id, payload = entry
    raw = json.dumps([1 if payload.get("price_mvr") is None else 0,
                      payload.get("title") or "", event_id], separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str) -> tuple[int, str, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        unpriced, title, event_id = json.loads(base64.urlsafe_b64decode(padded))
        return (int(unpriced), str(title), str(event_id))
    except (ValueError, TypeError, json.JSONDecodeError) as err:
        raise ValueError("invalid cursor") from err


def catalog_items(seller: str | None = None, island: str | None = None,
                  min_price: float | None = None, max_price: float | None = None) -> list[dict]:
    """Payloads only (see `catalog_entries`)."""
    return [payload for _event_id, payload in catalog_entries(seller, island, min_price, max_price)]


def latest_catalog(seller: str | None = None, limit: int = 50,
                   island: str | None = None, min_price: float | None = None,
                   max_price: float | None = None, offset: int = 0) -> list[dict]:
    """One page of catalog items (see `catalog_items`)."""
    items = catalog_items(seller, island, min_price, max_price)
    return items[offset:offset + limit]


def catalog_page(limit: int = 50, offset: int = 0, seller: str | None = None,
                 island: str | None = None, min_price: float | None = None,
                 max_price: float | None = None, cursor: str | None = None) -> dict:
    """A page with metadata for the next one (offset or keyset cursor).

    A cursor is authoritative when supplied: it resumes after the exact
    (unpriced, title, event_id) key, so concurrent inserts cannot duplicate or
    skip items the way an offset can.
    """
    entries = catalog_entries(seller, island, min_price, max_price)
    total = len(entries)
    if cursor:
        after = _decode_cursor(cursor)
        entries = [entry for entry in entries if _entry_key(entry) > after]
        offset = 0
    page = entries[offset:offset + limit]
    next_cursor = _encode_cursor(page[-1]) if page and len(entries) > len(page) else None
    next_offset = None if cursor else (
        offset + len(page) if offset + len(page) < total else None)
    return {"count": len(page), "total": total, "limit": limit, "offset": offset,
            "next_offset": next_offset, "next_cursor": next_cursor,
            "items": [payload for _event_id, payload in page]}


def catalog_sellers() -> list[dict]:
    """Distinct sellers in the catalog topic, with latest-item counts."""
    sellers: dict[str, dict] = {}
    for event in _read_topic("maldiv.live.seller.catalog"):
        payload = event.get("payload") or {}
        seller_id = payload.get("seller_id")
        if not seller_id:
            continue
        entry = sellers.setdefault(seller_id, {
            "seller_id": seller_id,
            "seller_name": payload.get("seller_name") or seller_id,
            "items": set(),
        })
        entry["items"].add(event.get("event_id"))
    out = [{"seller_id": entry["seller_id"], "seller_name": entry["seller_name"],
            "items": len(entry["items"])} for entry in sellers.values()]
    out.sort(key=lambda entry: (entry["seller_name"].lower(), entry["seller_id"]))
    return out


def catalog_islands() -> list[dict]:
    """Distinct islands in the catalog topic, with latest-item counts."""
    islands: dict[str, set] = {}
    for event in _read_topic("maldiv.live.seller.catalog"):
        island = (event.get("payload") or {}).get("island")
        if not island:
            continue
        islands.setdefault(island, set()).add(event.get("event_id"))
    out = [{"island": island, "items": len(ids)} for island, ids in islands.items()]
    out.sort(key=lambda entry: entry["island"].lower())
    return out


PRICE_BUCKETS = [
    (0, 1000, "≤1k"),
    (1000, 5000, "1–5k"),
    (5000, 10000, "5–10k"),
    (10000, 25000, "10–25k"),
    (25000, 50000, "25–50k"),
    (50000, 100000, "50–100k"),
    (100000, None, "100k+"),
]


def price_histogram(seller: str | None = None, island: str | None = None) -> list[dict]:
    """Price distribution over priced catalog items; unpriced items are excluded."""
    counts = [0] * len(PRICE_BUCKETS)
    for item in catalog_items(seller, island):
        price = item.get("price_mvr")
        if not isinstance(price, (int, float)):
            continue
        for index, (low, high, _label) in enumerate(PRICE_BUCKETS):
            if price >= low and (high is None or price < high):
                counts[index] += 1
                break
    return [{"label": label, "min": low, "max": high, "count": counts[index]}
            for index, (low, high, label) in enumerate(PRICE_BUCKETS)]


def _price_param(qs: dict, name: str) -> float | None:
    raw = qs.get(name, [None])[0]
    if raw in (None, "", "null"):
        return None
    value = float(raw)
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be a non-negative number")
    return value


def catalog_filters() -> dict:
    """All catalog facets in one round trip."""
    return {"sellers": catalog_sellers(), "islands": catalog_islands(),
            "price_histogram": price_histogram()}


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


def _sse_frame(envelope: dict, score: float, seq: int | None = None) -> str:
    body = json.dumps(
        {
            "id": envelope.get("event_id") or envelope.get("id"),
            "seq": seq,
            "topic": envelope.get("topic"),
            "event_type": envelope.get("event_type"),
            "version": envelope.get("version", event_log.ENVELOPE_VERSION),
            "correlation_id": envelope.get("correlation_id"),
            "score": score,
            "payload": envelope.get("payload", {}),
            "observed_at": envelope.get("occurred_at") or envelope.get("observed_at"),
        },
        ensure_ascii=False,
    )
    prefix = f"id: {seq}\n" if seq is not None else ""
    return f"{prefix}data: {body}\n\n"


class WazanHandler(BaseHTTPRequestHandler):
    db_path: Path = DEFAULT_DB
    tracking_db_path: Path = DEFAULT_TRACKING_DB

    def _send_json(self, code: int, payload: object) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, x-stream-token, Last-Event-ID, x-correlation-id")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)

        if parsed.path == "/health":
            self._send_json(200, {"ok": True})
            return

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

        if parsed.path == "/api/observability":
            tconn = _open_tracking_db(self.tracking_db_path)
            try:
                obs = event_log.get_observability(tconn)
            finally:
                tconn.close()
            obs["ring_seq"] = RING.sequence
            self._send_json(200, obs)
            return

        if parsed.path == "/api/dlq":
            include_resolved = qs.get("all", ["0"])[0] == "1"
            tconn = _open_tracking_db(self.tracking_db_path)
            try:
                items = event_log.list_dlq(tconn, include_resolved=include_resolved)
            finally:
                tconn.close()
            self._send_json(200, {"count": len(items), "items": items})
            return

        if parsed.path == "/api/offers":
            q = qs.get("q", [""])[0]
            limit = min(100, max(1, int(qs.get("limit", ["20"])[0])))
            stats, offers = query_aggregator_offers(self.db_path, search=q, limit=limit)
            self._send_json(200, {"stats": stats, "offers": offers})
            return

        if parsed.path == "/api/search":
            q = qs.get("q", [""])[0]
            island = qs.get("island", [None])[0]
            max_mvr_raw = qs.get("max_mvr", [None])[0]
            max_mvr = float(max_mvr_raw) if max_mvr_raw not in (None, "", "null") else None
            limit = min(100, max(1, int(qs.get("limit", ["20"])[0])))
            conn = agg_store.connect(self.db_path)
            try:
                res = agg_store.unified_search(
                    conn, q, island=island, max_mvr=max_mvr, limit=limit
                )
            finally:
                conn.close()
            self._send_json(200, res)
            return

        if parsed.path == "/api/catalog/sellers":
            sellers = catalog_sellers()
            self._send_json(200, {"count": len(sellers), "sellers": sellers})
            return

        if parsed.path == "/api/catalog/islands":
            islands = catalog_islands()
            self._send_json(200, {"count": len(islands), "islands": islands})
            return

        if parsed.path == "/api/catalog/filters":
            self._send_json(200, catalog_filters())
            return

        if parsed.path == "/api/catalog":
            seller = qs.get("seller", [None])[0]
            island = qs.get("island", [None])[0]
            cursor = qs.get("cursor", [None])[0]
            try:
                limit = min(200, max(1, int(qs.get("limit", ["50"])[0])))
                offset = max(0, int(qs.get("offset", ["0"])[0]))
                min_price = _price_param(qs, "min_price")
                max_price = _price_param(qs, "max_price")
                if cursor:
                    _decode_cursor(cursor)
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            if min_price is not None and max_price is not None and min_price > max_price:
                self._send_json(400, {"error": "min_price must be <= max_price"})
                return
            self._send_json(200, catalog_page(
                limit=limit, offset=offset, seller=seller, island=island,
                min_price=min_price, max_price=max_price, cursor=cursor))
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

            subscriber_filters = _parse_filters(qs)
            last_id_raw = self.headers.get("Last-Event-ID") or qs.get("after_seq", ["0"])[0]
            try:
                after_seq = max(0, int(last_id_raw or "0"))
            except ValueError:
                after_seq = 0

            try:
                send(": connected\n\n")
                # Replay durable events from SQLite since Last-Event-ID.
                tconn = _open_tracking_db(self.tracking_db_path)
                try:
                    replayed = event_log.replay_events(tconn, after_seq=after_seq, limit=50)
                finally:
                    tconn.close()

                for ev_row in replayed:
                    if not _intent_matches_filters(ev_row, subscriber_filters):
                        continue
                    se = _envelope_to_stream_event(ev_row)
                    send(_sse_frame(ev_row, se.resonance_score, seq=ev_row["seq"]))

                # Cold-start backfill from aggregator if no durable events were replayed.
                if after_seq == 0 and not replayed and self.db_path.exists():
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
                                "event_id": ev.event_id,
                                "topic": "maldiv.products.offers",
                                "event_type": "offer.snapshot",
                                "payload": ev.payload,
                                "occurred_at": ev.observed_at,
                            },
                            ev.resonance_score,
                        ))
                        time.sleep(0.05)
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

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

        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            length = 0
        if length > MAX_BODY_BYTES:
            # Discard a bounded prefix so well-behaved clients finish sending
            # and can read the 413 instead of a reset connection.
            remaining = min(length, MAX_BODY_BYTES * 8)
            while remaining > 0:
                chunk = self.rfile.read(min(65536, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
            self._send_json(413, {"error": "payload_too_large"})
            return
        if parsed.path in OPERATOR_PATHS and not _operator_authorized(self.headers):
            self._send_json(401, {"error": "unauthorized"})
            return
        raw = self.rfile.read(length) if length else b""

        if parsed.path == "/api/outbox/drain":
            tconn = _open_tracking_db(self.tracking_db_path)
            try:
                summary = event_log.drain_webhook_outbox(tconn)
            finally:
                tconn.close()
            self._send_json(200, {"ok": True, **summary})
            return

        if parsed.path == "/api/projections/rebuild":
            tconn = _open_tracking_db(self.tracking_db_path)
            aconn = agg_store.connect(self.db_path)
            try:
                agg_store.init_db(aconn)
                summary = event_log.rebuild_aggregator_projection(tconn, aconn)
            finally:
                aconn.close()
                tconn.close()
            self._send_json(200, {"ok": True, **summary})
            return

        if parsed.path == "/api/sellers/submit":
            ctype = (self.headers.get("Content-Type") or "").lower()
            conn = agg_store.connect(self.db_path)
            try:
                if "text/csv" in ctype:
                    summary = feed_ingest.ingest_csv_text(conn, raw.decode("utf-8", errors="replace"))
                else:
                    try:
                        body = json.loads(raw.decode("utf-8")) if raw else {}
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        self._send_json(400, {"error": "invalid_json"})
                        return
                    if isinstance(body, dict) and isinstance(body.get("csv"), str):
                        summary = feed_ingest.ingest_csv_text(conn, body["csv"])
                    elif isinstance(body, dict) and isinstance(body.get("items"), list):
                        summary = feed_ingest.ingest_seller_items(conn, body["items"])
                    elif isinstance(body, dict) and (body.get("title") or body.get("name")):
                        summary = feed_ingest.ingest_seller_items(conn, [body])
                    elif isinstance(body, list):
                        summary = feed_ingest.ingest_seller_items(conn, body)
                    else:
                        self._send_json(400, {"error": "expected item, items[], csv, or text/csv"})
                        return
            finally:
                conn.close()

            if summary["ingested"] == 0 and summary["errors"]:
                self._send_json(400, {"accepted": False, **summary})
                return

            corr_id = self.headers.get("x-correlation-id")
            envelope = {
                "topic": "maldiv.sellers.submissions",
                "event_type": "seller.submitted",
                "version": event_log.ENVELOPE_VERSION,
                "event_id": f"sub_{int(time.time() * 1000)}",
                "correlation_id": corr_id,
                "payload": {
                    "ingested": summary["ingested"],
                    "goods": summary["goods"],
                    "services": summary["services"],
                },
                "occurred_at": utc_now_iso(),
            }
            tconn = _open_tracking_db(self.tracking_db_path)
            try:
                logged = event_log.append_event(tconn, envelope)
            finally:
                tconn.close()
            _append_jsonl(envelope["topic"], logged["envelope"])
            ev = _envelope_to_stream_event(logged["envelope"])
            RING.push(ev)
            _sse_broadcast(
                _sse_frame(logged["envelope"], ev.resonance_score, seq=logged["seq"]),
                intent=logged["envelope"],
            )
            self._send_json(200, {"accepted": True, "seq": logged["seq"], **summary})
            return

        if parsed.path != "/api/streams/ingest":
            self._send_json(404, {"error": "Not found"})
            return

        try:
            raw_env = json.loads(raw.decode("utf-8")) if raw else {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_json(400, {"error": "invalid_json"})
            return

        if isinstance(raw_env, dict) and self.headers.get("x-correlation-id"):
            raw_env.setdefault("correlation_id", self.headers.get("x-correlation-id"))

        try:
            normalized = event_log.validate_envelope(raw_env)
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})
            return

        try:
            tconn = _open_tracking_db(self.tracking_db_path)
            try:
                logged = event_log.append_event(tconn, normalized)
            finally:
                tconn.close()
            sink_path = _append_jsonl(normalized["topic"], logged["envelope"])
            ev = _envelope_to_stream_event(logged["envelope"])
            RING.push(ev)
            if not logged["duplicate"]:
                _sse_broadcast(
                    _sse_frame(logged["envelope"], ev.resonance_score, seq=logged["seq"]),
                    intent=logged["envelope"],
                )
        except Exception as exc:  # noqa: BLE001
            self._send_json(502, {"error": f"ingest_failed: {exc}"})
            return

        self._send_json(
            200,
            {
                "accepted": True,
                "seq": logged["seq"],
                "duplicate": logged["duplicate"],
                "event_id": normalized["event_id"],
                "topic": normalized["topic"],
                "correlation_id": logged["envelope"]["correlation_id"],
                "sink": str(sink_path),
            },
        )


def _outbox_relay_loop(tracking_db_path: Path, stop_event: threading.Event) -> None:
    """Zero-cost background relay draining webhook_outbox into events + SSE."""
    while not stop_event.wait(1.0):
        try:
            tconn = _open_tracking_db(tracking_db_path)
            try:
                event_log.drain_webhook_outbox(tconn)
            finally:
                tconn.close()
        except Exception:  # noqa: BLE001
            pass


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8790")))
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--tracking-db", default=str(DEFAULT_TRACKING_DB))
    args = ap.parse_args()

    WazanHandler.db_path = Path(args.db)
    WazanHandler.tracking_db_path = Path(args.tracking_db)

    if not (os.environ.get(ADMIN_TOKEN_ENV) or "").strip():
        print(f"warning: {ADMIN_TOKEN_ENV} is unset — operator endpoints "
              "(/api/outbox/drain, /api/projections/rebuild) are disabled (401)",
              file=sys.stderr, flush=True)

    bootstrap = agg_store.connect(WazanHandler.db_path)
    try:
        agg_store.init_db(bootstrap)
    finally:
        bootstrap.close()

    tboot = _open_tracking_db(WazanHandler.tracking_db_path)
    tboot.close()

    stop_event = threading.Event()
    relay_thread = threading.Thread(
        target=_outbox_relay_loop,
        args=(WazanHandler.tracking_db_path, stop_event),
        daemon=True,
    )
    relay_thread.start()

    server = ThreadingHTTPServer((args.host, args.port), WazanHandler)
    print(f"Zero Wazan stream server listening on http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    finally:
        stop_event.set()


if __name__ == "__main__":
    main()
