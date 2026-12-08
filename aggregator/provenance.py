"""FR-003/A2: source provenance, approval status and retention ingestion gate.

A lead source is not ingestible just because fields are non-empty. It must be
registered, approved by a named operator, carry a recognised lawful basis, have
permitted access recorded, and keep data no longer than MAX_RETENTION_DAYS.

The gate is pure: `SourceRecord` is an immutable value and storage stays with
the caller. Existing `ingestion_gate(source=..., lawful_basis=..., retention_days=...)`
calls keep working as a field-completeness check; `is_ingestible(record)` is the
full approval-flow check.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

LAWFUL_BASES = frozenset({
    "public_crawl",
    "user_consent",
    "contract",
    "legitimate_interest",
    "legal_obligation",
})
MAX_RETENTION_DAYS = 365

STATUS_PENDING = "pending"
STATUS_APPROVED = "approved"
STATUS_REJECTED = "rejected"


@dataclass(frozen=True)
class SourceRecord:
    source: str
    lawful_basis: str
    retention_days: int
    permitted_access: bool = False
    status: str = STATUS_PENDING
    approved_by: str | None = None
    rejection_reason: str | None = None


def _field_error(*, source: str, lawful_basis: str, retention_days: int) -> str | None:
    if not source or not source.strip():
        return "source is required"
    if not lawful_basis or not lawful_basis.strip():
        return "lawful basis is required"
    if lawful_basis not in LAWFUL_BASES:
        return f"unknown lawful basis: {lawful_basis}"
    if retention_days <= 0:
        return "retention must be positive"
    if retention_days > MAX_RETENTION_DAYS:
        return f"retention {retention_days}d exceeds cap {MAX_RETENTION_DAYS}d"
    return None


def ingestion_gate(*, source: str, lawful_basis: str, retention_days: int) -> bool:
    """True when the source's rights and retention fields are recorded and valid."""
    return _field_error(
        source=source, lawful_basis=lawful_basis, retention_days=retention_days
    ) is None


def register_source(
    *,
    source: str,
    lawful_basis: str,
    retention_days: int,
    permitted_access: bool = False,
) -> SourceRecord:
    """Register a lead source in pending state; pending sources never ingest."""
    return SourceRecord(
        source=source.strip() if source else source,
        lawful_basis=lawful_basis.strip() if lawful_basis else lawful_basis,
        retention_days=retention_days,
        permitted_access=permitted_access,
    )


def approval_error(record: SourceRecord) -> str | None:
    """Why a record cannot be approved/ingested, or None when it can."""
    if record.status == STATUS_REJECTED:
        return "source is rejected"
    field_error = _field_error(
        source=record.source,
        lawful_basis=record.lawful_basis,
        retention_days=record.retention_days,
    )
    if field_error:
        return field_error
    if not record.permitted_access:
        return "permitted access must be recorded"
    return None


def approve_source(record: SourceRecord, approved_by: str) -> SourceRecord:
    """Approve a pending record. Raises ValueError when it is not approvable."""
    if not approved_by or not approved_by.strip():
        raise ValueError("a named operator is required to approve a source")
    error = approval_error(record)
    if error:
        raise ValueError(f"cannot approve source {record.source!r}: {error}")
    return replace(
        record,
        status=STATUS_APPROVED,
        approved_by=approved_by.strip(),
        rejection_reason=None,
    )


def reject_source(record: SourceRecord, reason: str) -> SourceRecord:
    """Reject a source; rejected sources can never be approved."""
    return replace(
        record,
        status=STATUS_REJECTED,
        approved_by=None,
        rejection_reason=reason.strip() or "rejected",
    )


def is_ingestible(record: SourceRecord) -> bool:
    """Full gate: approved by an operator and all provenance fields valid."""
    return (
        record.status == STATUS_APPROVED
        and bool(record.approved_by)
        and approval_error(record) is None
    )
