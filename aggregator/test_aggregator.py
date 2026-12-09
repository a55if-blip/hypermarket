"""Tests for the seller/price aggregator. Run: python3 test_aggregator.py"""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import normalize as nz, provenance, store

def _approve(c, *sources):
    # Store boundary is default-deny: seed only via approved registry sources.
    for s in sources:
        rec = provenance.register_source(
            source=s, lawful_basis="contract", retention_days=180,
            permitted_access=True, category="legacy")
        provenance.register_approved_source(
            c, provenance.approve_source(rec, approved_by="ops_lead"))

def fresh():
    db = Path(tempfile.mkdtemp()) / "t.db"
    c = store.connect(db); store.init_db(c)
    _approve(c, "ibay", "seller_feed")
    return c

def test_noise_stripped_same_signature():
    a = nz.signature("Marshall Acton III 3 Speaker - Brown Leather")
    b = nz.signature("Marshall Acton III 3 Speaker - Brown Leather - Viber 7685535")
    assert a == b, (a, b)

def test_no_false_merge_acton_woburn():
    assert nz.signature("Marshall Acton III 3")[1] != nz.signature("Marshall Woburn III 3")[1]

def test_hyphenated_models_not_merged():
    a = nz.signature("MARSHALL | EMBERTON-II PORTABLE SPEAKER")[1]
    b = nz.signature("MARSHALL | STOCKWELL-II PORTABLE SPEAKER")[1]
    assert a != b, (a, b)

def test_price_never_invented():
    assert nz.price_status(None) == "not_listed"
    assert nz.price_status(0) == "not_listed"
    assert nz.price_status(1200.0) == "listed"

def test_seller_not_stated():
    assert nz.seller_status("Not stated") == "not_stated"
    assert nz.seller_status(None) == "not_stated"
    assert nz.seller_status("fihaara") == "known"

def test_unpriced_offer_stored_as_null():
    c = fresh()
    r = store.upsert_offer(c, title="Some Camera Body", price=None, seller="Shop A")
    assert r["price_status"] == "not_listed"
    row = c.execute("SELECT price_mvr FROM offers WHERE id=?", (r["offer_id"],)).fetchone()
    assert row["price_mvr"] is None, "price must stay NULL, never defaulted"

def test_two_sellers_group_together():
    c = fresh()
    store.upsert_offer(c, title="Marshall Acton III 3", price=5000, seller="Shop A")
    store.upsert_offer(c, title="Marshall Acton III 3 - Viber 7771234", price=4800, seller="Shop B")
    sig = nz.signature("Marshall Acton III 3")[1]
    rows = store.offers_for_product(c, sig)
    assert len(rows) == 2, rows
    assert {r["seller_name"] for r in rows} == {"Shop A", "Shop B"}

def test_price_spread_counts_unpriced():
    c = fresh()
    store.upsert_offer(c, title="Sony WH-1000XM5", price=9000, seller="A")
    store.upsert_offer(c, title="Sony WH-1000XM5", price=None, seller="B")
    sig = nz.signature("Sony WH-1000XM5")[1]
    sp = store.price_spread(c, sig)
    assert sp["priced"] == 1 and sp["unpriced"] == 1, sp

def test_unpriced_listing_surfaces():
    c = fresh()
    store.upsert_offer(c, title="Bayliner Trophy Speed Boat", price=None, seller=None)
    rows = store.unpriced_offers(c)
    assert len(rows) == 1
    assert rows[0]["seller_status"] == "not_stated"

# ---------------------------------------------------------------------------
# Phase 2 — Service provider & unified search tests
# ---------------------------------------------------------------------------

