#!/usr/bin/env python3
"""Build the aggregator database from the listings we already hold.

Sources
-------
1. maldiv-agent/data/inventory.sqlite3  — has seller_name, price_mvr, location, url
2. app/assets/data.js                   — 420 re-shelved listings, no seller field

Run: python3 build.py [--fresh]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import store  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
INVENTORY = ROOT / "maldiv-agent" / "data" / "inventory.sqlite3"
APP_DATA = ROOT / "app" / "assets" / "data.js"


def from_inventory(conn) -> int:
    if not INVENTORY.exists():
        print(f"skip: {INVENTORY} not found")
        return 0
    src = sqlite3.connect(str(INVENTORY))
    src.row_factory = sqlite3.Row
    rows = src.execute(
        "SELECT title, price_mvr, seller_name, location, url, condition, source"
        " FROM products"
    ).fetchall()
    n = 0
    for r in rows:
        if not r["title"]:
            continue
        store.upsert_offer(
            conn,
            title=r["title"],
            price=r["price_mvr"],
            seller=r["seller_name"],
            location=r["location"],
            url=r["url"],
            source=r["source"] or "ibay",
            condition=r["condition"],
        )
        n += 1
    src.close()
    return n


def from_app_data(conn) -> int:
    if not APP_DATA.exists():
        print(f"skip: {APP_DATA} not found")
        return 0
    raw = APP_DATA.read_text()
    data = json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
    n = 0
    for p in data.get("products", []):
        title = p.get("title")
        if not title:
            continue
        store.upsert_offer(
            conn,
            title=title,
            price=p.get("price"),
            seller=None,                      # this source carries no seller
            location=p.get("loc"),
            url=None,
            source="app_data",
            condition=p.get("cond"),
        )
        n += 1
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", action="store_true", help="delete the DB first")
    args = ap.parse_args()

    if args.fresh and store.DEFAULT_DB.exists():
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(store.DEFAULT_DB) + suffix)
            if p.exists():
                p.unlink()

    conn = store.connect()
    store.init_db(conn)

    a = from_inventory(conn)
    b = from_app_data(conn)
    conn.close()

    conn = store.connect()
    s = store.stats(conn)
    conn.close()

    print(f"ingested inventory={a} app_data={b}")
    print(json.dumps(s, indent=2))
    pct = 100 * s["not_listed"] / s["offers"] if s["offers"] else 0
    print(f"\n{s['not_listed']} of {s['offers']} offers have NO listed price ({pct:.0f}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
