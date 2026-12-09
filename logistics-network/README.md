# Maldives logistics network

The transport graph a delivery platform needs: islands, atolls, populations, and
every scheduled or observed way to move a parcel between them.

This is the **public** logistics circle of the Maldives. It is not anyone's
private fleet telemetry.

## Provenance

| File | Source | Licence / status |
|---|---|---|
| `data/stops.json` | Datathon 2026 public bundle (35 islands, AA/ADh/K/V/Greater Malé) | public repo |
| `data/legs.json` | 91 MTCC legs from **official 2026 timetables**; 417 speedboat legs **inferred from FollowMe GPS aggregates, Aug 2025** | public repo |
| `data/census.json` | **Census 2022** per-island counts | public |
| `data/islands.geojson` | Island footprints from **OneMap** | OneMap Data Usage Licence |
| `data/atolls.geojson` | Convex hulls of COD-AB v02 / OneMap polygons — display only, not a legal boundary | public |
| `data/config.json`, `meta.json` | Router thresholds and build metadata | public repo |
| `data-nationwide/` | **Nationwide bundle from the same upstream repo** (`app/src/router/__realdata__/`, fetched 2026-12-09): 143 stops, 342 legs (311 MTCC official + 31 inferred), census 143, `fixture: false`. Note: its meta records `timezoneStatus: unconfirmed` | public repo |

Source: `https://github.com/NewGate110/datathon-2026-final` (branch `main`,
`app/public/data/`), bundle build `2026-10-24T21:00+05:00`, `fixture: false`.

**`meta.json` `fixture` must stay `false`.** `network.load()` raises if it is
`true`, because that would mean hand-made sample data rather than the real
bundle.

## Boundary — what is public and what is not

Public and used here:

- MTCC/RTL ferry timetables (published PDFs, `mtcc.mv`, `rtl.mv`)
- Domestic flight schedules (Maldivian, FlyMe, Manta Air, Villa Air)
- AIS vessel positions (broadcast unencrypted by law; aggregator APIs)
- Census 2022 and Bureau of Statistics figures
- Island geometry (OneMap licence)

**Not** used, and not to be built: private operator APIs, competitor driver or
vehicle positions, or intercepted app traffic. Those are other companies'
operational data and accessing them is unauthorised.

## Coverage limits — read before promising a delivery

- **Central region is the default graph** (35 stops: AA, ADh, K, V, Greater Malé). The nationwide bundle (143 stops, 342 legs) now lives in `data-nationwide/` (integrated 2026-12-09) and loads via `network.load("data-nationwide")`. Verified: within-region journeys plan fine (Malé→Rasdhoo MTCC 303; Kulhudhuffushi multi-hop north). Malé↔far-region chains (Addu etc.) return no journey — the source bundle does not link them — that gap is real data, negotiated via cargo-exchange operators, never invented here.
- **Speedboat legs are inferred**, not scheduled. They carry `evidence.devices`
  and `evidence.days`. Treat them as "a boat probably goes", not "a boat is
  booked". `unconfirmedOriginShare: 1.0` means the origin island was not
  confirmed from the GPS data.
- **No fares, no booking, no live positions.** This is a timetable graph.
- **Friday has no MTCC service.** Encoded in `days` (index 5 is always absent).

## Usage

```bash
python3 cli.py summary
python3 cli.py plan MALE MAAFUSHI --day Mon --time 08:00
python3 cli.py reach MALE --hours 8 --day Mon --time 06:00
python3 cli.py eta MALE FERIDHOO --day Mon --time 07:30
python3 test_network.py        # 12 tests
```

```python
import network as n
net = n.load("data")
j = n.plan(net, "MALE", "MAAFUSHI", day=1, minute=8*60)
print(j.duration_min, j.transfers)
```

`day` is `0=Sunday .. 6=Saturday`. Times are minutes since 00:00 Maldives time
(UTC+5).

## Planning model

Time-dependent earliest-arrival Dijkstra over `(stop, legs_used)` states.

- `reliable` mode (default) uses the **latest** departure and **latest**
  arrival of each window — a connection you can actually rely on for a promise.
- `optimistic` mode uses the earliest of both.
- Transfer buffers: 5 min official (MTCC), 15 min inferred (speedboat).
- Default limits: 2 transfers, 48 h horizon.

## Next: live vessel tracking (AIS)

`ais.py` is the integration point. It normalises MarineTraffic-format vessel
records into positions the platform can join against `stops.json` by
lat/lon proximity. It makes no network calls unless an API key is supplied.

To go live you need a MarineTraffic (or VesselFinder / AISHub) API key. AIS
coverage in Malé atoll is good; outer atolls are patchy, and terrestrial
coverage drops offshore — so treat a missing position as unknown, never as
"not moving".
