"""
Maldives inter-island transport network — loader, graph and timetable planner.

Data provenance (see README.md):
  stops / legs / census : Datathon 2026 public bundle (Census 2022, MTCC 2026
                          timetables, speedboats inferred from FollowMe GPS).
  Everything here is public transport data. No private operator telemetry.

Time model
----------
All times are integer minutes since 00:00 Maldives time (UTC+5).
Weekday index convention is 0=Sunday .. 6=Saturday (Maldives week starts Sunday,
and no MTCC leg departs on Friday — index 5 — which confirms it).

Planning model
--------------
Legs carry a departure window [dep.min, dep.max] and arrival window
[arr.min, arr.max]. `reliable` mode uses the *latest* departure and *latest*
arrival (a connection you can actually rely on). `optimistic` mode uses the
earliest of both. Transfer buffers come from config.json.

This is a timetable problem, not a road-network problem, so the planner is a
time-dependent earliest-arrival Dijkstra over (stop, legs_used) states.
"""

from __future__ import annotations

import json
import heapq
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

DAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]  # 0 = Sunday
MINUTES_PER_DAY = 1440

INF = float("inf")


# --------------------------------------------------------------------------- #
# Model
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Stop:
    id: str
    name: str
    atoll: str
    lat: float
    lon: float
    census_key: str | None = None
    kind: str = "island"
    population: int | None = None

    @property
    def is_male_region(self) -> bool:
        """Greater Male' road-connected region (taxi/pickup last mile)."""
        return self.atoll == "MLE" or self.id in {"HULHUMALE", "HULHULE", "VILIMALE", "MALE"}


@dataclass(frozen=True)
class Leg:
    id: str
    source: str            # "mtcc" (official) or "inferred" (speedboat)
    route_id: str
    trip_id: str
    from_stop: str
    to_stop: str
    dep_min: int
    dep_max: int
    arr_min: int
    arr_max: int
    days: tuple[int, ...]
    cls: str | None = None
    evidence: dict | None = None

    @property
    def is_official(self) -> bool:
        return self.source == "mtcc"

    @property
    def duration_min(self) -> int:
        d = self.arr_max - self.dep_max
        if d < 0:
            d += MINUTES_PER_DAY
        return d


@dataclass
class Config:
    timezone: str = "Indian/Maldives"
    buffer_official_min: int = 5
    buffer_inferred_min: int = 15
    long_wait_min: int = 120
    max_transfers: int = 2
    horizon_hours: int = 48


@dataclass
class Network:
    stops: dict[str, Stop]
    legs: list[Leg]
    config: Config
    meta: dict = field(default_factory=dict)
    _adj: dict[str, list[Leg]] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self._adj = {}
        for leg in self.legs:
            self._adj.setdefault(leg.from_stop, []).append(leg)

    # -- convenience ------------------------------------------------------- #

    def stop(self, stop_id: str) -> Stop:
        return self.stops[stop_id.upper()]

    def resolve(self, name: str) -> str:
        """Accept a stop id or a case-insensitive island name."""
        key = name.strip().upper().replace(" ", "")
        if key in self.stops:
            return key
        for s in self.stops.values():
            if s.name.upper().replace(" ", "") == key:
                return s.id
        raise KeyError(f"unknown stop: {name!r}")

    def legs_from(self, stop_id: str) -> list[Leg]:
        return self._adj.get(stop_id.upper(), [])


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #

def _num(x, default=None):
    if x is None:
        return default
    return x


