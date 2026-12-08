"""0-cost Maldives online-business pass from OpenStreetMap (Overpass API).

Google Places bills per request and forbids HTML scraping; OSM POIs are free,
public and ODbL-licensed. This pass queries shops/marketplaces in the Maldives,
keeps only records that have a public website (an "online-capable" lead), and
can forward them as events into the Zero Wazan kernel's JSONL topic sink.

Usage:
    python3 osm_pass.py --out osm_2026-12-07.json
    python3 osm_pass.py --emit            # also append to zero-wazan-kernel topics
    python3 osm_pass.py --model           # classify categories with the local model
    python3 osm_pass.py --offline fixture.json   # normalize a saved Overpass reply
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "MaldivesOnlineBusinesses/1.0 (research pass; stdlib; ODbL)"
TOPIC = "maldives.online_businesses.osm"
ATTRIBUTION = "© OpenStreetMap contributors (ODbL)"
MAX_RESULTS = 100
TYPE_KEYS = ("shop", "amenity", "office", "craft", "tourism")
CATEGORIES = ("electronics", "fashion", "grocery", "home", "beauty", "services", "other")


def overpass_query(limit: int = MAX_RESULTS) -> str:
    """Bounded Overpass QL: Maldives area, shop/marketplace/company POIs."""
    return f"""[out:json][timeout:25];
area["ISO3166-1"="MV"][admin_level=2]->.mv;
(
  nwr(area.mv)["shop"];
  nwr(area.mv)["amenity"="marketplace"];
  nwr(area.mv)["office"="company"];
);
out tags center {int(limit)};"""


def fetch_overpass(query: str, timeout: float = 40.0) -> dict:
    request = urllib.request.Request(
        OVERPASS_URL,
        data=urllib.parse.urlencode({"data": query}).encode(),
        headers={"User-Agent": USER_AGENT},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def normalize_element(element: dict) -> dict | None:
    """Project one OSM element; missing fields stay None and contacts are dropped."""
    tags = element.get("tags") or {}
    osm_type, osm_id = element.get("type"), element.get("id")
    if not osm_type or osm_id is None:
        return None
    name = tags.get("name") or tags.get("name:en")
    website = tags.get("website") or tags.get("contact:website")
    address_parts = [tags.get("addr:street"), tags.get("addr:city") or tags.get("addr:island")]
    address = ", ".join(part for part in address_parts if part) or None
    center = element.get("center") or {}
    lat = center.get("lat", element.get("lat"))
    lon = center.get("lon", element.get("lon"))
    types = sorted(f"{key}={tags[key]}" for key in TYPE_KEYS if key in tags)
    return {
        "place_id": f"osm:{osm_type}/{osm_id}",
        "name": name,
        "address": address,
        "website": website,
        "rating": None,        # OSM has no ratings; never invented
        "rating_count": None,
        "types": types or None,
        "lat": lat,
        "lon": lon,
        "source_query": "osm_overpass",
        "attribution": ATTRIBUTION,
    }


def collect_places(elements: list[dict], *, online_only: bool = True) -> list[dict]:
    """Normalize, de-duplicate by place_id and optionally keep website-bearing leads."""
    seen: dict[str, dict] = {}
    for element in elements:
        place = normalize_element(element)
        if place is None or place["place_id"] in seen:
            continue
        if online_only and not place["website"]:
            continue
        seen[place["place_id"]] = place
    return list(seen.values())


def envelope_for(place: dict) -> dict:
    return {
        "topic": TOPIC,
        "event_id": place["place_id"].replace(":", "_").replace("/", "_"),
        "occurred_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "payload": place,
    }


def emit_events(places: list[dict], append_fn) -> int:
    for place in places:
        append_fn(TOPIC, envelope_for(place))
    return len(places)


def classify_with_model(place: dict, run_model) -> str | None:
    """Ask a local model for one category from a closed label set; reject anything else."""
    prompt = (
        "Classify this Maldives business into exactly one label from "
        f"{list(CATEGORIES)}. Business: {place.get('name')!r}; "
        f"OSM tags: {place.get('types')}. Answer with the label only."
    )
    raw = run_model(prompt)
    if not raw:
        return None
    # The local chain may prepend status lines like "[model] lmstudio/...".
    lines = [line.strip() for line in raw.splitlines()
             if line.strip() and not line.strip().startswith("[model]")]
    if not lines:
        return None
    label = lines[-1].lower().split()[0].strip(".,'\"`")
    return label if label in CATEGORIES else None


def local_model_runner(prompt: str) -> str:
    """Run the local uncensored chain (0 API cost) with a bounded output."""
    script = os.path.expanduser("~/uncensored.py")
    result = subprocess.run(
        [sys.executable, script, prompt, "--max-tokens", "16", "--timeout", "180"],
        capture_output=True, text=True, timeout=240,
    )
    return result.stdout.strip()


def kernel_append():
    """The Zero Wazan kernel's JSONL topic sink, imported from the repo."""
    kernel_dir = Path(__file__).resolve().parents[2] / "zero-wazan-kernel"
    sys.path.insert(0, str(kernel_dir))
    from stream_server import _append_jsonl  # noqa: PLC0415

    return _append_jsonl


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=f"osm_{datetime.now(timezone.utc).date().isoformat()}.json")
    parser.add_argument("--limit", type=int, default=MAX_RESULTS)
    parser.add_argument("--offline", help="normalize a saved Overpass JSON reply")
    parser.add_argument("--all", action="store_true", help="keep records without a website")
    parser.add_argument("--emit", action="store_true", help="append events to the kernel sink")
    parser.add_argument("--model", action="store_true", help="classify categories locally")
    args = parser.parse_args(argv)

    if args.offline:
        elements = json.loads(Path(args.offline).read_text(encoding="utf-8")).get("elements", [])
    else:
        try:
            reply = fetch_overpass(overpass_query(args.limit))
        except Exception as err:  # noqa: BLE001 - report, never fabricate
            print(f"Overpass request failed: {err}", file=sys.stderr)
            return 3
        elements = reply.get("elements", [])

    places = collect_places(elements, online_only=not args.all)
    if args.model:
        for place in places:
            place["category"] = classify_with_model(place, local_model_runner)

    document = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "OpenStreetMap Overpass API",
        "attribution": ATTRIBUTION,
        "query": overpass_query(args.limit),
        "count": len(places),
        "places": places,
    }
    Path(args.out).write_text(json.dumps(document, indent=2, sort_keys=True), encoding="utf-8")
    print(f"wrote {len(places)} online-capable places to {args.out}")

    if args.emit:
        written = emit_events(places, kernel_append())
        print(f"emitted {written} events to Zero Wazan topic {TOPIC}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
