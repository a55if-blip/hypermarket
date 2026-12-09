"""Tests. Run: python3 tests/test_scraper.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scraper import filters
from scraper.sources import dhivo

SAMPLE = """<html><head>
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"Product","name":"Apple iPad Pro",
 "brand":{"@type":"Brand","name":"Apple"},
 "offers":{"@type":"Offer","price":15900,"priceCurrency":"MVR",
   "availability":"https://schema.org/OutOfStock",
   "url":"https://dhivo.mv/products/apple-ipad-pro-11-1e00d05c",
   "seller":{"@type":"Organization","name":"Add-on Store"}}}
</script></head></html>"""


def test_jsonld_extracted():
    prods = dhivo._jsonld_products(SAMPLE)
    assert len(prods) == 1
    assert prods[0]["name"] == "Apple iPad Pro"


def test_normalise_price_and_seller():
    p = dhivo._jsonld_products(SAMPLE)[0]
    it = dhivo._normalise(p, "https://dhivo.mv/products/x")
    assert it["price_mvr"] == 15900.0
    assert it["seller"] == "Add-on Store"
    assert it["brand"] == "Apple"
    assert it["in_stock"] is False
    assert it["source"] == "dhivo"


def test_missing_price_stays_none():
    # No offers at all -> price must remain None, never 0 or a guess.
    raw = '{"@type":"Product","name":"Mystery Item","url":"https://x/y"}'
    it = dhivo._normalise(json.loads(raw), "https://x/y")
    assert it["price_mvr"] is None
    assert it["currency"] == "MVR"


def test_malformed_jsonld_is_skipped():
    bad = '<script type="application/ld+json">{not json</script>'
    assert dhivo._jsonld_products(bad) == []


def test_non_product_jsonld_is_skipped():
    other = '<script type="application/ld+json">{"@type":"Organization","name":"Dhivo"}</script>'
    assert dhivo._jsonld_products(other) == []


def test_product_links_discovered():
    html = '<a href="/products/abaya-with-shawl-a742df4a">x</a> <a href="/products/abaya-with-shawl-a742df4a">dup</a>'
    links = dhivo._product_links(html)
    assert links == ["/products/abaya-with-shawl-a742df4a"]


def test_blocked_keyword_removed():
    cfg = {"blocked_keywords": ["whatsapp"]}
    items = [{"name": "TV call whatsapp 7771234"}, {"name": "Clean TV listing"}]
    out = filters.apply(items, cfg)
    assert len(out) == 1 and out[0]["name"] == "Clean TV listing"


def test_required_keyword_gates():
    cfg = {"required_keywords": ["macbook"]}
    items = [{"name": "MacBook Air"}, {"name": "Windows laptop"}]
    assert len(filters.apply(items, cfg)) == 1


def test_empty_cfg_passes_everything():
    items = [{"name": "a"}, {"name": "b"}]
    assert filters.apply(items, {}) == items


def test_storage_feeds_aggregator():
    import tempfile
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "aggregator"))
    import store as agg
    from storage.sqlite_sync import sync

    db = Path(tempfile.mkdtemp()) / "agg.db"
    import provenance as _prov  # default-deny gate: approve the dhivo source first
    _c = agg.connect(db); agg.init_db(_c)
    _rec = _prov.register_source(source="dhivo", lawful_basis="public_crawl",
                                 retention_days=180, permitted_access=True)
    _prov.register_approved_source(
        _c, _prov.approve_source(_rec, approved_by="ops_lead"))
    _c.close()
    items = [
        {"name": "Test Widget", "price_mvr": 250.0, "seller": "ShopA",
         "url": "https://x/1", "source": "dhivo"},
        {"name": "No Price Gadget", "price_mvr": None, "seller": None,
         "url": "https://x/2", "source": "dhivo"},
        {"name": "", "price_mvr": 1.0},          # blank title -> bad row
    ]
    r = sync(items, db)
    assert r["added"] == 2 and r["bad"] == 1, r

    c = agg.connect(db); agg.init_db(c)
    rows = {x["url"]: x for x in c.execute("SELECT * FROM offers")}
    assert rows["https://x/1"]["price_mvr"] == 250.0
    assert rows["https://x/2"]["price_mvr"] is None          # honest NULL
    assert rows["https://x/2"]["price_status"] == "not_listed"
    assert rows["https://x/1"]["seller_id"] == "shopa"
    c.close()


def test_metasearch_output_schema_and_nulls():
    from scraper.main import metasearch_output
    items = [
        {"name": "Widget", "url": "https://x/1", "price_mvr": 250.0, "currency": "MVR",
         "seller": "ShopA", "brand": "BrandX", "category": "Tools",
         "source": "dhivo", "date_found": "2026-12-04"},
        {"name": "Gadget", "url": "https://x/2", "price_mvr": None, "currency": "MVR",
         "seller": None, "brand": None, "category": None,
         "source": "atollbuy", "date_found": "2026-12-04"},
    ]
    env = metasearch_output(items)
    assert env["meta"]["format"] == "metasearch/1"
    assert env["meta"]["total"] == 2
    assert env["meta"]["priced"] == 1
    assert env["meta"]["not_listed"] == 1
    assert env["meta"]["unpriced_share"] == 0.5
    assert len(env["meta"]["sources"]) == 2
    assert all(s["robots"] == "allowed" for s in env["meta"]["sources"])
    assert len(env["items"]) == 2
    assert env["items"][0]["price_mvr"] == 250.0
    assert env["items"][1]["price_mvr"] is None
    assert env["items"][1]["seller"] is None
    assert env["items"][1]["brand"] is None
    assert env["items"][1]["category"] is None
    assert env["gaps"] == []
    assert env["untrusted_flags"] == []
    # item schema keys match the metasearch contract
    expected_keys = {"name","url","price_mvr","currency","seller","brand","category","source","date_found"}
    assert set(env["items"][0].keys()) == expected_keys


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    print("(all passed)" if not fails else f"{fails} FAILED")
    sys.exit(1 if fails else 0)
