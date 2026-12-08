"""Produce a seller's full catalog as displayable events.

Reads every goods offer for one or more sellers from aggregator.db, keeps an
unlisted price as `not listed` (never inventing a number), and can emit one
event per item to the Zero Wazan topic `maldiv.live.seller.catalog` so a live
room or dashboard can display the seller's whole shelf.

Usage:
    python3 catalog_producer.py --db ../aggregator/aggregator.db --seller Dhivo
    python3 catalog_producer.py --db ../aggregator/aggregator.db --emit --json
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

TOPIC = "maldiv.live.seller.catalog"


def _money(price_mvr: float | None, price_status: str) -> str:
    if price_status != "listed" or price_mvr is None:
        return "not listed"
    return f"MVR {price_mvr:,.2f}"


def resolve_seller(conn: sqlite3.Connection, name_or_id: str) -> str | None:
    row = conn.execute(
        "SELECT id FROM sellers WHERE id = ?1 OR lower(name) = lower(?1) LIMIT 1",
        (name_or_id.strip(),),
    ).fetchone()
    return row[0] if row else None


def seller_items(conn: sqlite3.Connection, seller_ids: list[str] | None = None) -> list[dict]:
    """Every goods offer for the given sellers (all sellers when None)."""
    sql = """
        SELECT o.id, o.seller_id, s.name AS seller_name, p.canonical_name,
               o.title_raw, o.price_mvr, o.price_status, o.condition,
               o.island, o.url, o.source, o.observed_at
          FROM offers o
          JOIN products p ON p.id = o.product_id
          JOIN sellers s ON s.id = o.seller_id
    """
    params: list[str] = []
    if seller_ids is not None:
        if not seller_ids:
            return []
        sql += " WHERE o.seller_id IN (%s)" % ",".join("?" * len(seller_ids))
        params = list(seller_ids)
    sql += " ORDER BY s.name, p.canonical_name, o.id"
    items = []
    for row in conn.execute(sql, params):
        (offer_id, seller_id, seller_name, product, title, price, status,
         condition, island, url, source, observed_at) = row
        items.append({
            "kind": "goods",
            "offer_id": offer_id,
            "seller_id": seller_id,
            "seller_name": seller_name,
            "product": product,
            "title": title,
            "price_mvr": price,
            "price_status": status,
            "price_label": _money(price, status),
            "condition": condition,
            "island": island,
            "url": url,
            "source": source,
            "observed_at": observed_at,
        })
    return items


def resolve_provider(conn: sqlite3.Connection, name_or_id: str) -> str | None:
    row = conn.execute(
        "SELECT id FROM service_providers WHERE id = ?1 OR lower(name) = lower(?1) LIMIT 1",
        (name_or_id.strip(),),
    ).fetchone()
    return row[0] if row else None


def provider_items(conn: sqlite3.Connection, provider_ids: list[str] | None = None) -> list[dict]:
    """Every service offering for the given providers (all providers when None)."""
    sql = """
        SELECT o.id, o.provider_id, p.name, o.service_scope, o.title_raw,
               o.price_mvr, o.price_status, o.island, o.url, o.source, o.observed_at
          FROM service_offerings o
          JOIN service_providers p ON p.id = o.provider_id
    """
    params: list[str] = []
    if provider_ids is not None:
        if not provider_ids:
            return []
        sql += " WHERE o.provider_id IN (%s)" % ",".join("?" * len(provider_ids))
        params = list(provider_ids)
    sql += " ORDER BY p.name, o.service_scope, o.id"
    items = []
    for row in conn.execute(sql, params):
        (offering_id, provider_id, provider_name, scope, title, price, status,
         island, url, source, observed_at) = row
        items.append({
            "kind": "service",
            "offer_id": offering_id,
            "seller_id": provider_id,
            "seller_name": provider_name,
            "product": scope,
            "title": title,
            "price_mvr": price,
            "price_status": status,
            "price_label": _money(price, status),
            "condition": None,
            "island": island,
            "url": url,
            "source": source,
            "observed_at": observed_at,
        })
    return items


def to_event(item: dict) -> dict:
    return {
        "topic": TOPIC,
        "event_id": f"catalog:{item['offer_id']}",
        "occurred_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "payload": item,
    }


def produce(conn: sqlite3.Connection, append_fn, *, seller_ids: list[str] | None = None,
            provider_ids: list[str] | None = None, include_goods: bool = True,
            include_services: bool = True) -> int:
    items: list[dict] = []
    if include_goods:
        items += seller_items(conn, seller_ids)
    if include_services:
        items += provider_items(conn, provider_ids)
    for item in items:
        append_fn(TOPIC, to_event(item))
    return len(items)


def render(items: list[dict]) -> str:
    lines = []
    for item in items:
        island = item["island"] or "island not stated"
        lines.append(
            f"{item['price_label']:>14}  {item['title'][:70]}"
            f"  [{item['seller_name']} · {island}]"
        )
    return "\n".join(lines)


def kernel_append():
    """The Zero Wazan kernel's JSONL topic sink, imported from the repo."""
    kernel_dir = Path(__file__).resolve().parents[1] / "zero-wazan-kernel"
    sys.path.insert(0, str(kernel_dir))
    from stream_server import _append_jsonl  # noqa: PLC0415

    return _append_jsonl


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="aggregator.db path")
    parser.add_argument("--seller", action="append", default=[],
                        help="seller id or name; repeatable; default all")
    parser.add_argument("--provider", action="append", default=[],
                        help="service provider id or name; repeatable; default all")
    parser.add_argument("--emit", action="store_true", help="append to the kernel topic")
    parser.add_argument("--json", action="store_true", help="print JSON instead of a table")
    args = parser.parse_args(argv)

    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    try:
        seller_ids = None
        if args.seller:
            seller_ids = []
            for name in args.seller:
                resolved = resolve_seller(conn, name)
                if resolved is None:
                    print(f"unknown seller: {name}", file=sys.stderr)
                    return 2
                seller_ids.append(resolved)
        provider_ids = None
        if args.provider:
            provider_ids = []
            for name in args.provider:
                resolved = resolve_provider(conn, name)
                if resolved is None:
                    print(f"unknown service provider: {name}", file=sys.stderr)
                    return 2
                provider_ids.append(resolved)
        scoped = bool(args.seller or args.provider)
        include_goods = not scoped or bool(args.seller)
        include_services = not scoped or bool(args.provider)
        items: list[dict] = []
        if include_goods:
            items += seller_items(conn, seller_ids)
        if include_services:
            items += provider_items(conn, provider_ids)
        if args.emit:
            produce(conn, kernel_append(), seller_ids=seller_ids, provider_ids=provider_ids,
                    include_goods=include_goods, include_services=include_services)
    finally:
        conn.close()

    if args.json:
        print(json.dumps(items, indent=2, ensure_ascii=False))
    else:
        print(render(items))
    print(f"\n{len(items)} item(s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
