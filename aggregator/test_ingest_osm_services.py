"""Tests for OSM service seeding. Run: python3 test_ingest_osm_services.py"""
import sqlite3
import sys
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import ingest_osm_services as seed
import provenance

SCHEMA = HERE / "schema.sql"


def _mirror():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE places (place_id TEXT PRIMARY KEY, fclass TEXT, name TEXT)")
    conn.executemany("INSERT INTO places VALUES (?,?,?)", [
        ("osm:node/1", "pharmacy", "Central Pharmacy"),
        ("osm:node/2", "pharmacy", "Central Pharmacy"),  # same name -> one provider
        ("osm:node/3", "hairdresser", None),
        ("osm:node/4", "restaurant", "Not a service seed"),
        ("osm:node/5", "dentist", "Smile Dental"),
        ("osm:node/6", "pharmacy", "CENTRAL PHARMACY"),
    ])
    return conn


def _aggregator():
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA.read_text())
    rec = provenance.register_source(
        source="osm_odbl", lawful_basis="public_crawl", retention_days=365,
        permitted_access=True)
    provenance.register_approved_source(
        conn, provenance.approve_source(rec, approved_by="ops_lead"))
    return conn


def test_maps_known_classes_and_ignores_others():
    out = seed.ingest(_mirror(), _aggregator())
    assert out["providers"] == 3  # central-pharmacy, not_stated, smile-dental
    assert out["offerings"] == 3
    assert out["skipped"] == 0


def test_rerun_is_idempotent():
    agg = _aggregator()
    seed.ingest(_mirror(), agg)
    counts = (agg.execute("SELECT COUNT(*) FROM service_providers").fetchone()[0],
              agg.execute("SELECT COUNT(*) FROM service_offerings").fetchone()[0])
    seed.ingest(_mirror(), agg)
    assert counts == (3, 3)
    assert (agg.execute("SELECT COUNT(*) FROM service_providers").fetchone()[0],
            agg.execute("SELECT COUNT(*) FROM service_offerings").fetchone()[0]) == counts


def test_no_contacts_and_no_invented_prices():
    agg = _aggregator()
    seed.ingest(_mirror(), agg)
    assert agg.execute(
        "SELECT COUNT(*) FROM service_providers WHERE contact_mobile IS NOT NULL"
        " OR contact_email IS NOT NULL OR typical_rate_mvr IS NOT NULL").fetchone()[0] == 0
    assert agg.execute(
        "SELECT COUNT(*) FROM service_offerings WHERE price_mvr IS NOT NULL"
        " OR price_status != 'not_listed'").fetchone()[0] == 0
    assert agg.execute(
        "SELECT COUNT(*) FROM service_offerings WHERE source = 'osm_odbl'").fetchone()[0] == 3


def test_limit_bounds_the_seed():
    out = seed.ingest(_mirror(), _aggregator(), limit=2)
    assert out["offerings"] == 2


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
