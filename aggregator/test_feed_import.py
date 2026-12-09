"""Tests for the seller-submitted feed importer (aggregator/feed_import.py).

Runs: python3 test_feed_import.py
Uses temp SQLite DBs — no network, no scraping.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import provenance  # noqa: E402
import store  # noqa: E402
import feed_import  # noqa: E402


def _approve(conn, source="seller_feed"):
    rec = provenance.register_source(
        source=source, lawful_basis="contract", retention_days=180,
        permitted_access=True)
    provenance.register_approved_source(
        conn, provenance.approve_source(rec, approved_by="ops_lead"))


def fresh() -> Path:
    db = Path(tempfile.mkdtemp()) / "feed.db"
    conn = store.connect(db)
    store.init_db(conn)
    _approve(conn)  # ingestion is default-deny: happy paths need an approved source
    conn.close()
    return db


def write_csv(path: Path, rows: list[dict], header: list[str] | None = None) -> None:
    header = header or ["title", "price_mvr", "seller", "island", "url", "condition", "location", "source"]
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        for r in rows:
            w.writerow(r)


import csv  # noqa: E402


def test_csv_import_happy_path() -> None:
    db = fresh()
    p = Path(tempfile.mkdtemp()) / "feed.csv"
    write_csv(p, [
        {"title": "Daikin 12,000 BTU Split AC", "price_mvr": "6500", "seller": "CoolTech", "island": "Hulhumalé"},
        {"title": "LG Window AC", "price_mvr": "", "seller": "HomeMart", "island": "Hulhumalé"},
    ])
    conn = store.connect(db)
    store.init_db(conn)
    result = feed_import.import_csv_feed(conn, p, source="seller_feed")
    conn.close()
    assert result["imported"] == 2, result
    assert result["skipped"] == 0, result
    assert result["format"] == "csv"


def test_csv_import_skips_missing_title() -> None:
    db = fresh()
    p = Path(tempfile.mkdtemp()) / "feed.csv"
    write_csv(p, [
        {"title": "", "price_mvr": "100", "seller": "X"},
        {"title": "Real Item", "price_mvr": "200", "seller": "Y"},
    ])
    conn = store.connect(db)
    store.init_db(conn)
    result = feed_import.import_csv_feed(conn, p)
    conn.close()
    assert result["imported"] == 1, result
    assert result["skipped"] == 1, result


def test_csv_price_not_listed_stays_null() -> None:
    db = fresh()
    p = Path(tempfile.mkdtemp()) / "feed.csv"
    write_csv(p, [{"title": "Unpriced Item", "price_mvr": "", "seller": "X"}])
    conn = store.connect(db)
    store.init_db(conn)
    feed_import.import_csv_feed(conn, p)
    row = conn.execute("SELECT price_mvr, price_status FROM offers LIMIT 1").fetchone()
    conn.close()
    assert row["price_mvr"] is None, row
    assert row["price_status"] == "not_listed", row


def test_json_import_happy_path() -> None:
    db = fresh()
    p = Path(tempfile.mkdtemp()) / "feed.json"
    p.write_text(json.dumps([
        {"title": "Sony WH-1000XM5", "price_mvr": 9000, "seller": "AudioShop"},
        {"title": "Unpriced", "price_mvr": None, "seller": "Y"},
    ]))
    conn = store.connect(db)
    store.init_db(conn)
    result = feed_import.import_json_feed(conn, p)
    conn.close()
    assert result["imported"] == 2, result
    assert result["format"] == "json"


def test_json_import_wrapped_products_key() -> None:
    db = fresh()
    p = Path(tempfile.mkdtemp()) / "feed.json"
    p.write_text(json.dumps({"products": [{"title": "Wrapped Item", "price_mvr": 500}]}))
    conn = store.connect(db)
    store.init_db(conn)
    result = feed_import.import_json_feed(conn, p)
    conn.close()
    assert result["imported"] == 1, result


def test_unsupported_format() -> None:
    db = fresh()
    p = Path(tempfile.mkdtemp()) / "feed.txt"
    p.write_text("not a feed")
    conn = store.connect(db)
    store.init_db(conn)
    result = feed_import.import_feed(conn, p)
    conn.close()
    assert result["imported"] == 0
    assert result["errors"]


def test_duplicates_are_upserts_not_duplicates() -> None:
    db = fresh()
    p = Path(tempfile.mkdtemp()) / "feed.csv"
    write_csv(p, [
        {"title": "Same Item", "price_mvr": "100", "seller": "Shop A", "url": "http://example.com/1"},
        {"title": "Same Item", "price_mvr": "120", "seller": "Shop A", "url": "http://example.com/1"},
    ])
    conn = store.connect(db)
    store.init_db(conn)
    feed_import.import_csv_feed(conn, p)
    n = conn.execute("SELECT COUNT(*) FROM offers WHERE title_raw='Same Item'").fetchone()[0]
    conn.close()
    assert n == 1, f"expected 1 upserted offer, got {n}"


if __name__ == "__main__":
    import traceback

    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except Exception as e:
                fails += 1
                print(f"FAIL {name}: {e}")
                traceback.print_exc()
    sys.exit(1 if fails else 0)
