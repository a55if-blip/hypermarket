"""Lawful seller-submitted feed importer for the Mal.Div aggregator.

Sellers submit their own CSV/JSON inventory feeds (self-updating, ToS-safe —
no scraping of login-walled social platforms). Each row is normalized through
store.upsert_offer so product signatures, price_status, seller status, island,
and MVR pricing follow the aggregator's truth-over-decoration rules.

CSV columns (header row required):
    title        (required)
    price_mvr    (optional; empty or non-numeric -> not_listed / null)
    seller       (optional)
    island       (optional)
    location     (optional)
    url          (optional)
    condition    (optional)
    source       (optional; overrides the default source label)

JSON: either a list of product objects with the same fields, or
{"products": [...]}.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import provenance  # noqa: E402
import store  # noqa: E402


def _parse_price(raw) -> float | None:
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return float(str(raw).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None


def _row_to_kwargs(row: dict, default_source: str) -> dict:
    return {
        "title": row.get("title", "").strip(),
        "price": _parse_price(row.get("price_mvr")),
        "seller": row.get("seller", "").strip() or None,
        "location": row.get("location", "").strip() or row.get("island", "").strip() or None,
        "url": row.get("url", "").strip() or None,
        "source": (row.get("source") or default_source).strip(),
        "condition": row.get("condition", "").strip() or None,
    }


def _gate(conn, row_source: str, source_record, now) -> str | None:
    return provenance.denial_reason(conn, row_source, source_record=source_record, now=now)


def import_csv_feed(conn, csv_path: Path | str, source: str = "seller_feed",
                    source_record=None, now=None) -> dict:
    """Import a seller CSV feed. Default-deny per row source (see provenance)."""
    path = Path(csv_path)
    imported = 0
    skipped = 0
    rejected = 0
    errors = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for lineno, row in enumerate(reader, start=2):
            title = (row.get("title") or "").strip()
            if not title:
                skipped += 1
                continue
            try:
                kwargs = _row_to_kwargs(row, source)
                denial = _gate(conn, kwargs["source"], source_record, now)
                if denial is not None:
                    rejected += 1
                    skipped += 1
                    errors.append({"line": lineno, "title": title,
                                   "error": "source_not_approved", "reason": denial})
                    continue
                store.upsert_offer(conn, **kwargs, source_record=source_record)
                imported += 1
            except Exception as exc:  # noqa: BLE001
                errors.append({"line": lineno, "title": title, "error": str(exc)})
                skipped += 1
    return {"imported": imported, "skipped": skipped, "rejected": rejected,
            "errors": errors, "source": source, "format": "csv"}


def import_json_feed(conn, json_path: Path | str, source: str = "seller_feed",
                     source_record=None, now=None) -> dict:
    """Import a seller JSON feed into aggregator.db. Returns import stats."""
    path = Path(json_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "products" in data:
        products = data["products"]
    elif isinstance(data, list):
        products = data
    else:
        return {"imported": 0, "skipped": 0, "errors": [{"error": "JSON must be a list or {\"products\": [...]}"}],
                "source": source, "format": "json"}

    imported = 0
    skipped = 0
    rejected = 0
    errors = []
    for idx, item in enumerate(products):
        if not isinstance(item, dict):
            skipped += 1
            continue
        title = (item.get("title") or "").strip()
        if not title:
            skipped += 1
            continue
        try:
            kwargs = _row_to_kwargs(item, source)
            denial = _gate(conn, kwargs["source"], source_record, now)
            if denial is not None:
                rejected += 1
                skipped += 1
                errors.append({"index": idx, "title": title,
                               "error": "source_not_approved", "reason": denial})
                continue
            store.upsert_offer(conn, **kwargs, source_record=source_record)
            imported += 1
        except Exception as exc:  # noqa: BLE001
            errors.append({"index": idx, "title": title, "error": str(exc)})
            skipped += 1
    return {"imported": imported, "skipped": skipped, "rejected": rejected,
            "errors": errors, "source": source, "format": "json"}


def import_feed(conn, feed_path: Path | str, source: str = "seller_feed",
                source_record=None, now=None) -> dict:
    """Auto-detect CSV or JSON and import a seller feed (default-deny gate)."""
    path = Path(feed_path)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return import_csv_feed(conn, path, source=source, source_record=source_record, now=now)
    if suffix == ".json":
        return import_json_feed(conn, path, source=source, source_record=source_record, now=now)
    return {"imported": 0, "skipped": 0, "rejected": 0,
            "errors": [{"error": f"unsupported feed format: {suffix}"}],
            "source": source, "format": "unknown"}


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Import a seller CSV/JSON feed into aggregator.db")
    ap.add_argument("feed", help="Path to seller feed (.csv or .json)")
    ap.add_argument("--source", default="seller_feed", help="Source label for imported offers")
    ap.add_argument("--db", default=str(store.DEFAULT_DB), help="Path to aggregator.db")
    ap.add_argument("--lawful-basis", help="Register+approve --source when also given with --approved-by/--retention-days/--permitted-access")
    ap.add_argument("--retention-days", type=int)
    ap.add_argument("--permitted-access", action="store_true")
    ap.add_argument("--approved-by", help="Named operator approving the source (requires the three flags above)")
    ap.add_argument("--expires-at", help="ISO approval expiry for --approved-by migration")
    ap.add_argument("--category", default="unknown", choices=sorted(provenance.CATEGORIES), help="Source category recorded in the registry")
    args = ap.parse_args()

    conn = store.connect(Path(args.db))
    store.init_db(conn)
    if args.approved_by:
        if not (args.lawful_basis and args.retention_days and args.permitted_access):
            ap.error("--approved-by requires --lawful-basis, --retention-days and --permitted-access")
        provenance.ensure_approved_source(
            conn, args.source, lawful_basis=args.lawful_basis,
            retention_days=args.retention_days, permitted_access=True,
            approved_by=args.approved_by, expires_at=args.expires_at, category=args.category)
    result = import_feed(conn, args.feed, source=args.source)
    conn.close()
    print(json.dumps(result, indent=2))
