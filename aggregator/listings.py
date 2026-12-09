"""Unified canonical listing contract for goods + services (Priority 3).

One read shape over the existing `offers` / `service_offerings` tables (see
docs/superpowers/specs/2026-12-08-canonical-listing-contract-design.md).
Non-destructive: no merged table, no backfill. Unknowns stay explicit
(price NULL + `not_listed`, island None, seller status `not_stated`) — never
fabricated. The same UNION is published as the `canonical_listings` SQL view.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

KINDS = ("good", "service")

_GOODS_SQL = """
SELECT 'good:' || o.id          AS listing_id,
       'good'                   AS kind,
       o.id                     AS record_id,
       o.title_raw              AS title,
       o.price_mvr              AS price_mvr,
       o.price_status           AS price_status,
       s.name                   AS seller_name,
       s.status                 AS seller_status,
       o.island                 AS island,
       NULL                     AS atoll,
       o.url                    AS url,
       o.source                 AS source,
       o.observed_at            AS observed_at,
       o.condition              AS condition,
       NULL                     AS scope,
       o.product_id             AS subject_id,
       p.canonical_name         AS subject_name,
       p.brand                  AS brand,
       o.location               AS location,
       NULL                     AS typical_rate_mvr,
       NULL                     AS contact_mobile,
       NULL                     AS contact_email,
       o.product_id             AS product_id,
       NULL                     AS provider_id
  FROM offers o
  JOIN sellers s ON s.id = o.seller_id
  JOIN products p ON p.id = o.product_id
"""

_SERVICES_SQL = """
SELECT 'service:' || o.id       AS listing_id,
       'service'                AS kind,
       o.id                     AS record_id,
       o.title_raw              AS title,
       o.price_mvr              AS price_mvr,
       o.price_status           AS price_status,
       pr.name                  AS seller_name,
       pr.status                AS seller_status,
       COALESCE(o.island, pr.island) AS island,
       pr.atoll                 AS atoll,
       o.url                    AS url,
       o.source                 AS source,
       o.observed_at            AS observed_at,
       NULL                     AS condition,
       o.service_scope          AS scope,
       pr.id                    AS subject_id,
       pr.name                  AS subject_name,
       NULL                     AS brand,
       NULL                     AS location,
       pr.typical_rate_mvr      AS typical_rate_mvr,
       pr.contact_mobile        AS contact_mobile,
       pr.contact_email         AS contact_email,
       NULL                     AS product_id,
       pr.id                    AS provider_id
  FROM service_offerings o
  JOIN service_providers pr ON pr.id = o.provider_id
"""

UNION_SQL = f"{_GOODS_SQL}\nUNION ALL\n{_SERVICES_SQL}"

_ORDER_SQL = (
    "ORDER BY (price_status = 'listed') DESC, price_mvr ASC,"
    " observed_at DESC, listing_id ASC"
)


@dataclass(frozen=True)
class CanonicalListing:
    listing_id: str
    kind: str
    title: str
    price_mvr: float | None
    price_status: str
    seller_name: str | None
    seller_status: str | None
    island: str | None
    atoll: str | None
    url: str | None
    source: str | None
    observed_at: str | None
    condition: str | None
    scope: str | None
    subject_id: str | None
    subject_name: str | None
    brand: str | None
    extras: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "listing_id": self.listing_id,
            "kind": self.kind,
            "title": self.title,
            "price_mvr": self.price_mvr,
            "price_status": self.price_status,
            "seller_name": self.seller_name,
            "seller_status": self.seller_status,
            "island": self.island,
            "atoll": self.atoll,
            "url": self.url,
            "source": self.source,
            "observed_at": self.observed_at,
            "condition": self.condition,
            "scope": self.scope,
            "subject_id": self.subject_id,
            "subject_name": self.subject_name,
            "brand": self.brand,
            "extras": dict(self.extras),
        }


def _rows(cur) -> list[dict]:
    cols = [d[0] for d in cur.description] if cur.description else []
    out = []
    for row in cur.fetchall():
        if hasattr(row, "keys"):
            out.append({k: row[k] for k in row.keys()})
        else:
            out.append(dict(zip(cols, tuple(row))))
    return out


def _to_listing(r: dict) -> CanonicalListing:
    if r["kind"] == "service":
        extras = {
            "provider_id": r.get("provider_id"),
            "typical_rate_mvr": r.get("typical_rate_mvr"),
            "contact_mobile": r.get("contact_mobile"),
            "contact_email": r.get("contact_email"),
        }
    else:
        extras = {
            "product_id": r.get("product_id"),
            "location": r.get("location"),
        }
    extras = {k: v for k, v in extras.items() if v is not None}
    return CanonicalListing(
        listing_id=r["listing_id"],
        kind=r["kind"],
        title=r["title"],
        price_mvr=r["price_mvr"],
        price_status=r["price_status"],
        seller_name=r.get("seller_name"),
        seller_status=r.get("seller_status"),
        island=r.get("island"),
        atoll=r.get("atoll"),
        url=r.get("url"),
        source=r.get("source"),
        observed_at=r.get("observed_at"),
        condition=r.get("condition"),
        scope=r.get("scope"),
        subject_id=r.get("subject_id"),
        subject_name=r.get("subject_name"),
        brand=r.get("brand"),
        extras=extras,
    )


def ensure_canonical_view(conn: sqlite3.Connection) -> None:
    conn.execute(f"CREATE VIEW IF NOT EXISTS canonical_listings AS {UNION_SQL}")


def list_listings(
    conn: sqlite3.Connection,
    q: str = "",
    kind: str | None = None,
    island: str | None = None,
    max_mvr: float | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[CanonicalListing]:
    """Canonical listings matching the filters, deterministically ordered.

    `max_mvr` excludes only listed prices above the cap; `not_listed` rows
    (unknown price) are retained — unknown is not over-budget.
    """
    if kind is not None and kind not in KINDS:
        raise ValueError(f"unknown listing kind: {kind!r} (expected one of {KINDS})")
    if limit < 0 or offset < 0:
        raise ValueError("limit and offset must be non-negative")

    where: list[str] = []
    params: list = []
    if kind is not None:
        where.append("kind = ?")
        params.append(kind)
    if island:
        where.append("island = ?")
        params.append(island)
    if max_mvr is not None:
        where.append("NOT (price_status = 'listed' AND price_mvr > ?)")
        params.append(float(max_mvr))
    if q:
        like = f"%{q.lower()}%"
        where.append(
            "(LOWER(title) LIKE ? OR LOWER(COALESCE(seller_name,'')) LIKE ?"
            " OR LOWER(COALESCE(subject_name,'')) LIKE ?"
            " OR LOWER(COALESCE(scope,'')) LIKE ?"
            " OR LOWER(COALESCE(brand,'')) LIKE ?)"
        )
        params.extend([like] * 5)

    sql = f"SELECT * FROM ({UNION_SQL})"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += f" {_ORDER_SQL} LIMIT ? OFFSET ?"
    params.extend([int(limit), int(offset)])
    return [_to_listing(r) for r in _rows(conn.execute(sql, params))]


def get_listing(conn: sqlite3.Connection, listing_id: str) -> CanonicalListing | None:
    """Fetch one listing by canonical id (`good:…`/`service:…`) or bare record id."""
    if not listing_id:
        return None
    cur = conn.execute(
        f"SELECT * FROM ({UNION_SQL}) WHERE listing_id = ? OR record_id = ?"
        f" ORDER BY (listing_id = ?) DESC LIMIT 1",
        (listing_id, listing_id, listing_id),
    )
    rows = _rows(cur)
    return _to_listing(rows[0]) if rows else None
