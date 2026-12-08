"""AIS vessel-position integration point.

AIS is broadcast unencrypted by international convention and resold through
licensed aggregators (MarineTraffic, VesselFinder, AISHub). This module is the
*normalisation and join* layer: it takes aggregator records and maps them onto
the island network so the platform can answer "where is the boat right now".

It makes no network calls unless an API key is present. A missing position is
returned as None — never as "stationary" — because terrestrial AIS coverage
drops offshore in the Maldives.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import Iterable

# MarineTraffic exportvesseltrack endpoint (paid key required).
MARINETRAFFIC_URL = "https://services.marinetraffic.com/api/exportvesseltrack/{key}"

EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


@dataclass(frozen=True)
class VesselPosition:
    mmsi: str
    lat: float
    lon: float
    speed_kn: float | None
    course: float | None
    timestamp_utc: str
    status: str | None = None


def normalise_marinetraffic(record: dict) -> VesselPosition | None:
    """Map one MarineTraffic exportvesseltrack record. Returns None if unusable."""
    try:
        lat = float(record["LAT"])
        lon = float(record["LON"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None

    def _f(k):
        try:
            return float(record[k])
        except (KeyError, TypeError, ValueError):
            return None

    return VesselPosition(
        mmsi=str(record.get("MMSI", "")),
        lat=lat,
        lon=lon,
        speed_kn=_f("SPEED"),
        course=_f("COURSE"),
        timestamp_utc=str(record.get("TIMESTAMP", "")),
        status=record.get("STATUS"),
    )


def nearest_stop(position: VesselPosition, stops, max_km: float = 5.0):
    """Closest island to a vessel within `max_km`, else None."""
    best, best_km = None, max_km
    for s in stops.values():
        d = haversine_km(position.lat, position.lon, s.lat, s.lon)
        if d < best_km:
            best, best_km = s, d
    return (best, round(best_km, 2)) if best else (None, None)


def api_key() -> str | None:
    return os.environ.get("MARINETRAFFIC_API_KEY") or None


def fetch_positions(mmsi: Iterable[str], minutes: int = 60) -> list[VesselPosition]:
    """Fetch recent positions. Requires MARINETRAFFIC_API_KEY.

    Deliberately refuses to run without a key rather than scraping a web map.
    """
    key = api_key()
    if not key:
        raise RuntimeError(
            "MARINETRAFFIC_API_KEY not set. AIS access is a licensed API; "
            "set the key or pass positions in from another licensed feed."
        )
    import json
    import urllib.parse
    import urllib.request

    url = MARINETRAFFIC_URL.format(key=key) + "?" + urllib.parse.urlencode(
        {"v": ",".join(mmsi), "timespan": minutes, "protocol": "jsono"}
    )
    with urllib.request.urlopen(url, timeout=30) as resp:  # noqa: S310
        raw = json.loads(resp.read().decode())
    out = []
    for rec in raw if isinstance(raw, list) else [raw]:
        pos = normalise_marinetraffic(rec)
        if pos:
            out.append(pos)
    return out
