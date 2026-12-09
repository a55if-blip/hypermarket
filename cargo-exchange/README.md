# Cargo Exchange — atoll-to-atoll cargo negotiation, booking & broker handoff

The layer that lets **wholesalers and retailers negotiate directly with vessels/vehicles**
(size, weight, nature of goods, packaging, cargo photo, live versioned price updates with
approval) and lets a **broker point cargo out of a warehouse and deliver it to a ship at any
jetty/port/customs point in the Maldives**. Built on the repo's verified transport substrate;
stdlib Python + sqlite, like `tracking/`.

```bash
python3 test_cargo.py     # 6 tests
python3 api.py            # http://127.0.0.1:8103  (endpoints in api.py docstring)
```

## 1. Verification of the pre-existing transport layers (2026-12-09)

| Layer | Status (observed) | Limits — read before promising anything |
|---|---|---|
| `logistics-network/` | ✅ 12 tests pass. 508 legs: 91 MTCC (official 2026 timetables) + 417 speedboat legs inferred from GPS aggregates; 35 stops, census 2022 | **Central region only** (AA/ADh/K/V/Greater Malé, ~241k people). No fares, no booking, no live positions — a timetable graph. No MTCC service Fridays. Inferred legs = "probably goes". Docs in its README are explicit and honest |
| `tracking/` | ✅ 12 tests pass. Append-only NFC custody chain (PICKED_UP→…→DELIVERED), SSE buyer timeline, offline scan queue, no-PII public page | Event tracking at handoffs, **not live GPS** (correct model at sea) |
| `courier-app/` | Static PWA (scan/queue UI) | UI only; custody truth lives in `tracking/` |
| **This module** | ✅ 6 tests pass + full HTTP smoke (cargo→quote→counter→approve→broker→LOADED) | No operator APIs exist yet — prices are operator-entered versions, booking completes via the public contact on file (§2). Indian-Ocean lanes are broker-managed records, not live feeds |

Interfacing: `route_candidates()` delegates to `logistics-network.plan()` (cached load, real
signature `plan(net,src,dst,day:int,minute:int)`); outside central coverage it returns an honest
`verified:false` marker — it never invents a sailing. Custody events reuse the `tracking/`
vocabulary so a broker's taps land in the same evidence chain. (Smoke found and fixed: sqlite
thread-sharing under the threaded server, `plan()` kwarg drift, version-unique constraint.)

## 2. Registered operators — who to contact to book space (public-listed, fetched 2026-12-09)

Full machine-readable registry: `data/operators.json`. Summary:

| Operator | Fleet / role | Public booking contact |
|---|---|---|
| **Raajje Logistics** | Landing craft **ALAKA 230 t**, **Naalu 450 t** (10 kn loaded); steel dhoni **FATHOLHU 250 t** with cargo crane; heavy vehicles rental | **+960 3333818** · STO Trade Centre, Orchid Magu, Malé · rlm.com.mv/contact-us |
| **LITUS Maldives** | Inter-atoll general cargo | **sales@litusmaldives.com** · **+960 797 9055** |
| **MTCC** | Scheduled cargo ferries (Malé–Villimalé + regional cargo timetables 2026) | Timetables mtcc.mv · booking portal stl.mtcc.mv |
| **MGH Island Transport** (est. 2005) | Resort-supply vessels (refrigerated), open-dock project vessels, consolidated inter-atoll cargo, speedboats | mgh.com.mv/contact-us (annual contracts) |
| **Maldives Ports Ltd (MPL)** | Port authority: cargo clearance, transshipment, perishable handling (MyPort) | **info@port.mv** · **+960 332-9339** |
| **Centurion PLC** | Global freight, customs brokerage, warehouse & distribution, perishable & project cargo | centurion.mv (divisions incl. customs brokerage) |

Indian-Ocean leg = MPL transshipment/customs + Centurion global freight + MTCC/MPL ports, broker-managed
until an operator onboards an API. No private fleet telemetry is used anywhere (repo boundary rule).

## 3. World top-10 structures → features ingested here

Freightos (rate intelligence) · SeaRates (price database) · SHIPNEXT (non-containerised auction) ·
Flexport (all-in guaranteed rates) · iContainers (instant AI pricing) · ShipHub (one form → competing quotes) ·
Loadsmart (carrier acceptance) · BlackBuck (ML road pricing) · Cargo.one (inventory booking) ·
sennder/Uber Freight (spot capacity + instant quotes) — via coaxsoft/CargoLinked comparisons, fetched 2026-12-09.

Ingested: **competing quotes from one cargo (ShipHub/Freightos)** · **versioned live price updates (SeaRates pattern)** ·
**non-containerised auction-style negotiation (SHIPNEXT)** — fitting dhonis, not containers ·
**volumetric chargeable weight (industry w/m rule)** · **approval pins price version (Flexport all-in honesty)** ·
**broker/3PL tasking + customs point (Centurion-shaped, localised)** · **custody-scan visibility (project44/FourKites pattern, NFC-honest for Maldives)**.
Deliberately not ingested: fabricated AIS/GPS ("live" only when a feed is authorised), ML pricing (no data volume yet — rule-based w/m first).

