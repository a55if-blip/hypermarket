"""Default-deny provenance gate at every ingestion entry point.

Run: python3 test_provenance_ingestion.py
Unregistered, pending, rejected and expired sources must write nothing
(no goods, no services, no providers). Approved sources ingest and their
rows carry `source` + `observed_at`.
"""
from __future__ import annotations

import csv
import importlib.util
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import feed_import  # noqa: E402
import feed_ingest  # noqa: E402
import ingest_osm_services  # noqa: E402
import provenance  # noqa: E402
import store  # noqa: E402

NOW = "2026-12-08T00:00:00+00:00"


def _approved(source, **kw):
    rec = provenance.register_source(
        source=source, lawful_basis=kw.pop("lawful_basis", "contract"),
        retention_days=kw.pop("retention_days", 180), permitted_access=True)
    return provenance.approve_source(rec, approved_by="ops_lead", **kw)


def _pending(source):
    return provenance.register_source(
        source=source, lawful_basis="contract", retention_days=180,
        permitted_access=True)


def _fresh():
    db = Path(tempfile.mkdtemp()) / "t.db"
    c = store.connect(db)
    store.init_db(c)
    return c, db


def _counts(c):
    return {
        "offers": c.execute("SELECT COUNT(*) FROM offers").fetchone()[0],
        "providers": c.execute("SELECT COUNT(*) FROM service_providers").fetchone()[0],
        "services": c.execute("SELECT COUNT(*) FROM service_offerings").fetchone()[0],
    }


def _assert_nothing_written(c):
    assert _counts(c) == {"offers": 0, "providers": 0, "services": 0}, _counts(c)


# --- feed_ingest (seller CSV/JSON item ingestion) ---------------------------

def test_feed_ingest_unregistered_source_writes_nothing():
    c, _ = _fresh()
    out = feed_ingest.ingest_seller_items(
        c, [{"title": "AC unit", "price": 6500, "seller": "S", "source": "mystery_feed"}])
    assert out["ingested"] == 0, out
    assert out["errors"] and out["errors"][0]["error"] == "source_not_approved", out
    _assert_nothing_written(c)


def test_feed_ingest_pending_source_writes_nothing():
    c, _ = _fresh()
    out = feed_ingest.ingest_seller_items(
        c, [{"title": "AC unit", "price": 6500, "seller": "S", "kind": "service"}],
        default_source="seller_feed", source_record=_pending("seller_feed"))
    assert out["ingested"] == 0, out
    _assert_nothing_written(c)  # in particular: no service provider row


def test_feed_ingest_rejected_source_writes_nothing():
    c, _ = _fresh()
    rejected = provenance.reject_source(_pending("seller_feed"), reason="no rights")
    out = feed_ingest.ingest_seller_items(
        c, [{"title": "AC unit", "price": 6500, "seller": "S"}],
        source_record=rejected)
    assert out["ingested"] == 0, out
    _assert_nothing_written(c)


def test_feed_ingest_expired_approval_writes_nothing():
    c, _ = _fresh()
    expired = _approved("seller_feed", expires_at="2026-01-01T00:00:00+00:00")
    out = feed_ingest.ingest_seller_items(
        c, [{"title": "AC unit", "price": 6500, "seller": "S"}],
        source_record=expired, now=NOW)
    assert out["ingested"] == 0, out
    _assert_nothing_written(c)


def test_feed_ingest_approved_source_ingests_with_provenance():
    c, _ = _fresh()
    # Legacy in-memory approval enters only via the audited registration
    # path, which persists the source + approval history first.
    record = _approved("seller_feed")
    provenance.register_approved_source(c, record)
    out = feed_ingest.ingest_seller_items(
        c, [{"title": "AC unit", "price": 6500, "seller": "S", "island": "Male"}],
        source_record=record)
    assert out["ingested"] == 1, out
    row = c.execute("SELECT source, observed_at FROM offers").fetchone()
    assert row["source"] == "seller_feed" and row["observed_at"], dict(row)


