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


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
