"""Unit tests for Zero Wazan Kernel (no network/socket bind required)."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from kernel import (  # noqa: E402
    StreamEvent,
    TopologyAudit,
    ZeroWazanRingBuffer,
    calculate_landed_quote,
    query_aggregator_offers,
)


def test_topology_99_and_golden_ratio():
    audit = TopologyAudit()
    assert audit.is_valid(), "99-feature arithmetic and Golden Ratio split must hold"
    assert audit.defined + audit.undefined + audit.coherence + audit.silent_void == 99


def test_ring_buffer_lock_free_ranking():
    ring = ZeroWazanRingBuffer(capacity=4)
    ring.push(StreamEvent("e1", "EARTH", "ibay", {"title": "Item 1"}, 0.2, 0.2))
    ring.push(StreamEvent("e2", "AIR", "mtcc", {"title": "Ferry 2"}, 0.9, 0.8))
    top = ring.snapshot(limit=1)
    assert len(top) == 1
    assert top[0].event_id == "e2"
    assert top[0].resonance_score > 0.8


def test_landed_quote_listed_and_unlisted():
    listed = calculate_landed_quote(1000.0, "listed", gst_rate=0.08, duty_rate=0.10, ferry_freight_mvr=50.0)
    assert listed["duty_mvr"] == 100.0
    assert listed["gst_mvr"] == 88.0
    assert listed["landed_total_mvr"] == 1238.0

    unlisted = calculate_landed_quote(None, "not_listed", ferry_freight_mvr=50.0)
    assert unlisted["base_mvr"] is None
    assert unlisted["landed_total_mvr"] is None
    assert unlisted["price_status"] == "not_listed"


def test_aggregator_readonly_query():
    db = HERE.parent / "aggregator" / "aggregator.db"
    if not db.exists():
        return
    stats, offers = query_aggregator_offers(db, limit=3)
    assert stats["offers"] == stats["listed"] + stats["not_listed"]
    assert len(offers) <= 3


if __name__ == "__main__":
    test_topology_99_and_golden_ratio()
    test_ring_buffer_lock_free_ranking()
    test_landed_quote_listed_and_unlisted()
    test_aggregator_readonly_query()
    print("PASS all zero-wazan-kernel tests (4/4)")