def _seed_services(c):
    # AC & HVAC provider in Hulhumalé
    pid1 = store.upsert_service_provider(
        c, "CoolTech", scope="AC & HVAC", island="Hulhumalé", atoll="Kaafu",
        contact_mobile="+9607781234", contact_email="cool@tech.mv",
        typical_rate_mvr=300)
    store.upsert_service_offering(
        c, provider_id=pid1, service_scope="AC & HVAC",
        title="Split AC installation", price=350, island="Hulhumalé", source="seller_feed")
    store.upsert_service_offering(
        c, provider_id=pid1, service_scope="AC & HVAC",
        title="AC repair", price=None, island="Hulhumalé", source="seller_feed")

    # Plumbing provider in Malé
    pid2 = store.upsert_service_provider(
        c, "FixIt", scope="Plumbing", island="Malé", atoll="Kaafu",
        contact_mobile="+9607795678", contact_email=None,
        typical_rate_mvr=250)
    store.upsert_service_offering(
        c, provider_id=pid2, service_scope="Plumbing",
        title="Leak repair", price=200, island="Malé", source="seller_feed")

    # Electrician in Hithadhoo (different atoll)
    pid3 = store.upsert_service_provider(
        c, "Spark", scope="Electrical", island="Hithadhoo", atoll="Seenu",
        contact_mobile="+9607771111", contact_email="spark@elec.mv",
        typical_rate_mvr=400)
    store.upsert_service_offering(
        c, provider_id=pid3, service_scope="Electrical",
        title="Wiring inspection", price=400, island="Hithadhoo", source="seller_feed")


def test_service_provider_upsert_and_offering():
    c = fresh()
    pid = store.upsert_service_provider(
        c, "CoolTech", scope="AC & HVAC", island="Hulhumalé",
        contact_mobile="+9607781234", typical_rate_mvr=300)
    result = store.upsert_service_offering(
        c, provider_id=pid, service_scope="AC & HVAC",
        title="Split AC install", price=350, island="Hulhumalé")
    assert result["price_status"] == "listed"
    assert result["provider_id"] == pid
    result2 = store.upsert_service_offering(
        c, provider_id=pid, service_scope="AC & HVAC",
        title="AC diagnostic", price=None, island="Hulhumalé")
    assert result2["price_status"] == "not_listed"


def test_service_search_by_keyword_and_island():
    c = fresh()
    _seed_services(c)
    rows = store.search_services(c, "AC", island="Hulhumalé")
    assert len(rows) >= 1
    for r in rows:
        assert r["provider_name"] == "CoolTech" or r["scope"] == "AC & HVAC"


def test_service_search_scope_filter():
    c = fresh()
    _seed_services(c)
    rows = store.search_services(c, "", scope="Plumbing")
    assert len(rows) == 1
    assert rows[0]["scope"] == "Plumbing"
    assert rows[0]["provider_name"] == "FixIt"


def test_service_search_max_rate_filter():
    c = fresh()
    _seed_services(c)
    rows = store.search_services(c, "", max_rate_mvr=300)
    scopes = {r["scope"] for r in rows}
    assert "AC & HVAC" in scopes
    assert "Plumbing" in scopes
    assert "Electrical" not in scopes


def test_unified_search_goods_and_services():
    c = fresh()
    store.upsert_offer(c, title="Daikin 12,000 BTU Split AC", price=6500,
                       seller="CoolTech", location="Hulhumalé", source="seller_feed")
    _seed_services(c)
    result = store.unified_search(c, "AC", island="Hulhumalé", max_mvr=7000)
    assert result["query"] == "AC"
    assert result["island"] == "Hulhumalé"
    assert result["max_mvr"] == 7000
    assert result["goods_count"] >= 1
    assert result["service_count"] >= 1
    for g in result["goods"]:
        assert g["kind"] == "good"
        assert "min_price_mvr" in g
        assert "max_price_mvr" in g
    for s in result["services"]:
        assert s["kind"] == "service"
        assert "provider_name" in s
        assert "scope" in s


def test_unified_search_max_mvr_filters_goods():
    c = fresh()
    store.upsert_offer(c, title="Cheap Fan", price=200, seller="Shop", source="seller_feed")
    store.upsert_offer(c, title="Expensive AC", price=9500, seller="Shop", source="seller_feed")
    result = store.unified_search(c, "", max_mvr=500)
    good_prices = [g["min_price_mvr"] for g in result["goods"]
                   if g["min_price_mvr"] is not None]
    assert all(p <= 500 for p in good_prices)


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