## 4. The flow (one cargo, end to end)

Wholesaler/retailer creates cargo: origin/dest island+atoll, goods class, nature, packaging,
weight + dims (chargeable = max(actual, volumetric)), handling (reefer/crane), declared value,
**photo refs**. Operators quote (price MVR, validity, conditions) → shipper counters → operator
pushes **live price updates as new versions** → shipper **approves one exact version + photo digest**
(no photo, no approval) → broker is assigned (warehouse rack → jetty → vessel → port/customs) and
scans custody in tracking vocabulary as the cargo moves. If an operator raises price after approval,
the booking flips to `REPRICE_REQUIRED` — money never drifts silently.

## 5. 99 Asmā' al-Ḥusnā narration guide (each transition is narrated in the ledger)

| Transition | Guiding Name | Narration |
|---|---|---|
| Cargo created | Al-Haqq (Truth) | what the cargo truly is — size, weight, nature, packaging, photo |
| Quote | Al-Adl (Justice) | an itemised price that can be contested |
| Counter | Al-Mujib (Answers) | negotiation is a conversation |
| Price update | Ash-Shahid (Witness) | timestamped, kept, never overwritten |
| Approval | Al-Wakil (Trustee) | one exact version is entrusted |
| Reprice guard | Al-Hasib (Reckoner) | intervenes before money silently changes |
| Broker tasked | Al-Jami (Gatherer) | warehouse, jetty, vessel, customs folded into one task |
| Handed to vessel | Al-Hafiz (Preserver) | custody passes intact, scanned |
| Delivered | Al-Muqit (Sustainer) | provision arrives at the receiving island |

Layer rule (from `wazan-super-agent.md`): L1 Customer gets clarity/safety, L2 Owner gets accounting
(`Al-Muhsi` counts every version), L3 Supplier/operator gets fairness (`Al-Adl`) and a witnessable
record of their own price moves. Layer 4 critic stays on duty: no live feed is claimed, no sailing
is promised outside the verified graph.

## 6. Known gaps (next builds, in order)

1. Nationwide legs graph (the 143-stop bundle is not in this repo) → Addu/north/south routes become plannable.
2. Operator onboarding: each operator gets an API key role to push their own quotes (replaces phone/email booking).
3. Photo upload endpoint (today: refs + digest; content stays with shipper).
4. Broker PWA hookup: `courier-app` scan flow posting into `/broker-tasks/{id}/events`.
5. Weather/sea-state advisory field per leg (ferry legs fail in monsoon swells — an ETA range, never a promise).

## 7. Official registries, live-map correlation & inspection checkpoints (added 2026-12-09)

Source audit: `data/registry_sources.json`. Principle: public/official only; login portals are
recorded as channels, never entered; confidential filings and personal records are out of scope.

**Vessel correlation (public CAM ship-station registry, `vessel_search.php?query=`):**
- *Naalu* → MMSI **455173880**, callsign 8QT8748, class C6573B-16-10-T — registry contact matches Raajje's published phone.
- *Alaka* → MMSI **455174670**, callsign 8QT8423 — ⚠️ several vessels share the name *Alaka* (different owners): **book by MMSI, never by name alone**.
- *FATHOLHU* → no CAM record found (3 spellings tried); no MMSI on file — its position is never fabricated.
- AIS: neither MMSI appears on the checked VoyageRadar Maldives list (~90 flagged vessels tracked) — status recorded in `operators.json` as registry-confirmed/AIS-absent-there. Your `logistics-network/ais.py` remains the join layer when an aggregator key exists; absence returns `None`, never "stationary".
- Other public registers: Transport eServices (login portal — vessel registration channel), CAA aircraft register (public PDF list — air-cargo operator correlation).

**MIRA GST:** the public **GST Lookup by TIN** (`mira.gov.mv/Pages/View/gstlookup`) validates a counterparty's
registration status — that is the correlation used here. GST *filings* are confidential taxpayer data in
MIRAconnect; this system never accesses them and only stores a TIN a counterparty itself presents.

**Loading/unloading authority checkpoints** — encoded in `compliance.py`, attached to every cargo view,
ordered `before_loading → before_agreement → at_port → at_handover → at_unload`:
food/perishable → **MFDA prior permit + transport/handling standard**, Port Health for live fish/frozen meat,
MFDA border food-control at unload · hazardous → **MNDF/Defense permit** + Customs restricted declaration ·
vehicles → **Ministry of Transport** permit · imports → **Customs declaration** (+ commercial-importer permit) ·
radio gear >100 mW → **CAM approval** · plants/live animals → **Fisheries & Agriculture** phytosanitary ·
reefer → cold-chain log at handover · GST counterparty → MIRA status check before agreement.

**People (roles, not personal data):** taxi driving needs Transport Division permission + B1 licence
(Huravee Building, Malé, +960 3343433 — public office channel; Taxi Regulation 132-R/2022); heavy-vehicle
and pickup capacity is engaged at company level (e.g. Raajje heavy-vehicle rental). No named driver/officer
lists are published by these sources or used here; inspection happens through the authority checkpoints above.
