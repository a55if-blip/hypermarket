#!/usr/bin/env python3
"""Export a real live-feed JSON from aggregator.db for the Mal.Div app.

The feed powers the windowed/dwell-scored Live Intent view. All records come
from aggregator.db (real offers/sellers/products/snapshots) - no mock data.

Usage:
    python3 export_live_feed.py
    python3 export_live_feed.py --db aggregator.db --out ../app/assets/data/live-feed.json
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEFAULT_DB = HERE / "aggregator.db"
DEFAULT_OUT = ROOT / "app" / "assets" / "data" / "live-feed.json"

# Map inferred shelf -> Mal.Div group used in the app
SHELVES = {
    "tech":       {"group": "tech",    "label": "Tech & Gadgets",   "icon": "📱"},
    "home":       {"group": "home",    "label": "Home & Living",    "icon": "🏠"},
    "style":      {"group": "style",   "label": "Style & Beauty",   "icon": "🧵"},
    "wheels":     {"group": "wheels",  "label": "Wheels & Water",   "icon": "⛵"},
    "collect":    {"group": "collect", "label": "Collect & Gift",   "icon": "🏺"},
    "play":       {"group": "play",    "label": "Play & Outdoors",  "icon": "🏄"},
}

# Keyword -> shelf. Order matters: first match wins.
RULES = [
    ("wheels",  ["dhoani", "dhoni", "boat", "yacht", "engine", "outboard", "scooter", "bike", "motorcycle", "car", "van", "pickup", "tyre", "tire", "wheel"]),
    ("collect", ["antique", "coin", "vintage", "collectible", "painting", "art", "sculpture", "watch", "rolex", "perfume", "gift", "jewelry", "jewellery"]),
    ("tech",    ["phone", "iphone", "samsung", "laptop", "macbook", "ipad", "tablet", "camera", "drone", "tv", "oled", "qled", "speaker", "headphone", "earbud", "router", "monitor", "printer", "ssd", "gpu", "playstation", "xbox", "nintendo", "console"]),
    ("home",    ["sofa", "bed", "mattress", "table", "chair", "wardrobe", "cabinet", "fridge", "refrigerator", "washing", "ac ", "aircon", "air conditioner", "microwave", "oven", "kitchen", "curtain", "lamp", "fan"]),
    ("style",   ["shirt", "dress", "shoe", "bag", "sunglass", "makeup", "beauty", "skincare", "perfume", "trimmer", "shaver", "hair"]),
    ("play",    ["bicycle", "gym", "fitness", "football", "fishing", "surf", "dive", "snorkel", "kayak", "treadmill", "dumbbell", "toy"]),
]

HIGH_TICKET_SHELVES = {"wheels", "collect", "tech"}
RARE_SHELVES = {"wheels", "collect"}


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_ts(ts):
    if not ts:
        return None
    try:
        # handle +00:00 / Z
        t = ts.replace("Z", "+00:00")
        return datetime.fromisoformat(t)
    except Exception:
        return None


def infer_shelf(title, brand=None):
    text = f" {title or ''} {brand or ''} ".lower()
    for shelf, words in RULES:
        for w in words:
            if w in text:
                return shelf
    return "collect"


def freshness_hours(ts):
    dt = parse_ts(ts)
    if not dt:
        return 9999.0
    delta = datetime.now(timezone.utc) - dt.astimezone(timezone.utc)
    return max(0.0, delta.total_seconds() / 3600.0)


def trend_velocity(snapshot_count, age_hours, price_status):
    # Simple, honest signal: more snapshots/recent activity => higher velocity.
    # Bounded 0..100.
    recency = max(0.0, 1.0 - min(age_hours, 72.0) / 72.0) * 55.0
    snaps = min(snapshot_count, 10) * 3.5
    listed = 10.0 if price_status == "listed" else 0.0
    return round(min(100.0, recency + snaps + listed), 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args()

    db = Path(args.db)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row

    rows = conn.execute(
        """
        SELECT
          o.id, o.product_id, o.title_raw, o.price_mvr, o.price_status,
          o.condition, o.location, o.island, o.url, o.source, o.observed_at,
          p.canonical_name, p.brand, p.signature, p.created_at,
          s.name AS seller_name, s.status AS seller_status, s.island AS seller_island,
          (SELECT COUNT(*) FROM price_snapshots ps WHERE ps.offer_id=o.id) AS snapshot_count,
          (SELECT MAX(ps.observed_at) FROM price_snapshots ps WHERE ps.offer_id=o.id) AS last_snapshot_at
        FROM offers o
        JOIN products p ON p.id=o.product_id
        JOIN sellers s ON s.id=o.seller_id
        ORDER BY o.observed_at DESC, o.id DESC
        """
    ).fetchall()

    items = []
    unpriced = 0
    for r in rows:
        shelf = infer_shelf(r["title_raw"], r["brand"])
        meta = SHELVES[shelf]
        updated_at = r["last_snapshot_at"] or r["observed_at"]
        age_h = freshness_hours(updated_at)
        is_unpriced = r["price_status"] != "listed" or r["price_mvr"] is None
        if is_unpriced:
            unpriced += 1
        trend = trend_velocity(r["snapshot_count"] or 0, age_h, r["price_status"])
        title = (r["title_raw"] or r["canonical_name"] or "Listing").strip()
        items.append({
            "id": r["id"],
            "product_id": r["product_id"],
            "title": title,
            "brand": r["brand"],
            "category": meta["label"],
            "shelf": shelf,
            "group": meta["group"],
            "icon": meta["icon"],
            "price_mvr": r["price_mvr"],
            "price_status": r["price_status"],
            "unpriced": bool(is_unpriced),
            "condition": r["condition"] or "Used",
            "location": r["location"] or r["seller_island"] or "",
            "island": r["island"] or r["seller_island"] or "",
            "seller": r["seller_name"] or "Not stated",
            "seller_status": r["seller_status"],
            "source": r["source"] or "aggregator",
            "url": r["url"],
            "observed_at": r["observed_at"],
            "updated_at": updated_at,
            "created_at": r["created_at"],
            "snapshot_count": int(r["snapshot_count"] or 0),
            "trend_velocity": trend,
            "freshness_hours": round(age_h, 3),
            "high_ticket": shelf in HIGH_TICKET_SHELVES or (r["price_mvr"] or 0) >= 10000,
            "rare": shelf in RARE_SHELVES,
            "keywords": [shelf, meta["group"], (r["brand"] or "").lower(), (r["source"] or "").lower()],
        })

    payload = {
        "generated_at": now_iso(),
        "source_db": str(db),
        "stats": {
            "total": len(items),
            "unpriced": unpriced,
            "priced": len(items) - unpriced,
        },
        "items": items,
    }
    out.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    conn.close()
    print(f"wrote {out}  items={len(items)} unpriced={unpriced}")


if __name__ == "__main__":
    main()