def test_feed_ingest_per_item_source_is_gated_individually():
    c, _ = _fresh()
    provenance.register_approved_source(
        c, _approved("good_feed"))
    out = feed_ingest.ingest_seller_items(c, [
        {"title": "OK", "price": 1, "source": "good_feed"},
        {"title": "NO", "price": 1, "source": "bad_feed"},
    ])
    assert out["ingested"] == 1, out
    assert [r["title_raw"] for r in c.execute("SELECT title_raw FROM offers")] == ["OK"]


# --- feed_import (seller CSV/JSON files) ------------------------------------

def _csv(path):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["title", "price_mvr", "seller", "source"])
        w.writeheader()
        w.writerow({"title": "Item", "price_mvr": "100", "seller": "S", "source": ""})
    return path


def test_feed_import_unregistered_writes_nothing():
    c, _ = _fresh()
    out = feed_import.import_csv_feed(c, _csv(Path(tempfile.mkdtemp()) / "f.csv"))
    assert out["imported"] == 0, out
    _assert_nothing_written(c)


def test_feed_import_approved_via_db_registry_ingests():
    c, _ = _fresh()
    provenance.register_approved_source(c, _approved("seller_feed"))
    out = feed_import.import_csv_feed(c, _csv(Path(tempfile.mkdtemp()) / "f.csv"))
    assert out["imported"] == 1, out


# --- OSM service seeding ------------------------------------------------------

def _mirror():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE places (place_id TEXT PRIMARY KEY, fclass TEXT, name TEXT)")
    conn.execute("INSERT INTO places VALUES ('osm:node/1', 'pharmacy', 'Central Pharmacy')")
    return conn


def _agg():
    conn = sqlite3.connect(":memory:")
    conn.executescript((HERE / "schema.sql").read_text())
    return conn


def test_osm_unregistered_source_denied():
    agg = _agg()
    try:
        ingest_osm_services.ingest(_mirror(), agg)
    except provenance.ProvenanceDenied:
        pass
    else:
        raise AssertionError("unregistered osm_odbl must raise ProvenanceDenied")
    assert _counts(agg) == {"offers": 0, "providers": 0, "services": 0}


def test_osm_approved_source_ingests():
    agg = _agg()
    provenance.register_approved_source(agg, _approved("osm_odbl", lawful_basis="public_crawl"))
    out = ingest_osm_services.ingest(_mirror(), agg)
    assert out["offerings"] == 1, out
    row = agg.execute("SELECT source, observed_at FROM service_offerings").fetchone()
    assert row[0] == "osm_odbl" and row[1]


# --- maldives-scraper sqlite_sync ----------------------------------------------

