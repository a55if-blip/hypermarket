"""Tests for the canonical listing contract (Priority 3).

Run: python3 test_listings.py
One frozen shape for goods + services; explicit unknowns; no fabricated data.
Test seeding uses store.upsert_* directly (storage layer); provenance-gated
ingestion is covered by test_provenance_ingestion.py.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import listings  # noqa: E402
import provenance  # noqa: E402
import store  # noqa: E402


def _approve(c, *sources):
    # Store boundary is default-deny: seed only via approved registry sources.
    for s in sources:
        rec = provenance.register_source(
            source=s, lawful_basis="contract", retention_days=180,
            permitted_access=True, category="legacy")
        provenance.register_approved_source(
            c, provenance.approve_source(rec, approved_by="ops_lead"))


def _fresh():
    db = Path(tempfile.mkdtemp()) / "t.db"
    c = store.connect(db)
    store.init_db(c)
    _approve(c, "seller_feed", "osm_odbl")
    # goods: one priced, one unpriced with unstated seller/island
    store.upsert_offer(c, title="Daikin 12000 BTU Split AC", price=6500,
                       seller="CoolTech", location="Hulhumalé",
                       source="seller_feed", condition="new")
    store.upsert_offer(c, title="Mystery Fan", price=None, seller=None,
                       location=None, source="seller_feed")
    # services: priced provider with island+atoll+contacts, unpriced OSM-style
    pid = store.upsert_service_provider(
        c, "CoolBreeze", scope="AC & HVAC", island="Hulhumalé", atoll="Kaafu",
        contact_mobile="+9607780000", typical_rate_mvr=300)
    store.upsert_service_offering(
        c, provider_id=pid, service_scope="AC & HVAC",
        title="Split AC installation", price=350, island=None, url=None,
        source="seller_feed")
    pid2 = store.upsert_service_provider(c, "Central Pharmacy", scope="Pharmacy")
    store.upsert_service_offering(
        c, provider_id=pid2, service_scope="Pharmacy",
        title="Central Pharmacy · Pharmacy", price=None, island=None,
        url=None, source="osm_odbl")
    return c


def test_goods_and_services_share_one_shape():
    c = _fresh()
    out = listings.list_listings(c, q="")
    kinds = {x.kind for x in out}
    assert kinds == {"good", "service"}, kinds
    assert len(out) == 4, out
    for x in out:
        assert x.listing_id.startswith(x.kind + ":"), x
        assert x.source and x.observed_at, x
        assert x.price_status in ("listed", "not_listed"), x
        assert (x.price_mvr is None) == (x.price_status == "not_listed"), x
        d = x.to_dict()
        assert d["kind"] == x.kind and d["listing_id"] == x.listing_id, d


def test_explicit_unknowns_never_fabricated():
    c = _fresh()
    fan = [x for x in listings.list_listings(c, q="Mystery")][0]
    assert fan.kind == "good" and fan.price_mvr is None
    assert fan.seller_status == "not_stated" and fan.island is None, fan
    assert fan.atoll is None and fan.scope is None, fan


def test_service_island_falls_back_to_provider_and_scope_set():
    c = _fresh()
    svc = [x for x in listings.list_listings(c, q="installation")][0]
    assert svc.kind == "service" and svc.scope == "AC & HVAC", svc
    assert svc.island == "Hulhumalé" and svc.atoll == "Kaafu", svc
    assert svc.seller_name == "CoolBreeze" and svc.subject_name == "CoolBreeze", svc
    assert svc.extras.get("typical_rate_mvr") == 300, svc.extras
    assert svc.extras.get("contact_mobile") == "+9607780000", svc.extras


def test_kind_filter_and_invalid_kind():
    c = _fresh()
    assert len(listings.list_listings(c, kind="good")) == 2
    assert len(listings.list_listings(c, kind="service")) == 2
    try:
        listings.list_listings(c, kind="bundle")
    except ValueError:
        pass
    else:
        raise AssertionError("unknown kind must raise ValueError")


def test_island_and_query_filters():
    c = _fresh()
    assert len(listings.list_listings(c, island="Hulhumalé")) == 2  # good + service via provider
    assert len(listings.list_listings(c, q="CoolBreeze")) == 1      # provider name matches
    assert len(listings.list_listings(c, q="pharmacy")) == 1        # scope/title matches


def test_max_mvr_excludes_only_listed_over_budget():
    c = _fresh()
    out = listings.list_listings(c, max_mvr=1000)
    titles = [x.title for x in out]
    assert "Daikin 12000 BTU Split AC" not in titles, titles       # 6500 > 1000 listed
    assert "Mystery Fan" in titles                                  # not_listed stays (unknown != over budget)
    assert "Split AC installation" in titles                        # 350 <= 1000


def test_priced_first_then_price_ascending():
    c = _fresh()
    out = listings.list_listings(c)
    assert all(x.price_status == "listed" for x in out[:2]), out
    assert out[0].price_mvr == 350 and out[1].price_mvr == 6500, out


def test_get_listing_roundtrip_and_missing():
    c = _fresh()
    first = listings.list_listings(c)[0]
    got = listings.get_listing(c, first.listing_id)
    assert got == first, (got, first)
    assert listings.get_listing(c, "good:off_doesnotexist") is None
    assert listings.get_listing(c, "nonsense") is None


def test_canonical_view_matches_contract():
    c = _fresh()
    n_func = len(listings.list_listings(c, q="", limit=100))
    n_view = c.execute("SELECT COUNT(*) FROM canonical_listings").fetchone()[0]
    assert n_view == n_func == 4, (n_view, n_func)
    rows = c.execute(
        "SELECT kind, COUNT(*) FROM canonical_listings GROUP BY kind ORDER BY kind"
    ).fetchall()
    assert [(r[0], r[1]) for r in rows] == [("good", 2), ("service", 2)], rows


def test_limit_and_offset_are_deterministic():
    c = _fresh()
    page1 = listings.list_listings(c, limit=2, offset=0)
    page2 = listings.list_listings(c, limit=2, offset=2)
    assert len(page1) == 2 and len(page2) == 2
    assert {x.listing_id for x in page1}.isdisjoint({x.listing_id for x in page2})


if __name__ == "__main__":
    import traceback
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}"); traceback.print_exc()
    sys.exit(1 if fails else 0)
