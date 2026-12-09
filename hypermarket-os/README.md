# Hypermarket OS — one umbrella for marketplace + cargo + custody + routes

Research conclusion, tested in code: the world's winning hypermarket systems are not shops,
they are **operating systems for physical flow** — marketplace demand, warehousing, fleet,
cold chain and data under one ledger. This module is that umbrella for Mal.Div, built on the
repo's verified layers (`app/` marketplace · `cargo-exchange/` negotiation+broker · `tracking/`
NFC custody · `logistics-network/` route graph · registries/compliance).

```bash
python3 test_hyper.py   # 6 tests
python3 api.py          # http://127.0.0.1:8104 — POST /events, POST /analyze, GET /health, /proposals
```

## 1. How the worldwide systems use these facilities (fetched 2026-12-09)

| System | Umbrella pattern observed | Facility lesson |
|---|---|---|
| **Walmart** | Hub-and-spoke DC network since 1970; cross-docking (inbound→outbound without storage); private fleet ~12,000 drivers with telematics tablets; continuous OR optimisation of network/inventory | Structure follows flow: DCs placed by demand geometry, freight is telemetry-managed, inventory minimised by crossing flows |
| **Carrefour** | Dual network: 3,700+ e-commerce-enabled stores + 45 fulfilment centres; hybrid stores (hypermarket doubling as e-commerce hub); food e-commerce hubs; logistics partner contracts for express | Stores *are* warehouses; one stock pool serves shelf, click-&-collect and delivery |
| **Tesco** | Clubcard-scale demand data (tens of millions of baskets weekly) feeding assortment/forecast; depot stock analytics (reported £100m/yr supply-chain savings); promotion-aware replenishment | Demand data is the steering wheel; stock capital is the enemy you manage down |
| **WMS/TMS vendors** (Mantis, grocery WMS literature) | Integrated warehouse + transport management; perishables run "a different clock" — FEFO, temperature zones, catch-weight, wave planning | For food, time/temperature is a first-class dimension, not a note field |
| **Metro / warehouse-club wholesale** | Cash-and-carry + B2B lanes beside retail; own logistics to independent retailers | Wholesale lane monetises the same shed twice |

Common skeleton: **one item master, one order ledger, cross-dock flows, fleet/3PL capacity
booked like inventory, demand-signal-driven replenishment, scan-verified custody.** That's the
skeleton implemented below, scaled to atolls instead of continents.

## 2. The umbrella architecture (what exists now)

```
Mal.Div listings/orders ─┐
cargo-exchange quotes ───┼─► canonical events (append-only, idempotent)
tracking NFC scans ──────┤      │  counters materialised on ingest (speed)
logistics legs ──────────┘      ▼
                    analyze() ──► structure proposals ──► human approve (Al-Wakil) ──► ACTIVE
                    health()  ──► reliability report (dedupe, backlog, freshness)
```

- **Ingest (chaos-tolerant):** any facility emits canonical events with `client_event_id`.
  Retries/offline resends are absorbed (`INSERT OR IGNORE` + duplicate report) — the same rule
  `tracking/` uses at sea. Unknown types are rejected, never silently stored.
- **Measure (speed):** per-island demand/supply, category signals and cargo lanes are
  materialised counters updated on ingest — dashboards/analysis never rescan the ledger.
- **Structuring (self-building):** sustained signals become proposals — `PROMOTE_PICKUP_POINT`,
  `OPEN_MICRO_HUB`, `CONSOLIDATION_ROUTE` (a lane that earns a scheduled sailing),
  `REPLENISH_CATEGORY`. Analysis is deterministic and idempotent (re-running creates nothing new).
- **Evolution with a human hand:** `PROPOSED → APPROVED → ACTIVE` only. The system *develops the
  structure* from demand evidence; money, vessels and hires still require a named approver.
  Every decision lands back in the same ledger (`proposal_approved/activated`).

## 3. 99× better — tools, features, functions (× speed/reliability/self-evolution)

Each facility carries its 99 narration triple (Customer / Owner / Supplier) in `engine.py`:

