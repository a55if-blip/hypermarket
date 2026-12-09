"""Auditability acceptance tests (2026-12-09 audit): persistent registry history.

Run: python3 test_provenance_audit.py
The registry must record source category, audit timestamps, and an append-only
approval/rejection history — a later rejection must not erase the earlier
approval from the record.
"""
from __future__ import annotations

import sqlite3
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import provenance  # noqa: E402
import store  # noqa: E402

NOW = "2026-12-08T00:00:00+00:00"


def _fresh():
    db = Path(tempfile.mkdtemp()) / "t.db"
    c = store.connect(db)
    store.init_db(c)
    return c


def _register(c, source="dhivo", category="web_crawl"):
    return provenance.register_source_in_db(
        c, source=source, lawful_basis="public_crawl", retention_days=90,
        permitted_access=True, category=category)


def test_register_and_approve_records_category_timestamps_and_history():
    c = _fresh()
    rec = _register(c)
    assert rec.category == "web_crawl", rec
    assert rec.registered_at and rec.updated_at, rec

    approved = provenance.approve_source_in_db(c, "dhivo", approved_by="ops_lead")
    assert approved.category == "web_crawl", approved
    assert approved.registered_at and approved.updated_at, approved
    assert provenance.is_ingestible(approved, now=NOW)

    history = provenance.get_source_history(c, "dhivo")
    events = [(h["event"], h["actor"]) for h in history]
    assert events == [("registered", None), ("approved", "ops_lead")], history
    assert all(h["created_at"] for h in history), history


def test_rejection_appends_history_without_erasing_approval():
    c = _fresh()
    _register(c)
    provenance.approve_source_in_db(c, "dhivo", approved_by="ops_lead")
    rejected = provenance.reject_source_in_db(c, "dhivo", reason="robots disallow")
    assert rejected.status == provenance.STATUS_REJECTED
    assert not provenance.is_ingestible(rejected, now=NOW)

    history = provenance.get_source_history(c, "dhivo")
    events = [(h["event"], h["actor"], h["reason"]) for h in history]
    assert events[0] == ("registered", None, None), history
    assert events[1] == ("approved", "ops_lead", None), history
    assert events[2] == ("rejected", None, "robots disallow"), history

    # Rejected can never be re-approved, and no approval event is forged.
    try:
        provenance.approve_source_in_db(c, "dhivo", approved_by="ops_lead")
    except ValueError:
        pass
    else:
        raise AssertionError("rejected source must not be approvable")
    assert [h["event"] for h in provenance.get_source_history(c, "dhivo")] == [
        "registered", "approved", "rejected"]


def test_category_roundtrips_through_legacy_migration():
    c = _fresh()
    rec = provenance.approve_source(
        provenance.register_source(
            source="seller_feed", lawful_basis="contract", retention_days=180,
            permitted_access=True, category="seller_feed"),
        approved_by="ops_lead")
    saved = provenance.register_approved_source(c, rec)
    assert saved.category == "seller_feed", saved
    assert saved.registered_at and saved.updated_at, saved
    history = provenance.get_source_history(c, "seller_feed")
    assert [h["event"] for h in history] == ["registered", "approved"], history
    # Idempotent re-migration adds no duplicate history.
    provenance.register_approved_source(c, rec)
    assert [h["event"] for h in provenance.get_source_history(c, "seller_feed")] == [
        "registered", "approved"]


def test_old_schema_registry_rows_survive_migration():
    conn = store.connect(Path(tempfile.mkdtemp()) / "old.db")
    conn.execute(
        "CREATE TABLE sources (source TEXT PRIMARY KEY, lawful_basis TEXT NOT NULL,"
        " retention_days INTEGER NOT NULL, permitted_access INTEGER NOT NULL DEFAULT 0,"
        " status TEXT NOT NULL, approved_by TEXT, rejection_reason TEXT, expires_at TEXT)")
    conn.execute(
        "INSERT INTO sources VALUES ('legacy_feed','contract',180,1,'approved',"
        "'ops_lead',NULL,NULL)")
    rec = provenance.get_source(conn, "legacy_feed")  # triggers lazy migration
    assert rec is not None and rec.source == "legacy_feed", rec
    assert rec.category == "unknown", rec           # defaulted, not fabricated
    assert provenance.is_ingestible(rec, now=NOW), rec
    assert provenance.get_source_history(conn, "legacy_feed") == []  # no forged history