def load(data_dir: str | Path) -> Network:
    d = Path(data_dir)
    stops_raw = json.loads((d / "stops.json").read_text())
    legs_raw = json.loads((d / "legs.json").read_text())
    census_raw = json.loads((d / "census.json").read_text())
    cfg_raw = json.loads((d / "config.json").read_text())
    meta = json.loads((d / "meta.json").read_text()) if (d / "meta.json").exists() else {}

    if meta.get("fixture"):
        raise ValueError(
            "meta.json has fixture=true: this is hand-made sample data, not the real bundle."
        )

    stops: dict[str, Stop] = {}
    for s in stops_raw:
        ck = s.get("censusKey")
        pop = census_raw.get(ck, {}).get("population") if ck else None
        stops[s["id"]] = Stop(
            id=s["id"],
            name=s["name"],
            atoll=s["atoll"],
            lat=float(s["lat"]),
            lon=float(s["lon"]),
            census_key=ck,
            kind=s.get("kind", "island"),
            population=pop,
        )

    legs: list[Leg] = []
    for l in legs_raw:
        legs.append(
            Leg(
                id=l["id"],
                source=l["source"],
                route_id=l.get("routeId", ""),
                trip_id=l.get("tripId", ""),
                from_stop=l["from"].upper(),
                to_stop=l["to"].upper(),
                dep_min=int(l["dep"]["min"]),
                dep_max=int(l["dep"]["max"]),
                arr_min=int(l["arr"]["min"]),
                arr_max=int(l["arr"]["max"]),
                days=tuple(int(x) for x in l.get("days", [])),
                cls=l.get("cls"),
                evidence=l.get("evidence"),
            )
        )

    config = Config(
        timezone=cfg_raw.get("timezone", "Indian/Maldives"),
        buffer_official_min=int(cfg_raw.get("bufferOfficialMin", 5)),
        buffer_inferred_min=int(cfg_raw.get("bufferInferredMin", 15)),
        long_wait_min=int(cfg_raw.get("longWaitMin", 120)),
        max_transfers=int(cfg_raw.get("maxTransfers", 2)),
        horizon_hours=int(cfg_raw.get("horizonHours", 48)),
    )

    # Drop legs referencing unknown stops rather than silently mis-routing.
    known = set(stops)
    legs = [l for l in legs if l.from_stop in known and l.to_stop in known]

    return Network(stops=stops, legs=legs, config=config, meta=meta)


# --------------------------------------------------------------------------- #
# Timetable helpers
# --------------------------------------------------------------------------- #

def _departure(leg: Leg, earliest_abs: int, mode: str) -> int | None:
    """First absolute departure of `leg` at or after `earliest_abs`."""
    dep = leg.dep_max if mode == "reliable" else leg.dep_min
    start_day = earliest_abs // MINUTES_PER_DAY
    for offset in range(0, 8):  # at most a week ahead
        day = start_day + offset
        if day % 7 not in leg.days:
            continue
        cand = day * MINUTES_PER_DAY + dep
        if cand >= earliest_abs:
            return cand
    return None


def _arrival(leg: Leg, dep_abs: int, mode: str) -> int:
    arr = leg.arr_max if mode == "reliable" else leg.arr_min
    dur = arr - dep_abs % MINUTES_PER_DAY
    if dur < 0:
        dur += MINUTES_PER_DAY
    return dep_abs + dur


def _buffer(net: Network, leg: Leg) -> int:
    return net.config.buffer_official_min if leg.is_official else net.config.buffer_inferred_min


# --------------------------------------------------------------------------- #
# Journeys
# --------------------------------------------------------------------------- #

@dataclass
class Hop:
    leg: Leg
    depart_abs: int
    arrive_abs: int

    @property
    def wait_min(self) -> int:
        return self.depart_abs - self.arrive_abs  # placeholder, overwritten


@dataclass
class Journey:
    hops: list[Hop]
    depart_abs: int
    arrive_abs: int

    @property
    def duration_min(self) -> int:
        return self.arrive_abs - self.depart_abs

    @property
    def transfers(self) -> int:
        return max(0, len(self.hops) - 1)

    @property
    def waits_min(self) -> list[int]:
        out = []
        for prev, nxt in zip(self.hops, self.hops[1:]):
            out.append(nxt.depart_abs - prev.arrive_abs)
        return out

    def describe(self) -> str:
        lines = []
        for i, h in enumerate(self.hops):
            d, t = divmod(h.depart_abs, MINUTES_PER_DAY)
            ad, at = divmod(h.arrive_abs, MINUTES_PER_DAY)
            kind = "MTCC ferry" if h.leg.is_official else "speedboat (inferred)"
            lines.append(
                f"  {DAY_NAMES[d % 7]} {t // 60:02d}:{t % 60:02d}  "
                f"{h.leg.from_stop} -> {h.leg.to_stop}  [{kind} {h.leg.route_id}]  "
                f"arr {DAY_NAMES[ad % 7]} {at // 60:02d}:{at % 60:02d}"
            )
            if i < len(self.hops) - 1:
                w = self.hops[i + 1].depart_abs - h.arrive_abs
                lines.append(f"      wait {w} min")
        return "\n".join(lines)