| Facility (world-class pattern → ours) | Tool / feature / function | 99 guide (L1·L2·L3) | Speed | Reliability |
|---|---|---|---|---|
| Marketplace (Carrefour single stock pool) | Listings = live inventory feeding orders | Ar-Rahman · Al-Malik · Al-Muqsit | counters, no rescans | append-only events |
| Cargo exchange (SHIPNEXT/Flexport) | Versioned quotes, photo-pinned approval, broker tasks | Al-Hafiz · Al-Qayyum · Ar-Razzaq | live price versions | REPRICE_REQUIRED guard |
| Custody (project44 pattern, NFC-honest) | Scan chain PICKED_UP→DELIVERED | Ash-Shahid · Al-Muhsi · Al-Khabir | offline queue, dedupe | custody you cannot edit |
| Route graph (Walmart hub-spoke) | Island graph + planner interface | Al-Hadi · Ar-Rashid · Al-Jami | horizon-bounded search | inferred ≠ scheduled, labelled |
| Structure engine (Tesco demand steering) | analyze() → hubs/pickup/routes/replenish | An-Nafi · Al-Badi · Al-Baith | deterministic, idempotent | human-approved activation only |
| Compliance (grocery WMS/MFDA) | Permit checkpoints by goods nature | As-Salam · Al-Hasib · Al-Mani | derived at view-time | authority tables, versioned sources |
| Pricing (SeaRates pattern) | Versioned operator prices, chargeable weight | Al-Adl · Al-Muqsit · Al-Wajid | validity windows | approval pins version |
| Data ledger (Walmart OR backbone) | One canonical event log for everything | Al-Batin · Al-Muhsi · As-Sabur | indexed counters | idempotent ingest contract |

"Chaotic market → structured" is literal here: listings, haggling, ferry chatter and scans are
chaos; the ledger + counters + proposals are the structure that *grows itself* toward demand —
a pickup point appears where orders already are, a consolidation route appears where cargo
already flows, replenishment appears where categories strain. The 99× claim is bounded and
honest: 99× *structure per unit of chaos*, measured by proposal precision (approved/active),
not a promise of infinite scale.

## 4. Verified

- `test_hyper.py` 6/6: idempotent ingest, validation, pickup→hub thresholds, lane routes,
  approval-gated lifecycle, counter speed surface, 99 triples on every facility.
- HTTP smoke: 25 events ingested, 1 duplicate absorbed, `analyze` proposed
  `PROMOTE_PICKUP_POINT pickup:HITHADHOO` + `REPLENISH_CATEGORY electronics`, health correct.
- Existing layers untouched and still green (`logistics-network`, `tracking`, `cargo-exchange`).

## 5b. Layer-4 residuals — closed 2026-12-09

