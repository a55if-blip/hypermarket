# Feature Specification: Zero-Cost JSONL/SSE Broker (Vessel Layer)

**Feature Branch**: `005-zero-cost-jsonl-sse-broker`
**Created**: 2026-12-06
**Status**: Approved — Ready for Implementation
**Root**: `/Users/asifm/Documents/Craft Anything/ibay-com-mv`

## Intent & Why

Traditional event pipelines tax small, high-velocity platforms with heavy infrastructure — managed Kafka clusters, ZooKeeper/KRaft brokers, JVM memory floors, and per-GB cloud egress fees — before a single customer lead is converted. The **Zero-Wazan (Zero Weight) / Zero-Daraja (Zero Rank)** strategy eliminates that entire infrastructure layer.

The **Vessel Layer** is a weightless, lock-free JSONL + SSE micro-broker built on pure Python stdlib (no external packages, no broker daemons, $0/month broker cost). Every `handyman.demand.signals` event is durably appended to topic-partitioned JSONL files while simultaneously fanning out in memory through `ZeroWazanRingBuffer` over Server-Sent Events — giving real-time push semantics with sub-millisecond overhead and bounded RAM.

The companion **Breath Layer** (embedded SQLite backbone, single Rust binary, lives on the Handyman platform at `https://35.198.217.70.sslip.io`) already persists incoming signals into an embedded `event_log` with per-key ordering, committed consumer offsets, dead-letter recovery, and a live `GET /api/leads/stream` SSE feed. This spec covers only the **Vessel Layer** edge broker and the producer that forwards into it (local or to the live Handyman platform).

## Scope & Business Model

- **Zero-cost operation**: pure stdlib Python (`http.server`, `urllib`, `json`), no `kafka-python`, no `aiohttp`, no broker process, no JVM, no per-GB egress.
- **Edge Vessel**: `stream_server.py` exposes `POST /api/streams/ingest` (append to JSONL topic sink + fanout to SSE subscribers) and `GET /api/stream` (existing SSE feed, now fed by ingest).
- **Producer**: `unified_kafka_router.py` exposes `forward_demand_signal(signal_dict, target_url=None, token=None)` posting `handyman.demand.signals` envelopes to either the local `POST /api/streams/ingest` or the live Handyman platform.
- **Ambient friction transmutation**: household breakdown signals are absorbed from the edge JSONL/SSE ring into scored, contactable owner leads (`contact_name`, `contact_phone`, `contact_email`, `client_ip`, `willing_to_pay_mvr`) — turning zero-cost local telemetry into immediate dispatch revenue. Lead scoring itself is out of scope for this spec.

## What Already Exists (Do Not Re-Specify)

- `ZeroWazanRingBuffer` — single-producer/multi-reader bounded ring buffer (zero mutex locks), capacity 256, `push`/`snapshot`/`sequence` (`zero-wazan-kernel/kernel.py`).
- `StreamEvent` dataclass with `event_id`, `chapter`, `source`, `payload`, `intensity`, `variation`, `validity`, `observed_at`, and `resonance_score` (`zero-wazan-kernel/kernel.py`).
- `stream_server.py` — zero-dependency `http.server` + SSE micro-server with `GET /api/topology`, `GET /api/offers`, `GET /api/quote`, `GET /api/stream` (pushes `StreamEvent`s from aggregator offers into `RING` and SSE clients) (`zero-wazan-kernel/stream_server.py`).
- `unified_kafka_router.py` — non-destructive Kafka topic allocator with `CONTAINER_TOPIC_REGISTRY`, `emit_jsonl(out_dir, topic, records)` (writes topic-partitioned JSONL files), `utc_now_iso()`, read-only SQLite correlation (`zero-wazan-kernel/unified_kafka_router.py`).
- Tests: `unittest`-based suites in `zero-wazan-kernel/test_unified_kafka_router.py` and `test_zero_wazan.py`.

## Functional Requirements

