"""Tests for FR-003/A2 source provenance ingestion gate. Run: python3 test_provenance.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import provenance


def test_ingestion_gate_accepts_recorded_source():
    assert provenance.ingestion_gate(source="ibay", lawful_basis="public_crawl", retention_days=30) is True


def test_ingestion_gate_rejects_missing_lawful_basis():
    assert provenance.ingestion_gate(source="ibay", lawful_basis="", retention_days=30) is False


def test_ingestion_gate_rejects_missing_retention():
    assert provenance.ingestion_gate(source="ibay", lawful_basis="public_crawl", retention_days=0) is False


def test_ingestion_gate_rejects_missing_source():
    assert provenance.ingestion_gate(source="", lawful_basis="public_crawl", retention_days=30) is False


# --- lead-source approval flow -------------------------------------------

def _pending(**overrides):
    fields = dict(source="dhivo", lawful_basis="public_crawl", retention_days=30,
                  permitted_access=True)
    fields.update(overrides)
    return provenance.register_source(**fields)


def test_registered_source_is_pending_and_gate_is_default_deny():
    record = _pending()
    assert record.status == provenance.STATUS_PENDING
    assert provenance.is_ingestible(record) is False


def test_approved_source_is_ingestible():
    approved = provenance.approve_source(_pending(), approved_by="ops_lead")
    assert approved.status == provenance.STATUS_APPROVED
    assert approved.approved_by == "ops_lead"
    assert provenance.is_ingestible(approved) is True


def test_approval_requires_named_operator():
    try:
        provenance.approve_source(_pending(), approved_by="  ")
    except ValueError as err:
        assert "operator" in str(err)
    else:
        raise AssertionError("blank approver must be rejected")


def test_unknown_lawful_basis_cannot_be_approved():
    try:
        provenance.approve_source(_pending(lawful_basis="vibes"), approved_by="ops_lead")
    except ValueError as err:
        assert "lawful basis" in str(err)
    else:
        raise AssertionError("unknown lawful basis must be rejected")


def test_retention_beyond_cap_cannot_be_approved():
    try:
        provenance.approve_source(
            _pending(retention_days=provenance.MAX_RETENTION_DAYS + 1), approved_by="ops_lead")
    except ValueError as err:
        assert "retention" in str(err)
    else:
        raise AssertionError("over-cap retention must be rejected")


def test_source_without_permitted_access_cannot_be_approved():
    try:
        provenance.approve_source(_pending(permitted_access=False), approved_by="ops_lead")
    except ValueError as err:
        assert "permitted access" in str(err)
    else:
        raise AssertionError("missing permitted access must be rejected")


def test_rejected_source_never_ingests():
    rejected = provenance.reject_source(_pending(), reason="robots disallow")
    assert rejected.status == provenance.STATUS_REJECTED
    assert rejected.rejection_reason == "robots disallow"
    assert provenance.is_ingestible(rejected) is False
    try:
        provenance.approve_source(rejected, approved_by="ops_lead")
    except ValueError as err:
        assert "rejected" in str(err)
    else:
        raise AssertionError("a rejected source must not be approvable")


def test_approval_is_immutable_and_does_not_mutate_input():
    pending = _pending()
    approved = provenance.approve_source(pending, approved_by="ops_lead")
    assert pending.status == provenance.STATUS_PENDING
    assert approved is not pending


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