1. **Real emitters wired:** `adapters.py` — Mal.Div catalogue (420 products from `app/assets/data.js`, incl. price:null "Ask price" rows), cargo-exchange ledger (quotes→`cargo_quoted/price_updated`, bookings→`cargo_booked` with lane refs), tracking NFC scans (→ canonical `scan_*`, island/atoll from `locations`). All idempotent by source-row id (verified: reruns emit 0 new). Browser side: `app/assets/maldiv-emitter.js` hooked into the sell form in `app/index.html` (offline queue, `MalDivEmit` on submit — fulfils the form's existing "synced to the Zero-Wazan broker when reachable" promise; JS syntax checked with node).
2. **Nationwide graph integrated:** `logistics-network/data-nationwide/` (143 stops, 342 legs: 311 MTCC + 31 inferred) from the upstream Datathon repo; `adapters.plan_route()` tries central then nationwide. Malé↔Addu-style chains remain unlinked in source data — reported honestly, negotiated via cargo-exchange.
3. **FEFO cold-chain counters:** perishable events expiring ≤72h raise `fefo_risk:{island}:{category}`; `analyze()` proposes `FEFO_REVIEW`. Far-expiry stock does not raise risk (tested).
4. **Costed proposals:** demand proposals carry `estimated_value_mvr` (observed ledger order value — labelled as observed, never an invented operator quote; operator pricing still comes from cargo-exchange).
5. **Baseline-first forecasting:** `forecast.py` — naive / moving-average-4 / seasonal-naive-4 on weekly demand buckets, selected by held-out backtest MAE. No ML ships until something beats these baselines.

Tests: 11/11 (`test_hyper.py`) incl. real tracking.db + real data.js adapters and nationwide-route honesty.

## 5. Next evolutions (in order)

1. ~~Wire real emitters~~ ✅ done (§5b.1) — remaining: point the browser emitter at the deployed API URL.
2. ~~Nationwide legs graph~~ ✅ integrated (§5b.2) — remaining: link far-region chains via cargo-ferry timetable legs when a source publishes them.
3. ~~FEFO counters~~ ✅ done (§5b.3) — remaining: temperature-log field per scan.
4. ~~Costed proposals~~ ✅ done (§5b.4, observed-value costing) — remaining: attach live operator quotes at approval time.
5. ~~Forecast baseline~~ ✅ done (§5b.5) — ML only when it beats backtested MAE on real volume.

## 6. End-to-end order pipeline (buyer pays full → wholesaler → godown → transporter-officer → vessel)

Implemented in `e2e_order.py` (+ API routes on the same server). One order, one state machine,
every transition also emitted into the canonical ledger above:

`CREATED → PAID → WHOLESALER_CONFIRMED → GODOWN_PACKED → CLEARANCE_CLEARED → VESSEL_BOOKED → LOADED → IN_TRANSIT → DELIVERED → SETTLED`

- **Buyer initiates and pays the full end-to-end total up front** — goods value + transport estimate
  (from the transporter's *listed* price book) + godown handling + platform fee. Underpayment is
  rejected; COD cannot advance the pipeline (it settles only on delivery, so it cannot fund the chain).
- **Wholesaler** confirms stock reservation against the paid order.
- **Godown** packs to a *packaging grade*: the knowledge base (`GOODS_KNOWLEDGE`, 9 goods classes)
  defines grades A/B/C per class with delivery conditions (perishable: 2–8 °C, FEFO, grade C
  "NOT ACCEPTABLE"; fragile: shock labels; heavy machinery: lift plan; hazardous: permit-first).
  Photos required before movement.
- **Transporter = clearance/customs officer**: he must *present* every authority `compliance.py`
  derives (MFDA/Port Health/Customs/MIRA-status…) — incomplete clearance is refused, naming the missing.
- **Vessel/vehicle booking** guided by him: an operator quote above his listed estimate is refused
  ("reprice via cargo-exchange first") — no silent money changes, end to end.
- **Settlement on delivery** splits the held total exactly: wholesaler + transporter (booked price) +
  godown handling + platform fee, variance refunded to the buyer (asserted: parts + variance == tendered).
  Cancel before godown = full refund; after loading, exception queue only.

**Dynamic transporter dashboard:** a fields/arrays registry (15 fields incl. 6 array fields — zones,
islands served, goods classes, languages, packaging specialities, vehicle types — plus a validated
per-class price book). Creation rejects unknown fields, scalars where arrays belong, and unpriceable
goods classes. `build_dashboard(id, fields=[...])` returns a sectioned spec (JSON) for any subset;
`render_dashboard_html()` renders it standalone with the price book as a table.
API: `GET /dashboard/fields`, `POST /transporters`, `GET /transporters/{id}/dashboard?fields=a,b&format=html|json`,
plus `POST /e2e/orders` and `/e2e/orders/{id}/{pay,wholesaler,godown,clearance,book-vessel,custody,settle,cancel}`.
99 narration: *Al-Wakil* (officer as trustee of the buyer's prepaid total), *Al-Haqq* (goods truth at
packing), *Al-Hasib* (settlement reckoning), *Al-Muqsit* (fair split).

Verified: `test_e2e.py` 4/4 (full pipeline incl. hyper-ledger emission, grade/clearance/overprice guards,
cancel refunds), HTTP smoke (15-field registry, dashboard JSON+HTML, volumetric-correct order total),
hypermarket suite 11/11 after the vocabulary extension.
