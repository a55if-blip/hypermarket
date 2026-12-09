"""Data layer for the seller/price aggregator."""

from __future__ import annotations

import hashlib
import os
import re
import uuid
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import normalize as nz
import provenance

HERE = Path(__file__).parent
DEFAULT_DB = Path(os.environ.get("AGGREGATOR_DB", HERE / "aggregator.db"))
SCHEMA = HERE / "schema.sql"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path: Path | str = DEFAULT_DB) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA.read_text())


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (s or "").lower()).strip("_")[:60] or "unknown"


def offer_id(source: str, url: str | None, title: str, seller: str | None = None) -> str:
    # Seller is part of the identity: two shops listing the same title are two
    # distinct offers, not one row overwriting the other.
    key = f"{source}|{url or ''}|{(seller or '')}|{title}"
    return "off_" + hashlib.sha1(key.encode()).hexdigest()[:16]


# --------------------------------------------------------------------------- #
# Writes
# --------------------------------------------------------------------------- #

def upsert_seller(conn, name: str | None, island: str | None = None,
                  profile_url: str | None = None) -> str:
    status = nz.seller_status(name)
    display = (name or "Not stated").strip()
    sid = "not_stated" if status == "not_stated" else slug(display)
    conn.execute(
        "INSERT INTO sellers (id,name,status,island,profile_url,first_seen,last_seen)"
        " VALUES (?,?,?,?,?,?,?)"
        " ON CONFLICT(id) DO UPDATE SET last_seen=excluded.last_seen,"
        " island=COALESCE(excluded.island,sellers.island)",
        (sid, display, status, island, profile_url, now_iso(), now_iso()),
    )
    return sid


def upsert_product(conn, title: str) -> tuple[str, str]:
    brand, sig = nz.signature(title)
    conn.execute(
        "INSERT INTO products (id,brand,canonical_name,signature,created_at)"
        " VALUES (?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
        (sig, brand, nz.canonical_name(title), sig, now_iso()),
    )
    return sig, brand


def _require_source(conn, source: str, source_record=None) -> None:
    """Central persistence-boundary gate (Phase 3): writes need a persistent
    approved, unexpired registry source. No bypass switch — a caller-supplied
    record is never authoritative; internal callers must register+approve
    their source first (audited in `source_events`)."""
    provenance.require_ingestible(conn, source, source_record=source_record)


def upsert_offer(conn, *, title: str, price: float | None, seller: str | None,
                 location: str | None = None, url: str | None = None,
                 source: str = "ibay", condition: str | None = None,
                 source_record=None) -> dict:
    _require_source(conn, source, source_record)
    pid, brand = upsert_product(conn, title)
    sid = upsert_seller(conn, seller, island=location)
    oid = offer_id(source, url, title, seller)
    ps = nz.price_status(price)
    price_val = None if ps == "not_listed" else float(price)

    conn.execute(
        "INSERT INTO offers (id,product_id,seller_id,title_raw,price_mvr,price_status,"
        "condition,location,island,url,source,observed_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(id) DO UPDATE SET price_mvr=excluded.price_mvr,"
        " price_status=excluded.price_status, observed_at=excluded.observed_at",
        (oid, pid, sid, title, price_val, ps, condition, location, location,
         url, source, now_iso()),
    )
    conn.execute(
        "INSERT INTO price_snapshots (id,offer_id,price_mvr,price_status,observed_at)"
        " VALUES (?,?,?,?,?)",
        (f"snap_{oid}_{uuid.uuid4().hex[:10]}", oid, price_val, ps, now_iso()),
    )
    return {"offer_id": oid, "product_id": pid, "seller_id": sid,
            "price_status": ps, "brand": brand}


# --------------------------------------------------------------------------- #
# Reads
# --------------------------------------------------------------------------- #

def search_products(conn, q: str, limit: int = 20) -> list[sqlite3.Row]:
    like = f"%{q.lower()}%"
    return conn.execute(
        "SELECT p.*, COUNT(o.id) AS offers,"
        " SUM(CASE WHEN o.price_status='listed' THEN 1 ELSE 0 END) AS priced,"
        " SUM(CASE WHEN o.price_status='not_listed' THEN 1 ELSE 0 END) AS unpriced,"
        " MIN(CASE WHEN o.price_status='listed' THEN o.price_mvr END) AS min_price,"
        " MAX(CASE WHEN o.price_status='listed' THEN o.price_mvr END) AS max_price"
        " FROM products p LEFT JOIN offers o ON o.product_id=p.id"
        " WHERE LOWER(p.canonical_name) LIKE ? OR p.signature LIKE ?"
        " GROUP BY p.id ORDER BY offers DESC, p.canonical_name LIMIT ?",
        (like, like, limit),
    ).fetchall()


