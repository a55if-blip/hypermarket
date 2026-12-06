# Feature Specification: Unified Buyer-Seller Hub (Goods + Services)

**Feature Branch**: `006-unified-buyer-seller-hub`
**Created**: 2026-12-06
**Status**: Approved — Ready for Phase 1 Implementation
**Root**: `/Users/asifm/Documents/Craft Anything/ibay-com-mv`

## Intent & Why

The Mal.Div ecosystem currently has two halves that do not yet talk to each other:

- **Goods supply** (`aggregator/`): 597 product listings across ~20 Maldivian sellers, with canonical product-signature price comparison answering *"who sells this, at what price?"*
- **Services & live demand** (Handyman / `https://35.198.217.70.sslip.io`): 70 services across 16 scopes, 1-step mobile/email booking, Live Bot + WhatsApp (+9607770960), and the Zero-Cost SQLite/JSONL/SSE broker (`handyman.demand.signals` + `GET /api/leads/stream`).

Connecting both goods and services in one place turns every buyer need into an instant two-sided match. A buyer enters **one** request — e.g. *"Split AC leaking in Hithadhoo, budget MVR 550"* or *"Need a new 12,000 BTU AC + installation in Hulhumalé, call 7781234"* — using only a mobile number or email address (no long registration form). The Zero-Cost broker routes the signal simultaneously to:

1. **Goods Matcher** (`aggregator/`): matches canonical product signatures (brand + model + category) and shows *"X sellers have this item; MVR A – MVR B"*
2. **Service Matcher** (Handyman): matches the exact service scope (AC & HVAC, Plumbing, Electrical, …), quotes MVR rates, streams a scored lead to the provider/supervisor via `GET /api/leads/stream`
3. **Bundle Mode**: lets a customer buy an appliance/part from a Maldivian seller and book a technician to install or repair it in the same flow

Matching sellers and providers receive the live lead immediately via Zero-Cost SSE (`GET /api/stream`, `GET /api/leads/stream`), filtered by category/scope, island/atoll, and MVR budget, and respond through Web Live Chat or WhatsApp.

## Scope & Business Model

- **One unified buyer intent model**: `intent_kind` ∈ `{good, service, bundle}`, captured in a single 1-step mobile/email form.
- **Zero-Cost broker as the routing spine**: `POST /api/streams/ingest` (already built, spec 005) accepts buyer-intent envelopes; the broker fans them out to matchers and SSE subscribers.
- **Goods matching**: reuse `aggregator/` product signatures (brand + model tokens, never fabricating price or seller) for price-range comparison across sellers.
- **Service matching**: reuse Handyman service taxonomy/scopes for provider matching and MVR rate quotes.
- **Bundle Mode**: goods offer + service booking in one intent, with the service matcher linking to the matched good.
- **Real-time SSE alerts**: sellers/providers subscribe to the Zero-Cost SSE stream filtered by category/scope, island/atoll, and MVR budget; receive live leads immediately.
- **Lawful inventory only**: seller-submitted CSV/JSON feeds and feeds from repos we control. No scraping of login-walled social platforms (FB, IG, TikTok, X, Google Maps) — per ToS safety policy.
- **Revenue path**: matched leads become contactable owner/buyer pairs; the platform facilitates connection, not payment (checkout remains a concept demo, no funds taken).

## What Already Exists (Do Not Re-Specify)

- `aggregator/` schema: `sellers`, `products`, `offers`, `price_snapshots` — canonical product signature, price_status (`listed`/`not_listed`), seller status (`known`/`not_stated`), island, MVR pricing (`zero-wazan-kernel/../aggregator/schema.sql`).
- `aggregator/store.py`: `upsert_offer`, `upsert_product`, `upsert_seller`, `offers_for_product`, `price_spread`, `stats`, `search_products`.
- `aggregator/normalize.py`: `signature(title)` → (brand, signature); `strip_noise`; `price_status`; `seller_status`.
- `zero-wazan-kernel/stream_server.py`: `POST /api/streams/ingest`, `GET /api/stream`, `ZeroWazanRingBuffer`, `StreamEvent`, `_append_jsonl`, SSE broadcast (`specs/005-zero-cost-jsonl-sse-broker`).
- `zero-wazan-kernel/unified_kafka_router.py`: `forward_demand_signal(signal_dict, target_url=None, token=None)` stdlib-only producer (`specs/005`).
- Handyman platform (`35.198.217.70.sslip.io`): services taxonomy/scopes, `GET /api/leads/stream` SSE feed, 1-step mobile/email booking, Live Bot + WhatsApp.
- `PRODUCT.md`: Mal.Div brand commitments — truthful data, MVR currency, no fabricated seller/island/price, static site, no payment taken.

## Functional Requirements

