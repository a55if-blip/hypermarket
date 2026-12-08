"""Orchestrator: COLLECT -> (ENRICH) -> STORE, with metasearch output.

    python3 -m scraper.main                # all sources -> aggregator.db
    python3 -m scraper.main --source dhivo
    python3 -m scraper.main --dry-run      # collect only, no writes
    python3 -m scraper.main --metasearch   # print metasearch JSON envelope
"""
from __future__ import annotations

import argparse
import json
import sys
import yaml
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scraper import filters                                   # noqa: E402
from scraper.sources import atollbuy, dhivo                    # noqa: E402
from storage.sqlite_sync import sync                          # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

SOURCES = {
    "dhivo": dhivo.fetch,
    "atollbuy": atollbuy.fetch,
    # ibay: already held locally in maldiv-agent/data/inventory.sqlite3;
    #       re-crawling it adds nothing — build.py ingests it instead.
}

# robots.txt status per source (verified by direct fetch).
ROBOTS = {
    "dhivo": ("https://dhivo.mv", "allowed"),
    "atollbuy": ("https://atollbuy.com", "allowed"),
}


def load_config() -> dict:
    return yaml.safe_load((ROOT / "config.yaml").read_text())


def dedupe(items: list[dict]) -> list[dict]:
    seen, out = set(), []
    for it in items:
        u = it.get("url", "")
        if u and u in seen:
            continue
        if u:
            seen.add(u)
        out.append(it)
    return out


def metasearch_output(items: list[dict]) -> dict:
    """Build the metasearch JSON envelope (meta + items + gaps + untrusted_flags).

    Missing fields stay null — never invented. price_mvr null -> not_listed
    downstream in aggregator; here it stays null per the metasearch schema.
    """
    now = datetime.now(timezone.utc).date().isoformat()
    sources = []
    for name, (url, robots) in ROBOTS.items():
        sources.append({"name": name, "url": url, "robots": robots,
                        "fetched_at": now})
    total = len(items)
    priced = sum(1 for i in items if i.get("price_mvr") is not None)
    not_listed = total - priced
    unpriced_share = round(not_listed / total, 4) if total else 0.0
    return {
        "meta": {
            "query": "maldives online resellers",
            "format": "metasearch/1",
            "sources": sources,
            "total": total,
            "priced": priced,
            "not_listed": not_listed,
            "unpriced_share": unpriced_share,
            "schema": "name,url,price_mvr,currency,seller,brand,category,source,date_found",
        },
        "items": [
            {
                "name": i.get("name"),
                "url": i.get("url"),
                "price_mvr": i.get("price_mvr"),
                "currency": i.get("currency", "MVR"),
                "seller": i.get("seller"),
                "brand": i.get("brand"),
                "category": i.get("category"),
                "source": i.get("source"),
                "date_found": i.get("date_found", now),
            }
            for i in items
        ],
        "gaps": [],
        "untrusted_flags": [],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=sorted(SOURCES))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--metasearch", action="store_true",
                    help="print metasearch JSON envelope instead of storing")
    args = ap.parse_args()

    cfg = load_config()
    crawl = cfg.get("crawl", {})
    chosen = {args.source: SOURCES[args.source]} if args.source else SOURCES

    all_items: list[dict] = []
    for name, fn in chosen.items():
        try:
            items = fn(max_pages=crawl.get("max_pages_per_source", 5),
                       delay=crawl.get("delay_seconds", 1.5))
            print(f"[{name}] {len(items)} raw", file=sys.stderr)
            all_items.extend(items)
        except TypeError:
            items = fn()
            print(f"[{name}] {len(items)} raw", file=sys.stderr)
            all_items.extend(items)
        except Exception as exc:                     # noqa: BLE001
            print(f"[{name}] FAILED: {exc}", file=sys.stderr)

    all_items = filters.apply(all_items, cfg.get("filters", {}))
    all_items = dedupe(all_items)
    print(f"unique after filter: {len(all_items)}", file=sys.stderr)

    if not all_items:
        print("nothing to store")
        return 0

    if args.dry_run:
        for it in all_items[:10]:
            print(f"  {it.get('price_mvr')} | {it['name'][:50]} | {it.get('seller')}")
        print("(dry run — no writes)")
        return 0

    if args.metasearch:
        envelope = metasearch_output(all_items)
        print(json.dumps(envelope, indent=2, ensure_ascii=False))
        return 0

    result = sync(all_items, ROOT.parent / "aggregator" / "aggregator.db")
    print(f"stored: {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