| ID | Requirement | Rationale |
|---|---|---|
| **FR-001** | Every ingested event carries an envelope: `topic`, `event_id`, `payload`, `observed_at` (ISO-8601 UTC). `handyman.demand.signals` is a valid topic. | Uniform envelope lets the Breath Layer and SSE consumers route without topic-specific parsing. |
| **FR-002** | `POST /api/streams/ingest` appends each accepted event to a topic-partitioned JSONL file under `zero-wazan-kernel/out/kafka_topics/<topic>_<sanitized>.jsonl` (one JSON object per line, UTF-8, append-only). | Durable, broker-free log; mirrors `emit_jsonl` semantics but as a streaming append sink. |
| **FR-003** | Every accepted event is pushed into `ZeroWazanRingBuffer` (as a `StreamEvent`) and broadcast to all connected SSE clients at `GET /api/stream` as `data: <json>\n\n`. | Real-time push semantics with sub-millisecond overhead, bounded RAM. |
| **FR-004** | `forward_demand_signal(signal_dict, target_url=None, token=None)` posts a `handyman.demand.signals` envelope via stdlib `urllib` to `target_url` (default `http://127.0.0.1:8790/api/streams/ingest`), sending optional `x-stream-token` header when `token` is provided. | Stdlib-only producer; no external HTTP client dependency. |
| **FR-005** | `forward_demand_signal` can target the live Handyman platform `https://35.198.217.70.sslip.io/api/streams/ingest` with `x-stream-token`. | Forward into the Breath Layer when the edge broker is not the sink. |
| **FR-006** | `POST /api/streams/ingest` returns `200` with the accepted `event_id` on success; `400` on a malformed or incomplete envelope; `502` on downstream/serialization failure. | Clear contract for producers; no silent drops. |
| **FR-007** | The ring buffer is bounded (default capacity 256), lock-free, single-producer/multi-reader; overflow drops oldest events; SSE snapshot is ordered by `resonance_score` descending. | Bounded RAM, no unbounded growth, zero mutex locks. |
| **FR-008** | All JSONL writes are append-only, one JSON object per line, UTF-8; no in-place edits or truncation of existing lines. | Durable, replayable log suitable for downstream Breath Layer consumption. |

## Non-Goals

- No Kafka / ZooKeeper / KRaft broker, no JVM, no per-GB cloud egress.
- No external Python packages (stdlib only).
- No cross-machine replication or durable consensus (single-node bounded ring buffer).
- Lead scoring, contact dispatch, or revenue logic (those live in the Breath Layer / Handyman platform).

## Enumerated Acceptance Scenarios

| ID | Scenario | Expected |
|---|---|---|
| **A1** | `POST /api/streams/ingest` with a valid `handyman.demand.signals` envelope | `200`, returns `event_id`; event appears in topic JSONL file and is pushed to SSE `/api/stream` subscribers |
| **A2** | `POST /api/streams/ingest` with malformed JSON body | `400`, no JSONL append, no SSE push |
| **A3** | `POST /api/streams/ingest` with envelope missing `topic` | `400`, rejected at ingest gate |
| **A4** | `forward_demand_signal({...}, target_url=http://127.0.0.1:8790/api/streams/ingest)` | Posts envelope locally; returns accepted response from local ingest |
| **A5** | `forward_demand_signal({...}, target_url=https://35.198.217.70.sslip.io/api/streams/ingest, token=<tok>)` | Posts envelope to Handyman platform with `x-stream-token` header |
| **A6** | `GET /api/stream` SSE client while events are ingested | Receives `data: <json>\n\n` frames for each ingested event in real time |
| **A7** | Ring buffer at capacity; additional events pushed | Oldest events dropped; RAM bounded at capacity; no exception |
| **A8** | Multiple sequential `POST /api/streams/ingest` to the same topic | JSONL file grows by one line per event; all lines valid JSON; append-only |

## Pre-Live Gates

- Local `stream_server.py` must be running on `127.0.0.1:8790` (default) for `forward_demand_signal` default target to succeed; caller must pass an explicit `target_url` otherwise.
- Forwarding to the live Handyman platform (`35.198.217.70.sslip.io`) requires a valid `x-stream-token`; token provisioning is outside this spec.
- JSONL sink dir `zero-wazan-kernel/out/kafka_topics/` must be writable.
