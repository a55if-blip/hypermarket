"""FR-003/A2: source provenance + retention ingestion gate."""
from __future__ import annotations


def ingestion_gate(*, source: str, lawful_basis: str, retention_days: int) -> bool:
    """True when the source's rights and retention are recorded and sufficient."""
    if not source or not source.strip():
        return False
    if not lawful_basis or not lawful_basis.strip():
        return False
    if retention_days <= 0:
        return False
    return True