def plan(
    net: Network,
    src: str,
    dst: str,
    day: int,
    minute: int,
    mode: str = "reliable",
    max_transfers: int | None = None,
) -> Journey | None:
    """Earliest-arrival journey. `day` is 0=Sunday..6=Saturday."""
    src = net.resolve(src)
    dst = net.resolve(dst)
    if src == dst:
        return Journey(hops=[], depart_abs=day * MINUTES_PER_DAY + minute,
                       arrive_abs=day * MINUTES_PER_DAY + minute)
    if mode not in ("reliable", "optimistic"):
        raise ValueError("mode must be 'reliable' or 'optimistic'")

    max_t = net.config.max_transfers if max_transfers is None else max_transfers
    start_abs = day * MINUTES_PER_DAY + minute
    horizon = start_abs + net.config.horizon_hours * 60

    best: dict[tuple[str, int], int] = {(src, 0): start_abs}
    pq: list[tuple[int, str, int, tuple[Hop, ...]]] = [(start_abs, src, 0, ())]

    while pq:
        t, stop, used, path = heapq.heappop(pq)
        if t > best.get((stop, used), INF):
            continue
        if stop == dst and path:
            return Journey(hops=list(path), depart_abs=path[0].depart_abs,
                           arrive_abs=path[-1].arrive_abs)
        if used >= max_t + 1:
            continue
        for leg in net.legs_from(stop):
            transfer = len(path) > 0
            earliest = t + (_buffer(net, leg) if transfer else 0)
            if earliest > horizon:
                continue
            dep_abs = _departure(leg, earliest, mode)
            if dep_abs is None:
                continue
            arr_abs = _arrival(leg, dep_abs, mode)
            if arr_abs > horizon:
                continue
            key = (leg.to_stop, used + 1)
            if arr_abs < best.get(key, INF):
                best[key] = arr_abs
                heapq.heappush(
                    pq, (arr_abs, leg.to_stop, used + 1, path + (Hop(leg, dep_abs, arr_abs),))
                )
    return None


def reachable(
    net: Network,
    src: str,
    day: int,
    minute: int,
    hours: float,
    mode: str = "reliable",
) -> dict[str, int]:
    """Every stop reachable within `hours`, mapped to absolute arrival time."""
    src = net.resolve(src)
    start_abs = day * MINUTES_PER_DAY + minute
    deadline = start_abs + int(hours * 60)

    best: dict[str, int] = {src: start_abs}
    pq: list[tuple[int, str, int]] = [(start_abs, src, 0)]

    while pq:
        t, stop, used = heapq.heappop(pq)
        if t > best.get(stop, INF):
            continue
        if used >= net.config.max_transfers + 1:
            continue
        for leg in net.legs_from(stop):
            transfer = stop != src
            earliest = t + (_buffer(net, leg) if transfer else 0)
            dep_abs = _departure(leg, earliest, mode)
            if dep_abs is None:
                continue
            arr_abs = _arrival(leg, dep_abs, mode)
            if arr_abs > deadline:
                continue
            if arr_abs < best.get(leg.to_stop, INF):
                best[leg.to_stop] = arr_abs
                heapq.heappush(pq, (arr_abs, leg.to_stop, used + 1))
    best.pop(src, None)
    return best


def eta(net: Network, src: str, dst: str, day: int, minute: int,
        mode: str = "reliable") -> dict:
    """Delivery-style ETA summary. `deliverable` is False when no journey exists."""
    j = plan(net, src, dst, day, minute, mode=mode)
    if j is None:
        return {
            "deliverable": False,
            "from": src.upper(),
            "to": dst.upper(),
            "reason": "no journey within the transfer and horizon limits",
        }
    d, t = divmod(j.arrive_abs, MINUTES_PER_DAY)
    return {
        "deliverable": True,
        "from": j.hops[0].leg.from_stop,
        "to": j.hops[-1].leg.to_stop,
        "duration_min": j.duration_min,
        "transfers": j.transfers,
        "arrive_day": DAY_NAMES[d % 7],
        "arrive_time": f"{t // 60:02d}:{t % 60:02d}",
        "arrive_abs_min": j.arrive_abs,
        "modes": ["mtcc" if h.leg.is_official else "speedboat" for h in j.hops],
        "hops": [
            {
                "from": h.leg.from_stop,
                "to": h.leg.to_stop,
                "depart": h.depart_abs,
                "arrive": h.arrive_abs,
                "source": h.leg.source,
                "route": h.leg.route_id,
            }
            for h in j.hops
        ],
    }


# --------------------------------------------------------------------------- #
# Stats
# --------------------------------------------------------------------------- #

def summary(net: Network) -> dict:
    from collections import Counter

    atolls = Counter(s.atoll for s in net.stops.values())
    sources = Counter(l.source for l in net.legs)
    return {
        "build_version": net.meta.get("buildVersion"),
        "region": net.meta.get("region", {}).get("name"),
        "stops": len(net.stops),
        "legs": len(net.legs),
        "legs_by_source": dict(sources),
        "atolls": dict(atolls),
        "total_population_covered": sum(s.population or 0 for s in net.stops.values()),
        "mtcc_routes": sorted({l.route_id for l in net.legs if l.is_official}),
    }