def test_registry_and_history_survive_restart():
    """Close the DB and reopen it (application restart): approval + history intact."""
    db = Path(tempfile.mkdtemp()) / "restart.db"
    c = store.connect(db)
    store.init_db(c)
    _register(c, source="restart_feed", category="seller_feed")
    provenance.approve_source_in_db(c, "restart_feed", approved_by="ops_lead")
    c.close()

    reopened = store.connect(db)  # simulated restart: brand-new connection
    try:
        rec = provenance.get_source(reopened, "restart_feed")
        assert rec is not None and rec.category == "seller_feed", rec
        assert rec.approved_by == "ops_lead" and rec.registered_at, rec
        assert provenance.is_ingestible(rec, now=NOW), rec
        history = provenance.get_source_history(reopened, "restart_feed")
        assert [(h["event"], h["actor"]) for h in history] == [
            ("registered", None), ("approved", "ops_lead")], history
    finally:
        reopened.close()


def test_backup_and_restore_preserves_registry_history_and_offers():
    """Local recovery drill: SQLite backup API copy restores registry,
    approval history, and ingested offers intact on a fresh file."""
    import feed_ingest

    src_path = Path(tempfile.mkdtemp()) / "live.db"
    c = store.connect(src_path)
    store.init_db(c)
    rec = provenance.register_source(
        source="seller_feed", lawful_basis="contract", retention_days=180,
        permitted_access=True, category="seller_feed")
    provenance.register_approved_source(
        c, provenance.approve_source(rec, approved_by="ops_lead"))
    out = feed_ingest.ingest_seller_items(
        c, [{"title": "Backup Widget", "price": 99, "seller": "Shop"}])
    assert out["ingested"] == 1, out

    restored_path = Path(tempfile.mkdtemp()) / "restored.db"
    dest = store.connect(restored_path)
    try:
        c.backup(dest)
    finally:
        c.close()

    restored = store.connect(restored_path)
    try:
        source = provenance.get_source(restored, "seller_feed")
        assert source is not None and provenance.is_ingestible(source, now=NOW), source
        events = [h["event"] for h in provenance.get_source_history(restored, "seller_feed")]
        assert events == ["registered", "approved"], events
        row = restored.execute(
            "SELECT title_raw, source FROM offers WHERE title_raw = 'Backup Widget'"
        ).fetchone()
        assert row is not None and row["source"] == "seller_feed", row
        # Gate still default-denies on the restored copy.
        denied = feed_ingest.ingest_seller_items(
            restored, [{"title": "Nope", "price": 1, "source": "unregistered_feed"}])
        assert denied["ingested"] == 0, denied
    finally:
        restored.close()


def test_name_origin_and_decision_timestamps_recorded():
    c = _fresh()
    provenance.register_source_in_db(
        c, source="dhivo", lawful_basis="public_crawl", retention_days=90,
        permitted_access=True, category="web_crawl",
        name="Dhivo Deals", origin="https://dhivo.example/feed")
    approved = provenance.approve_source_in_db(c, "dhivo", approved_by="ops_lead")
    assert approved.name == "Dhivo Deals" and approved.origin == "https://dhivo.example/feed", approved
    assert approved.approved_at and approved.registered_at, approved
    assert approved.revoked_at is None, approved

    revoked = provenance.reject_source_in_db(c, "dhivo", reason="revoked:rights withdrawn")
    assert revoked.revoked_at and revoked.approved_at, revoked  # both decisions stamped
    assert revoked.name == "Dhivo Deals", revoked
    history = provenance.get_source_history(c, "dhivo")
    assert history[-1]["reason"] == "revoked:rights withdrawn", history


def test_history_for_unknown_source_is_empty():
    c = _fresh()
    assert provenance.get_source_history(c, "never_registered") == []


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