| ID | Requirement | Rationale |
|---|---|---|
| **FR-001** | One buyer-intent envelope: `intent_kind` ∈ `{good, service, bundle}`, `contact` (mobile or email), `island`/`atoll`, `budget_mvr` (optional), `query` (free text), `payload`, `observed_at` (ISO-8601 UTC). | Single entry point for any buyer need, minimal registration friction. |
| **FR-002** | `POST /api/streams/ingest` accepts buyer-intent envelopes and appends them to a topic-partitioned JSONL sink under `zero-wazan-kernel/out/kafka_topics/<topic>.jsonl` (one JSON object per line, append-only). | Durable broker-free log, consistent with spec 005 sink semantics. |
| **FR-003** | Goods Matcher: given a `good` or `bundle` intent, derives a product signature from `query` using `aggregator/normalize.py` and returns matching `offers_for_product` with price range (min–max MVR), seller count, and per-seller price list. | Price-comparison core already present in `aggregator/`; no new matching algorithm needed. |
| **FR-004** | Service Matcher: given a `service` or `bundle` intent, matches `query` to a Handyman service scope/taxonomy, returns matching providers with MVR rate quotes, filtered by island/atoll and budget. | Turns buyer service needs into scored leads for providers. |
| **FR-005** | Bundle Mode: for `intent_kind == "bundle"`, runs Goods Matcher and Service Matcher together and returns a combined result (good offers + install/repair service booking link). | One flow for "buy appliance + book technician". |
| **FR-006** | Every accepted intent is pushed into `ZeroWazanRingBuffer` and broadcast to SSE subscribers at `GET /api/stream` (goods) and `GET /api/leads/stream` (services) as `data: <json>\n\n`, filtered by category/scope, island/atoll, and MVR budget. | Real-time push to sellers/providers; no polling, broker-free, bounded RAM. |
| **FR-007** | Seller/provider subscription: SSE clients declare filters (category/scope, island/atoll, min/max MVR budget); only matching intents are broadcast to each subscriber. | Sellers see only relevant leads; reduces noise. |
| **FR-008** | `forward_demand_signal(signal_dict, target_url=None, token=None)` posts buyer-intent envelopes to the local broker or the Handyman platform, stdlib `urllib` only. | Reuse spec 005 producer; no external HTTP client. |
| **FR-009** | Seller-submitted CSV/JSON feed ingestion: a bounded importer normalizes seller feeds into `aggregator/` schema (product signature, price_status, seller status, island, MVR) without scraping. | Lawful, self-updating inventory; ToS-safe. |
| **FR-010** | Unified storefront query: one search bar + island filter returns Buy It (goods) side-by-side with Fix / Install It (services) for the same query. | Single place for goods + services. |
| **FR-011** | No fabricated data: price `not_listed` is preserved as `null`; seller `not_stated` is shown as such; no invented island, price, or seller identity. | Truth-over-decoration brand commitment (`PRODUCT.md`). |

## Non-Goals

- No scraping of Facebook Marketplace, Instagram, TikTok, Twitter/X, or Google Maps (login-walled, ToS-prohibited).
- No payment/checkout (concept demo only; no funds taken).
- No long buyer registration (1-step mobile/email only).
- No cross-machine replication or durable consensus (single-node bounded ring buffer).
- No handyman platform changes — the Handyman service taxonomy and `GET /api/leads/stream` are consumed, not modified.

## Enumerated Acceptance Scenarios

| ID | Scenario | Expected |
|---|---|---|
| **A1** | Buyer posts `good` intent: `"12,000 BTU AC"`, island `Hulhumalé`, budget `6000` via `POST /api/streams/ingest` | `200`, event_id returned; JSONL appended; Goods Matcher returns sellers + price range MVR A–MVR B |
| **A2** | Buyer posts `service` intent: `"split AC leaking"`, island `Hithadhoo`, budget `550` | Service Matcher returns AC & HVAC providers with MVR quotes, filtered to Hithadhoo + budget |
| **A3** | Buyer posts `bundle` intent: `"new AC + installation"` | Combined result: goods offers + install/repair service booking link in one response |
| **A4** | SSE subscriber filtered to category `electronics`, island `Hulhumalé`, max MVR `10000` | Receives only intents matching those filters; no unrelated leads |
| **A5** | `forward_demand_signal` to local broker with `token` | Posts envelope with `x-stream-token` header; `accepted: true` when local broker running |
| **A6** | Seller submits CSV feed with product title, price, seller, island | Feed normalized into `aggregator/` schema; product signature derived; no scraping invoked |
| **A7** | Unified storefront query `"AC"` + island filter | Returns goods offers side-by-side with AC & HVAC service providers |
| **A8** | Offer with `price_status = not_listed` | Preserved as `null`/unknown; not guessed or filled |
| **A9** | Seller with `seller_status = not_stated` | Shown as "not stated"; no fabricated seller identity |

## Pre-Live Gates

- Local `stream_server.py` running on `127.0.0.1:8790` (default) for `forward_demand_signal` default target.
- `aggregator/aggregator.db` present and seeded (via `aggregator/build.py`) for Goods Matcher to return results.
- Handyman service taxonomy/scopes available for Service Matcher (consumed from `35.198.217.70.sslip.io`; no writes).
- JSONL sink dir `zero-wazan-kernel/out/kafka_topics/` writable.
- ToS compliance confirmed: no login-walled social-platform scraping; inventory from repos we control + seller-submitted feeds only.
