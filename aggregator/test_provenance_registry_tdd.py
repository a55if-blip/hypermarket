"""TDD specification for the persistent provenance registry.

FIRST RUN must show RED on the restart-history test. The four ingestion routes
are deliberately NOT touched by this stage.

Run: python3 test_provenance_registry_tdd.py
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

NOW = "2026-12-09T00:00:00+00:00"
EXPIRED = "2026-12-01T00:00:00+00:00"


def _db():
    return Path(tempfile.mkdtemp()) / "registry.db"


def _approved(path, source="approved_feed"):
    c = store.connect(path)
    provenance.register_source_in_db(
        c, source=source, lawful_basis="contract", retention_days=180,
        permitted_access=True, actor="ops_lead")
    provenance.approve_source_in_db(c, source, approved_by="ops_lead")
    c.close()
    return path


def test_unregistered_source_is_rejected():
    c = store.connect(_db())
    reason = provenance.denial_reason(c, "never_seen", now=NOW)
    assert reason and "not registered" in reason, reason
    c.close()


def test_pending_source_is_rejected():
    c = store.connect(_db())
    provenance.register_source_in_db(
        c, source="pending_feed", lawful_basis="contract", retention_days=180,
        permitted_access=True, actor="ops_lead")
    reason = provenance.denial_reason(c, "pending_feed", now=NOW)
    assert reason and "not approved" in reason, reason
    c.close()


def test_rejected_source_is_rejected():
    c = store.connect(_db())
    provenance.register_source_in_db(
        c, source="rejected_feed", lawful_basis="contract", retention_days=180,
        permitted_access=True, actor="ops_lead")
    provenance.reject_source_in_db(c, "rejected_feed", reason="robots disallow")
    reason = provenance.denial_reason(c, "rejected_feed", now=NOW)
    assert reason and "rejected" in reason, reason
    c.close()


def test_invalid_and_expired_approvals_are_rejected():
    c = store.connect(_db())
    provenance.register_source_in_db(
        c, source="expired_feed", lawful_basis="contract", retention_days=180,
        permitted_access=True, actor="ops_lead")
    provenance.approve_source_in_db(c, "expired_feed", approved_by="ops_lead", expires_at=EXPIRED)
    reason = provenance.denial_reason(c, "expired_feed", now=NOW)
    assert reason and "expired" in reason, reason

    bad = provenance.SourceRecord(
        source="bad_feed", lawful_basis="contract", retention_days=0,
        permitted_access=True, status=provenance.STATUS_APPROVED,
        approved_by="ops_lead")
    bad_reason = provenance.denial_reason(c, "bad_feed", source_record=bad, now=NOW)
    # Unregistered records are denied as unregistered regardless of their
    # fields — a caller-supplied record is never authoritative (P0).
    assert bad_reason and "not registered" in bad_reason, bad_reason
    c.close()


def test_approved_source_is_accepted():
    c = store.connect(_db())
    provenance.register_source_in_db(
        c, source="good_feed", lawful_basis="contract", retention_days=180,
        permitted_access=True, actor="ops_lead")
    provenance.approve_source_in_db(c, "good_feed", approved_by="ops_lead")
    assert provenance.denial_reason(c, "good_feed", now=NOW) is None
    c.close()


def test_registry_and_history_survive_application_restart():
    path = _db()
    c = store.connect(path)
    provenance.register_source_in_db(
        c, source="restart_feed", lawful_basis="contract", retention_days=180,
        permitted_access=True, actor="ops_lead")
    provenance.approve_source_in_db(c, "restart_feed", approved_by="ops_lead")
    provenance.reject_source_in_db(
        c, "restart_feed", reason="licence withdrawn", actor="ops_lead")
    c.close()

    reopened = store.connect(path)  # simulates application restart
    record = provenance.get_source(reopened, "restart_feed")
    assert record is not None and record.status == provenance.STATUS_REJECTED, record
    assert record.registered_at and record.updated_at, record
    history = provenance.get_source_history(reopened, "restart_feed")
    assert [(h["event"], h["actor"], h["reason"]) for h in history] == [
        ("registered", "ops_lead", None),
        ("approved", "ops_lead", None),
        ("rejected", "ops_lead", "licence withdrawn"),
    ], history
    assert all(h["created_at"] for h in history), history
    reopened.close()


if __name__ == "__main__":
    import traceback
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except Exception as exc:
                fails += 1
                print(f"FAIL {name}: {type(exc).__name__}: {exc}")
                traceback.print_exc()
    sys.exit(1 if fails else 0)
