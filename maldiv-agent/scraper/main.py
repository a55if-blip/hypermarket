"""CLI: python -m scraper.main"""
from pathlib import Path
import os
import sys
import yaml

from scraper.sources import ibay
from storage import sqlite_sync

ROOT = Path(__file__).resolve().parent.parent


def load_config():
    return yaml.safe_load((ROOT / "config.yaml").read_text())


def is_relevant(item, cfg):
    text = (item.get("title") or "").lower()
    required = cfg.get("filters", {}).get("required_keywords", [])
    blocked = cfg.get("filters", {}).get("blocked_keywords", [])
    if required and not any(k.lower() in text for k in required):
        return False
    return not any(k.lower() in text for k in blocked)


def main():
    cfg = load_config()
    if os.environ.get("MALDIV_MAX_PAGES"):
        cfg["crawl"]["max_pages_per_category"] = int(os.environ["MALDIV_MAX_PAGES"])
    if os.environ.get("MALDIV_DETAILS"):
        cfg["crawl"]["fetch_product_details"] = os.environ["MALDIV_DETAILS"] == "1"
    seen, deduped = set(), []
    for item in ibay.fetch_categories(cfg):
        if item["url"] in seen or not is_relevant(item, cfg):
            continue
        seen.add(item["url"])
        deduped.append(item)
    print(f"[agent] {len(deduped)} unique relevant listings")
    if cfg.get("ai", {}).get("enabled"):
        from ai.pipeline import enrich
        deduped = enrich(deduped, cfg)
        print(f"[agent] AI enrichment applied to {len(deduped)} listings")
    db = ROOT / cfg["storage"]["sqlite_path"]
    con = sqlite_sync.setup(str(db))
    new, updated = sqlite_sync.sync(con, deduped)
    print(f"[agent] {new} new, {updated} updated -> {db}")
    con.close()


if __name__ == "__main__":
    sys.exit(main())
