"""
Push collected listings into the existing aggregator database.

Reuses aggregator/store.py so a scraped item and a legacy iBay item land in
the same schema, with the same product signatures and the same honest
'not_listed' price state. No second source of truth.
"""
from __future__ import annotations

import sys
from pathlib import Path

AGGREGATOR = Path(__file__).resolve().parent.parent.parent / "aggregator"
if str(AGGREGATOR) not in sys.path:
    sys.path.insert(0, str(AGGREGATOR))

import store as agg  # noqa: E402


def sync(items: list[dict], db_path: Path | str | None = None) -> dict:
    """Insert collected items. Returns counts; never raises on a bad row."""
    conn = agg.connect(db_path) if db_path else agg.connect()
    agg.init_db(conn)

    added = skipped = bad = 0
    for it in items:
        try:
            title = (it.get("name") or "").strip()
            if not title:
                bad += 1
                continue
            agg.upsert_offer(
                conn,
                title=title,
                price=it.get("price_mvr"),
                seller=it.get("seller"),
                location=it.get("category"),
                url=it.get("url"),
                source=it.get("source", "web"),
                condition=None,
            )
            added += 1
        except Exception as exc:                    # noqa: BLE001
            bad += 1
            print(f"[storage] skipped row: {exc}")

    conn.close()
    return {"added": added, "skipped": skipped, "bad": bad}
