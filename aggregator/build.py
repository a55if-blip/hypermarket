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

import provenance  # noqa: E402
import store  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
INVENTORY = ROOT / "maldiv-agent" / "data" / "inventory.sqlite3"
APP_DATA = ROOT / "app" / "assets" / "data.js"


def _may_ingest(conn, source, migrate, now=None) -> bool:
    """Gate one legacy-build source. `migrate` (operator-approved dict) may
    register+approve unseen sources; otherwise default-deny."""
    if migrate and provenance.get_source(conn, source) is None:
        try:
            provenance.ensure_approved_source(
                conn, source,
                lawful_basis=migrate["lawful_basis"],
                retention_days=migrate["retention_days"],
                permitted_access=True,
                approved_by=migrate["approved_by"],
                expires_at=migrate.get("expires_at"),
                category=migrate.get("category", "legacy"))
        except (provenance.ProvenanceDenied, ValueError) as exc:
            # Invalid migration params (e.g. unknown lawful basis) deny the
            # source by default — never crash the build or half-approve it.
            print(f"skip source {source!r}: {exc}")
            return False
    return provenance.denial_reason(conn, source, now=now) is None


def from_inventory(conn, migrate=None, now=None) -> int:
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
    denied_sources: set[str] = set()
    for r in rows:
        if not r["title"]:
            continue
        source = r["source"] or "ibay"
        if not _may_ingest(conn, source, migrate, now=now):
            denied_sources.add(source)
            continue
        store.upsert_offer(
            conn,
            title=r["title"],
            price=r["price_mvr"],
            seller=r["seller_name"],
            location=r["location"],
            url=r["url"],
            source=source,
            condition=r["condition"],
        )
        n += 1
    if denied_sources:
        print(f"denied (source_not_approved): {sorted(denied_sources)}")
    src.close()
    return n


def from_app_data(conn, migrate=None, now=None) -> int:
    if not APP_DATA.exists():
        print(f"skip: {APP_DATA} not found")
        return 0
    raw = APP_DATA.read_text()
    data = json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
    if not _may_ingest(conn, "app_data", migrate, now=now):
        print("denied (source_not_approved): ['app_data']")
        return 0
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
    ap.add_argument("--lawful-basis", help="With --approved-by/--retention-days/--permitted-access: migrate legacy sources")
    ap.add_argument("--retention-days", type=int)
    ap.add_argument("--permitted-access", action="store_true")
    ap.add_argument("--approved-by", help="Named operator approving legacy sources encountered")
    ap.add_argument("--expires-at")
    ap.add_argument("--category", default="legacy", choices=sorted(provenance.CATEGORIES), help="Source category recorded in the registry")
    args = ap.parse_args()
    migrate = None
    if args.approved_by:
        if not (args.lawful_basis and args.retention_days and args.permitted_access):
            ap.error("--approved-by requires --lawful-basis, --retention-days and --permitted-access")
        migrate = {"lawful_basis": args.lawful_basis,
                   "retention_days": args.retention_days,
                   "approved_by": args.approved_by,
                   "expires_at": args.expires_at, "category": args.category}

    if args.fresh and store.DEFAULT_DB.exists():
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(store.DEFAULT_DB) + suffix)
            if p.exists():
                p.unlink()

    conn = store.connect()
    store.init_db(conn)

    a = from_inventory(conn, migrate=migrate)
    b = from_app_data(conn, migrate=migrate)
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
