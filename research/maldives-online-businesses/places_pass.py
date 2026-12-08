"""Google Places pass over Maldives online businesses (official API only).

Runs the Places API (New) Text Search when an API key is present. Without a key
it exits 2 and refuses to fall back to scraping Google Maps HTML, which Google's
terms prohibit. Stdlib only; the transport is injectable for tests.

Usage:
    PLACES_API_KEY=... python3 places_pass.py --out places_2026-12-07.json
    python3 places_pass.py --dry-run          # plan + cost estimate, no calls
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from datetime import date

PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
FIELD_MASK = ",".join([
    "places.id",
    "places.displayName",
    "places.formattedAddress",
    "places.websiteUri",
    "places.rating",
    "places.userRatingCount",
    "places.types",
    "nextPageToken",
])
# Text Search Pro list price (USD per request); verify on the pricing page.
USD_PER_REQUEST = 32.0 / 1000.0
KEY_NAMES = ("PLACES_API_KEY", "GOOGLE_PLACES_API_KEY", "GOOGLE_MAPS_API_KEY")

QUERIES = [
    "online shop Maldives",
    "e-commerce company Male Maldives",
    "online marketplace Maldives",
]


def key_from_env(env: dict) -> str | None:
    for name in KEY_NAMES:
        value = (env.get(name) or "").strip()
        if value:
            return value
    return None


def estimate_cost_usd(requests: int) -> float:
    return round(requests * USD_PER_REQUEST, 4)


def normalize_place(place: dict) -> dict:
    """Project one API result; missing fields stay None, never invented."""
    return {
        "place_id": place.get("id"),
        "name": (place.get("displayName") or {}).get("text"),
        "address": place.get("formattedAddress"),
        "website": place.get("websiteUri"),
        "rating": place.get("rating"),
        "rating_count": place.get("userRatingCount"),
        "types": place.get("types"),
    }


def places_post(api_key: str, query: str, page_token: str | None, page_size: int) -> dict:
    body = {"textQuery": query, "pageSize": page_size}
    if page_token:
        body["pageToken"] = page_token
    request = urllib.request.Request(
        PLACES_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "content-type": "application/json",
            "X-Goog-Api-Key": api_key,
            "X-Goog-FieldMask": FIELD_MASK,
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def run_pass(post, queries, *, max_pages: int = 1, page_size: int = 20) -> dict:
    """Collect and de-duplicate places across queries; count billable requests."""
    seen: dict[str, dict] = {}
    requests = 0
    for query in queries:
        token = None
        for _ in range(max_pages):
            data = post(query, token, page_size)
            requests += 1
            for place in data.get("places", []):
                normalized = normalize_place(place)
                if normalized["place_id"] and normalized["place_id"] not in seen:
                    seen[normalized["place_id"]] = {**normalized, "source_query": query}
            token = data.get("nextPageToken")
            if not token:
                break
    return {"places": list(seen.values()), "requests": requests,
            "estimated_cost_usd": estimate_cost_usd(requests)}


def main(argv: list[str] | None = None, env: dict | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=f"places_{date.today().isoformat()}.json")
    parser.add_argument("--max-pages", type=int, default=1)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    env = os.environ if env is None else env

    if args.dry_run:
        print(json.dumps({"queries": QUERIES, "max_pages": args.max_pages,
                          "max_requests": len(QUERIES) * args.max_pages,
                          "estimated_cost_usd":
                          estimate_cost_usd(len(QUERIES) * args.max_pages)}, indent=2))
        return 0

    api_key = key_from_env(env)
    if not api_key:
        print("No Places API key (PLACES_API_KEY / GOOGLE_PLACES_API_KEY / "
              "GOOGLE_MAPS_API_KEY). Refusing to scrape Google Maps HTML; "
              "set a key to run the official Places API pass.", file=sys.stderr)
        return 2

    result = run_pass(lambda q, t, p: places_post(api_key, q, t, p), QUERIES,
                      max_pages=args.max_pages)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
    print(f"wrote {len(result['places'])} places to {args.out} "
          f"({result['requests']} requests, ~${result['estimated_cost_usd']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
