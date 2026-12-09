"""Phase 3: Lawful seller-submitted CSV/JSON feed ingestion for Mal.Div.

Normalizes seller-submitted goods and service offerings directly into
aggregator.db without scraping login-walled platforms or fabricating
missing prices/sellers/islands.
"""

from __future__ import annotations

import csv
import io
import sqlite3
from typing import Any

import provenance
import store


def _parse_price(raw: Any) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw) if raw > 0 else None
    text = str(raw).strip()
    if not text or text.lower() in ("null", "none", "n/a", "not_listed", "ask", "ask price"):
        return None
    try:
        val = float(text.replace(",", ""))
        return val if val > 0 else None
    except ValueError:
        return None


def _clean_opt(raw: Any) -> str | None:
    if raw is None:
        return None
    text = str(raw).strip()
    return text if text else None


def ingest_seller_items(
    conn: sqlite3.Connection,
    items: list[dict[str, Any]],
    default_source: str = "seller_feed",
    source_record: provenance.SourceRecord | None = None,
    now: str | None = None,
) -> dict[str, Any]:
    """Ingest seller items. Default-deny: each item's source must be an
    approved, unexpired persistent registry row (a supplied `source_record`
    is never authoritative — register first via the audited paths); denied
    items write nothing and are reported as `source_not_approved`."""
    results: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    goods_count = 0
    services_count = 0

    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append({"index": idx, "error": "item_must_be_object"})
            continue

        title = _clean_opt(item.get("title") or item.get("name"))
        if not title:
            errors.append({"index": idx, "error": "missing_title"})
            continue

        kind = (_clean_opt(item.get("kind")) or "good").lower()
        price = _parse_price(item.get("price") if "price" in item else item.get("price_mvr"))
        seller = _clean_opt(item.get("seller") or item.get("provider"))
        island = _clean_opt(item.get("island") or item.get("location"))
        url = _clean_opt(item.get("url"))
        source = _clean_opt(item.get("source")) or default_source

        denial = provenance.denial_reason(
            conn, source, source_record=source_record, now=now)
        if denial is not None:
            errors.append({"index": idx, "error": "source_not_approved",
                           "source": source, "reason": denial})
            continue

        if kind == "service":
            scope = _clean_opt(item.get("scope") or item.get("service_scope")) or "general"
            pid = store.upsert_service_provider(
                conn,
                name=seller,
                scope=scope,
                island=island,
                atoll=_clean_opt(item.get("atoll")),
                contact_mobile=_clean_opt(item.get("contact_mobile")),
                contact_email=_clean_opt(item.get("contact_email")),
                typical_rate_mvr=price,
                profile_url=url,
                source=source,
                source_record=source_record,
            )
            res = store.upsert_service_offering(
                conn,
                provider_id=pid,
                service_scope=scope,
                title=title,
                price=price,
                island=island,
                url=url,
                source=source,
                source_record=source_record,
            )
            services_count += 1
            results.append({"kind": "service", **res})
        else:
            res = store.upsert_offer(
                conn,
                title=title,
                price=price,
                seller=seller,
                location=island,
                url=url,
                source=source,
                condition=_clean_opt(item.get("condition")),
                source_record=source_record,
            )
            goods_count += 1
            results.append({"kind": "good", **res})

    return {
        "ingested": len(results),
        "goods": goods_count,
        "services": services_count,
        "errors": errors,
        "results": results,
    }


def ingest_csv_text(
    conn: sqlite3.Connection,
    csv_text: str,
    default_source: str = "seller_csv",
    source_record: provenance.SourceRecord | None = None,
    now: str | None = None,
) -> dict[str, Any]:
    """Parse CSV text with header row and ingest into aggregator.db."""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    items = [dict(row) for row in reader]
    return ingest_seller_items(
        conn, items, default_source=default_source,
        source_record=source_record, now=now)