def _sqlite_sync():
    p = HERE.parent / "maldives-scraper" / "storage" / "sqlite_sync.py"
    spec = importlib.util.spec_from_file_location("sqlite_sync_under_test", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_scraper_sync_unregistered_writes_nothing():
    mod = _sqlite_sync()
    db = Path(tempfile.mkdtemp()) / "agg.db"
    out = mod.sync([{"name": "Thing", "price_mvr": 10, "source": "mystery_web"}], db_path=db)
    assert out["added"] == 0, out
    c = store.connect(db)
    assert c.execute("SELECT COUNT(*) FROM offers").fetchone()[0] == 0


def test_scraper_sync_approved_source_ingests():
    mod = _sqlite_sync()
    db = Path(tempfile.mkdtemp()) / "agg.db"
    c = store.connect(db)
    store.init_db(c)
    provenance.register_approved_source(
        c, _approved("mystery_web", lawful_basis="public_crawl"))
    c.close()
    out = mod.sync([{"name": "Thing", "price_mvr": 10, "source": "mystery_web"}], db_path=db)
    assert out["added"] == 1, out


def test_build_migration_with_invalid_lawful_basis_denies_not_crashes():
    """Legacy build operator migration with an invalid lawful basis must
    deny the source (default-deny), not propagate an uncaught ValueError."""
    import build as build_mod

    c, _ = _fresh()
    migrate = {"lawful_basis": "vibes", "retention_days": 180,
               "approved_by": "ops_lead", "category": "legacy"}
    assert build_mod._may_ingest(c, "legacy_bad", migrate) is False
    # And it stays denied on a second attempt (no half-approved state).
    assert build_mod._may_ingest(c, "legacy_bad", migrate) is False
    rec = provenance.get_source(c, "legacy_bad")
    assert rec is None or not provenance.is_ingestible(rec, now=NOW)


def test_revoked_source_is_denied_after_approval():
    """Approve -> ingest OK -> revoke (reject in DB) -> ingest denied."""
    c, _ = _fresh()
    provenance.register_approved_source(c, _approved("seller_feed"))
    ok = feed_ingest.ingest_seller_items(
        c, [{"title": "Before revocation", "price": 1, "seller": "S"}])
    assert ok["ingested"] == 1, ok
    provenance.reject_source_in_db(c, "seller_feed", reason="revoked:key compromise")
    denied = feed_ingest.ingest_seller_items(
        c, [{"title": "After revocation", "price": 1, "seller": "S"}])
    assert denied["ingested"] == 0, denied
    titles = [r["title_raw"] for r in c.execute("SELECT title_raw FROM offers")]
    assert titles == ["Before revocation"], titles


def test_direct_store_bypass_is_denied():
    """Phase 3 boundary: calling store.upsert_* directly with an
    unregistered source must deny and write nothing (no side rows either)."""
    c, _ = _fresh()
    try:
        store.upsert_offer(c, title="Bypass Widget", price=1, seller="S",
                           source="unregistered_feed")
    except provenance.ProvenanceDenied:
        pass
    else:
        raise AssertionError("store.upsert_offer must deny unregistered source")
    _assert_nothing_written(c)
    assert c.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM sellers").fetchone()[0] == 0


def test_direct_store_service_bypass_is_denied():
    c, _ = _fresh()
    provenance.register_approved_source(c, _approved("seller_feed"))
    pid = store.upsert_service_provider(c, "Prov", scope="Plumbing")
    try:
        store.upsert_service_offering(
            c, provider_id=pid, service_scope="Plumbing", title="Leak fix",
            price=10, source="unregistered_feed")
    except provenance.ProvenanceDenied:
        pass
    else:
        raise AssertionError("store.upsert_service_offering must deny unregistered source")
    assert c.execute("SELECT COUNT(*) FROM service_offerings").fetchone()[0] == 0


def test_stale_approved_record_denied_after_db_revocation():
    """A retained approved SourceRecord must not survive DB revocation:
    the persistent registry is authoritative over caller-supplied records."""
    c, _ = _fresh()
    record = _approved("seller_feed")
    provenance.register_approved_source(c, record)
    ok = feed_ingest.ingest_seller_items(
        c, [{"title": "Before revocation", "price": 1, "seller": "S"}],
        source_record=record)
    assert ok["ingested"] == 1, ok
    provenance.reject_source_in_db(c, "seller_feed", reason="revoked:stale audit finding")
    denied = feed_ingest.ingest_seller_items(
        c, [{"title": "After revocation", "price": 1, "seller": "S"}],
        source_record=record)  # stale, pre-revocation record
    assert denied["ingested"] == 0, denied
    titles = [r["title_raw"] for r in c.execute("SELECT title_raw FROM offers")]
    assert titles == ["Before revocation"], titles


def test_direct_store_provider_bypass_is_denied():
    """upsert_service_provider must not write for an unapproved source."""
    c, _ = _fresh()
    try:
        store.upsert_service_provider(c, "Prov", scope="Plumbing",
                                      source="unregistered_feed")
    except provenance.ProvenanceDenied:
        pass
    else:
        raise AssertionError("upsert_service_provider must deny unregistered source")
    assert c.execute("SELECT COUNT(*) FROM service_providers").fetchone()[0] == 0


def _fabricated_approved(source):
    """An approved-looking record constructed by a caller, never persisted
    to the registry (no `sources` row, no `source_events` history)."""
    return provenance.SourceRecord(
        source=source, lawful_basis="contract", retention_days=180,
        permitted_access=True, status=provenance.STATUS_APPROVED,
        approved_by="fabricated_operator")


def test_unregistered_approved_record_denied_at_gate():
    """P0: a caller-supplied approved record with no registry row must not
    satisfy denial_reason/require_ingestible — the persistent registry is
    the only authority. Legacy records enter via register_approved_source
    (audited), never by trusting the in-memory object."""
    c, _ = _fresh()
    fabricated = _fabricated_approved("fabricated_feed")
    assert provenance.is_ingestible(fabricated, now=NOW)  # looks approved
    reason = provenance.denial_reason(
        c, "fabricated_feed", source_record=fabricated, now=NOW)
    assert reason and "not registered" in reason, reason
    try:
        provenance.require_ingestible(
            c, "fabricated_feed", source_record=fabricated, now=NOW)
    except provenance.ProvenanceDenied:
        pass
    else:
        raise AssertionError("require_ingestible must deny unregistered record")
    assert provenance.get_source(c, "fabricated_feed") is None


def test_fabricated_approved_record_cannot_write_through_store():
    """P0: direct store writes with a fabricated approved record deny and
    write nothing (no goods, providers, services, or registry rows)."""
    c, _ = _fresh()
    fabricated = _fabricated_approved("fabricated_feed")
    attempts = [
        lambda: store.upsert_offer(
            c, title="Fabricated Widget", price=1, seller="S",
            source="fabricated_feed", source_record=fabricated),
        lambda: store.upsert_service_provider(
            c, "Fabricated Prov", scope="Plumbing",
            source="fabricated_feed", source_record=fabricated),
        lambda: store.upsert_service_offering(
            c, provider_id="fabricated_prov", service_scope="Plumbing",
            title="Fabricated fix", price=10,
            source="fabricated_feed", source_record=fabricated),
    ]
    for attempt in attempts:
        try:
            attempt()
        except provenance.ProvenanceDenied:
            pass
        else:
            raise AssertionError("store must deny unregistered fabricated record")
    _assert_nothing_written(c)
    assert c.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM sellers").fetchone()[0] == 0
    assert provenance.get_source(c, "fabricated_feed") is None


def test_fabricated_approved_record_writes_nothing_via_feed_ingest():
    """P0: the feed path must also deny a fabricated approved record."""
    c, _ = _fresh()
    out = feed_ingest.ingest_seller_items(
        c, [{"title": "Fabricated Widget", "price": 1, "seller": "S"}],
        source_record=_fabricated_approved("seller_feed"))
    assert out["ingested"] == 0, out
    _assert_nothing_written(c)


def test_registry_roundtrip_and_migration_is_idempotent():
    c, _ = _fresh()
    provenance.register_approved_source(c, _approved("seller_feed"))
    provenance.register_approved_source(c, _approved("seller_feed"))  # re-migration: no dup, no downgrade
    rec = provenance.get_source(c, "seller_feed")
    assert rec is not None and provenance.is_ingestible(rec, now=NOW)
def test_feed_ingest_invalid_source_record_writes_nothing():
    """An approved-looking record with invalid fields is not ingestible."""
    c, _ = _fresh()
    bad = provenance.SourceRecord(
        source="invalid_feed",
        lawful_basis="contract",
        retention_days=180,
        permitted_access=True,
        status=provenance.STATUS_APPROVED,
        approved_by="ops_lead",
        category="not-a-real-category",
    )
    result = feed_ingest.ingest_seller_items(
        c,
        [{"title": "Should not write", "source": "invalid_feed", "price": 100}],
        source_record=bad,
        now=NOW,
    )
    assert result["goods"] == 0 and result["services"] == 0, result
    assert result["errors"], result
    assert result["errors"][0]["error"] == "source_not_approved", result
    _assert_nothing_written(c)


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