def offers_for_product(conn, product_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT o.*, s.name AS seller_name, s.status AS seller_status"
        " FROM offers o JOIN sellers s ON s.id=o.seller_id"
        " WHERE o.product_id=?"
        " ORDER BY (o.price_status='listed') DESC, o.price_mvr ASC, s.name",
        (product_id,),
    ).fetchall()


def product_by_signature(conn, sig: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM products WHERE id=?", (sig,)).fetchone()


def unpriced_offers(conn, limit: int = 100) -> list[sqlite3.Row]:
    """Every listing where someone is selling but the price is not stated."""
    return conn.execute(
        "SELECT o.*, s.name AS seller_name, s.status AS seller_status,"
        " p.canonical_name, p.brand"
        " FROM offers o"
        " JOIN sellers s ON s.id=o.seller_id"
        " JOIN products p ON p.id=o.product_id"
        " WHERE o.price_status='not_listed'"
        " ORDER BY p.canonical_name LIMIT ?",
        (limit,),
    ).fetchall()


def price_spread(conn, product_id: str) -> dict:
    row = conn.execute(
        "SELECT COUNT(*) n,"
        " SUM(CASE WHEN price_status='listed' THEN 1 ELSE 0 END) priced,"
        " SUM(CASE WHEN price_status='not_listed' THEN 1 ELSE 0 END) unpriced,"
        " MIN(CASE WHEN price_status='listed' THEN price_mvr END) lo,"
        " MAX(CASE WHEN price_status='listed' THEN price_mvr END) hi"
        " FROM offers WHERE product_id=?",
        (product_id,),
    ).fetchone()
    d = dict(row)
    lo, hi = d.get("lo"), d.get("hi")
    d["spread_mvr"] = round(hi - lo, 2) if lo is not None and hi is not None else None
    return d


def stats(conn) -> dict:
    g = lambda q: conn.execute(q).fetchone()[0]  # noqa: E731
    return {
        "products": g("SELECT COUNT(*) FROM products"),
        "sellers": g("SELECT COUNT(*) FROM sellers"),
        "known_sellers": g("SELECT COUNT(*) FROM sellers WHERE status='known'"),
        "offers": g("SELECT COUNT(*) FROM offers"),
        "priced": g("SELECT COUNT(*) FROM offers WHERE price_status='listed'"),
        "not_listed": g("SELECT COUNT(*) FROM offers WHERE price_status='not_listed'"),
    }


# ---------------------------------------------------------------------------
# Phase 2 — Service provider & offering store (unified goods + services hub)
# ---------------------------------------------------------------------------

def upsert_service_provider(conn, name: str | None, scope: str | None = None,
                            island: str | None = None, atoll: str | None = None,
                            contact_mobile: str | None = None,
                            contact_email: str | None = None,
                            typical_rate_mvr: float | None = None,
                            profile_url: str | None = None,
                            source: str = "seller_feed",
                            source_record=None) -> str:
    """Insert or update a service provider. Returns the provider id.

    Gated like every other store write: `source` must be an approved,
    unexpired persistent registry source (a supplied record is never
    authoritative)."""
    _require_source(conn, source, source_record)
    status = nz.seller_status(name)
    display = (name or "Not stated").strip()
    sid = "not_stated" if status == "not_stated" else slug(display)
    conn.execute(
        "INSERT INTO service_providers (id,name,status,scope,island,atoll,"
        " contact_mobile,contact_email,typical_rate_mvr,profile_url,"
        " first_seen,last_seen)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(id) DO UPDATE SET last_seen=excluded.last_seen,"
        " scope=COALESCE(excluded.scope,service_providers.scope),"
        " island=COALESCE(excluded.island,service_providers.island),"
        " typical_rate_mvr=COALESCE(excluded.typical_rate_mvr,service_providers.typical_rate_mvr)",
        (sid, display, status, scope, island, atoll,
         contact_mobile, contact_email, typical_rate_mvr, profile_url,
         now_iso(), now_iso()),
    )
    return sid


def upsert_service_offering(conn, *, provider_id: str, service_scope: str,
                            title: str, price: float | None,
                            island: str | None = None,
                            url: str | None = None,
                            source: str = "seller_feed",
                            source_record=None) -> dict:
    """Insert or update a service offering. Returns offer info dict."""
    _require_source(conn, source, source_record)
    oid = "so_" + hashlib.sha1(
        f"{provider_id}|{service_scope}|{url or ''}|{title}".encode()
    ).hexdigest()[:16]
    ps = nz.price_status(price)
    price_val = None if ps == "not_listed" else float(price)

    conn.execute(
        "INSERT INTO service_offerings (id,provider_id,service_scope,title_raw,"
        " price_mvr,price_status,island,url,source,observed_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(id) DO UPDATE SET price_mvr=excluded.price_mvr,"
        " price_status=excluded.price_status, observed_at=excluded.observed_at",
        (oid, provider_id, service_scope, title, price_val, ps,
         island, url, source, now_iso()),
    )
    return {"offering_id": oid, "provider_id": provider_id,
            "service_scope": service_scope, "price_status": ps}


def search_services(conn, q: str, island: Optional[str] = None,
                    scope: Optional[str] = None,
                    max_rate_mvr: Optional[float] = None,
                    limit: int = 20) -> list[sqlite3.Row]:
    """Search service providers/offerings by keyword, island, scope, and max rate."""
    like = f"%{q.lower()}%"
    sql = """
        SELECT p.id AS provider_id, p.name AS provider_name, p.status AS provider_status,
               p.scope, p.island, p.atoll, p.contact_mobile, p.contact_email,
               p.typical_rate_mvr,
               o.id AS offering_id, o.title_raw, o.price_mvr, o.price_status,
               o.island AS offering_island, o.url, o.source, o.observed_at
        FROM service_providers p
        JOIN service_offerings o ON o.provider_id = p.id
        WHERE (LOWER(o.title_raw) LIKE ? OR LOWER(p.scope) LIKE ? OR LOWER(p.name) LIKE ?)
    """
    params: list = [like, like, like]
    if island:
        sql += " AND (p.island = ? OR o.island = ?)"
        params.extend([island, island])
    if scope:
        sql += " AND p.scope = ?"
        params.append(scope)
    if max_rate_mvr is not None:
        sql += " AND (p.typical_rate_mvr <= ? OR o.price_mvr <= ?)"
        params.extend([max_rate_mvr, max_rate_mvr])
    sql += " ORDER BY p.typical_rate_mvr ASC, o.price_mvr ASC LIMIT ?"
    params.append(limit)
    return conn.execute(sql, params).fetchall()


def unified_search(conn, q: str, island: Optional[str] = None,
                   max_mvr: Optional[float] = None,
                   limit: int = 20) -> dict:
    """Unified storefront search: goods side-by-side with services.

    Returns {"goods": [...], "services": [...]} where each entry is a
    normalized result row suitable for a single search results page.
    """
    # Goods side: use existing product search + price spread
    good_rows = search_products(conn, q, limit=limit)
    goods = []
    for r in good_rows:
        sp = price_spread(conn, r["id"])
        goods.append({
            "kind": "good",
            "id": r["id"],
            "title": r["canonical_name"],
            "brand": r["brand"],
            "seller_count": r["offers"],
            "priced": r["priced"],
            "unpriced": r["unpriced"],
            "min_price_mvr": sp.get("lo"),
            "max_price_mvr": sp.get("hi"),
            "spread_mvr": sp.get("spread_mvr"),
        })

    # Services side: use service search
    service_rows = search_services(conn, q, island=island,
                                   max_rate_mvr=max_mvr, limit=limit)
    services = []
    for r in service_rows:
        services.append({
            "kind": "service",
            "provider_id": r["provider_id"],
            "provider_name": r["provider_name"],
            "provider_status": r["provider_status"],
            "scope": r["scope"],
            "island": r["island"],
            "contact_mobile": r["contact_mobile"],
            "contact_email": r["contact_email"],
            "typical_rate_mvr": r["typical_rate_mvr"],
            "offering_id": r["offering_id"],
            "title": r["title_raw"],
            "price_mvr": r["price_mvr"],
            "price_status": r["price_status"],
            "url": r["url"],
        })

    # Apply max_mvr filter client-side for goods (price spread min)
    if max_mvr is not None:
        goods = [g for g in goods
                 if g["min_price_mvr"] is None or g["min_price_mvr"] <= max_mvr]

    return {
        "query": q,
        "island": island,
        "max_mvr": max_mvr,
        "goods": goods[:limit],
        "services": services[:limit],
        "goods_count": len(goods),
        "service_count": len(services),
    }
