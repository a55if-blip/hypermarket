#!/usr/bin/env python3
"""CLI for the Mal.Div seller/price aggregator.

    python3 query.py stats
    python3 query.py search tcl
    python3 query.py product tcl::hdr10
    python3 query.py unpriced
    python3 query.py sellers
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import store  # noqa: E402


def mvr(x) -> str:
    return "—" if x is None else f"MVR {x:,.0f}"


def cmd_stats(conn, _):
    import json
    s = store.stats(conn)
    print(json.dumps(s, indent=2))
    if s["offers"]:
        print(f"\nunpriced share: {100*s['not_listed']/s['offers']:.0f}%")


def cmd_search(conn, args):
    rows = store.search_products(conn, args.q, args.limit)
    if not rows:
        print("no matches")
        return
    for r in rows:
        spread = ""
        if r["min_price"] is not None and r["max_price"] is not None:
            spread = f"{mvr(r['min_price'])}–{mvr(r['max_price'])}"
        else:
            spread = "price not listed"
        print(f"{r['offers']:>3} offers  {spread:<32} {r['canonical_name'][:52]}")
        print(f"          id: {r['signature']}")


def cmd_product(conn, args):
    p = store.product_by_signature(conn, args.signature)
    if p is None:
        print(f"unknown product id: {args.signature}")
        return
    sp = store.price_spread(conn, p["id"])
    print(f"{p['canonical_name']}")
    print(f"brand: {p['brand']}   id: {p['signature']}")
    print(f"{sp['n']} offers · {sp['priced']} priced · {sp['unpriced']} with NO price")
    if sp.get("spread_mvr") is not None:
        print(f"range {mvr(sp['lo'])}–{mvr(sp['hi'])}  spread {mvr(sp['spread_mvr'])}")
    print()
    for o in store.offers_for_product(conn, p["id"]):
        seller = o["seller_name"]
        tag = "" if o["seller_status"] == "known" else "  (seller not stated)"
        price = mvr(o["price_mvr"]) if o["price_status"] == "listed" else "PRICE NOT LISTED"
        print(f"  {price:<18} {seller:<20} {o['location'] or '—'}{tag}")
        print(f"    {o['title_raw'][:70]}")


def cmd_unpriced(conn, args):
    rows = store.unpriced_offers(conn, args.limit)
    print(f"Listings where the seller is offering the item but the price is NOT listed ({len(rows)}):\n")
    for o in rows:
        seller = o["seller_name"]
        tag = "" if o["seller_status"] == "known" else " (not stated)"
        print(f"  {o['canonical_name'][:48]:<50} seller: {seller}{tag}")
        print(f"    {o['title_raw'][:72]}")


def cmd_sellers(conn, _):
    rows = conn.execute(
        "SELECT s.name, s.status, COUNT(o.id) n,"
        " SUM(CASE WHEN o.price_status='not_listed' THEN 1 ELSE 0 END) unpriced"
        " FROM sellers s LEFT JOIN offers o ON o.seller_id=s.id"
        " GROUP BY s.id ORDER BY n DESC"
    ).fetchall()
    for r in rows:
        tag = "" if r["status"] == "known" else "  (identity not stated)"
        print(f"{r['n']:>4} offers  {r['unpriced']:>3} unpriced  {r['name']}{tag}")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("stats")
    p = sub.add_parser("search"); p.add_argument("q"); p.add_argument("--limit", type=int, default=20)
    p = sub.add_parser("product"); p.add_argument("signature")
    p = sub.add_parser("unpriced"); p.add_argument("--limit", type=int, default=40)
    sub.add_parser("sellers")

    args = ap.parse_args()
    conn = store.connect()
    try:
        {"stats": cmd_stats, "search": cmd_search, "product": cmd_product,
         "unpriced": cmd_unpriced, "sellers": cmd_sellers}[args.cmd](conn, args)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
