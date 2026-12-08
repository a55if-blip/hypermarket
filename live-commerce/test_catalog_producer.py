"""Tests for the seller catalog producer. Run: python3 test_catalog_producer.py"""
import sqlite3
import sys
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import catalog_producer as producer

SCHEMA = HERE.parent / "aggregator" / "schema.sql"


def _db():
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA.read_text())
    conn.executemany("INSERT INTO sellers VALUES (?,?,?,?,?,?,?)", [
        ("sel_a", "Dhivo", "known", "Male", None, "2026-01-01", "2026-12-07"),
        ("sel_b", "Island Threads", "known", "Hithadhoo", None, "2026-01-01", "2026-12-07"),
        ("sel_c", "Quiet Seller", "not_stated", None, None, "2026-01-01", "2026-12-07"),
    ])
    conn.executemany("INSERT INTO products VALUES (?,?,?,?,?)", [
        ("prd_1", "Sony", "Sony A7 IV", "sig-1", "2026-01-01"),
        ("prd_2", "Local", "Coconut bowl", "sig-2", "2026-01-01"),
        ("prd_3", "Other", "Other seller item", "sig-3", "2026-01-01"),
    ])
    conn.executemany(
        "INSERT INTO offers (id, product_id, seller_id, title_raw, price_mvr, price_status,"
        " condition, location, island, url, source, observed_at)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
            ("off_1", "prd_1", "sel_a", "Sony A7 IV body", 42900.0, "listed",
             "used", "Male", "Male", "https://a.example/1", "dhivo", "2026-12-07"),
            ("off_2", "prd_2", "sel_a", "Coconut bowl set", None, "not_listed",
             None, None, None, "https://a.example/2", "dhivo", "2026-12-07"),
            ("off_3", "prd_3", "sel_b", "Other seller item", 100.0, "listed",
             None, None, "Hithadhoo", "https://b.example/3", "atollbuy", "2026-12-07"),
        ])
    conn.execute(
        "INSERT INTO service_providers (id,name,status,scope,island,atoll,contact_mobile,"
        "contact_email,typical_rate_mvr,profile_url,first_seen,last_seen)"
        " VALUES ('svc_p1','Cool Air Maldives','known','AC & HVAC','Male',NULL,NULL,NULL,"
        " 500.0,NULL,'2026-01-01','2026-12-07')")
    conn.executemany(
        "INSERT INTO service_offerings (id,provider_id,service_scope,title_raw,price_mvr,"
        "price_status,island,url,source,observed_at) VALUES (?,?,?,?,?,?,?,?,?,?)", [
            ("svc_o1", "svc_p1", "AC & HVAC", "AC servicing", 750.0, "listed",
             "Male", "https://s.example/1", "dhivo", "2026-12-07"),
            ("svc_o2", "svc_p1", "AC & HVAC", "Installation quote", None, "not_listed",
             "Male", "https://s.example/2", "dhivo", "2026-12-07"),
        ])
    conn.commit()
    return conn


def test_resolve_seller_by_id_name_and_unknown():
    conn = _db()
    assert producer.resolve_seller(conn, "sel_a") == "sel_a"
    assert producer.resolve_seller(conn, "dhivo") == "sel_a"
    assert producer.resolve_seller(conn, "  ISLAND THREADS ") == "sel_b"
    assert producer.resolve_seller(conn, "nobody") is None


def test_seller_items_scoped_ordered_and_price_preserved():
    conn = _db()
    items = producer.seller_items(conn, ["sel_a"])
    assert [i["offer_id"] for i in items] == ["off_2", "off_1"]  # by product name
    unpriced = next(i for i in items if i["offer_id"] == "off_2")
    assert unpriced["price_mvr"] is None
    assert unpriced["price_label"] == "not listed"
    priced = next(i for i in items if i["offer_id"] == "off_1")
    assert priced["price_label"] == "MVR 42,900.00"


def test_all_sellers_and_empty_list():
    conn = _db()
    assert len(producer.seller_items(conn)) == 3
    assert producer.seller_items(conn, []) == []


def test_events_are_unique_and_on_the_catalog_topic():
    conn = _db()
    seen = []
    count = producer.produce(conn, lambda topic, event: seen.append((topic, event)),
                             seller_ids=["sel_a"], include_services=False)
    assert count == 2
    assert all(topic == producer.TOPIC for topic, _ in seen)
    ids = [event["event_id"] for _, event in seen]
    assert len(ids) == len(set(ids))
    assert sorted(ids) == ["catalog:off_1", "catalog:off_2"]
    assert seen[0][1]["payload"]["seller_id"] == "sel_a"


def test_provider_items_include_unlisted_service_prices():
    conn = _db()
    assert producer.resolve_provider(conn, "cool air maldives") == "svc_p1"
    items = producer.provider_items(conn, ["svc_p1"])
    assert [i["kind"] for i in items] == ["service", "service"]
    assert [i["price_label"] for i in items] == ["MVR 750.00", "not listed"]
    assert all(i["seller_id"] == "svc_p1" for i in items)


def test_default_production_covers_goods_and_services():
    conn = _db()
    events = []
    count = producer.produce(conn, lambda topic, event: events.append(event))
    assert count == 5  # 3 goods offers + 2 service offerings
    assert {e["payload"]["kind"] for e in events} == {"goods", "service"}


def test_render_marks_unlisted_and_unstated_island():
    conn = _db()
    text = producer.render(producer.seller_items(conn, ["sel_a"]))
    assert "not listed" in text
    assert "MVR 42,900.00" in text
    assert "island not stated" in text


def test_cli_rejects_unknown_seller(tmp_path=None):
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "agg.db"
        src = sqlite3.connect(path)
        src.executescript(SCHEMA.read_text())
        src.commit()
        src.close()
        assert producer.main(["--db", str(path), "--seller", "ghost"]) == 2


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
