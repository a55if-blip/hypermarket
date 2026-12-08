"""Tests. Run: python3 test_exceptions.py"""
from __future__ import annotations

import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import rules, store


def fresh():
    db = Path(tempfile.mkdtemp()) / "e.db"
    c = store.connect(db)
    store.init_db(c)
    return c


def test_raise_records_and_logs():
    c = fresh()
    e = store.raise_exception(c, type_="DELAY", package_id="pkg_1", detail="ferry late")
    assert e["severity"] == "S2"
    assert e["status"] == "OPEN"
    assert e["events"][0]["action"] == "RAISED"


def test_unknown_type_rejected():
    c = fresh()
    try:
        store.raise_exception(c, type_="TELEPORTED", package_id="p")
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_unknown_severity_rejected():
    c = fresh()
    try:
        store.raise_exception(c, type_="DELAY", package_id="p", severity="S9")
    except ValueError:
        return
    raise AssertionError("expected ValueError")

def test_sla_by_severity():
    at = datetime(2026, 12, 1, tzinfo=timezone.utc)
    assert (rules.resolve_due(at, "S1") - at).total_seconds() == 24 * 3600
    assert (rules.resolve_due(at, "S3") - at).total_seconds() == 96 * 3600
    assert (rules.ack_due(at, "S1") - at).total_seconds() == 4 * 3600


def test_a_item_s1_escalates_automatically():
    c = fresh()
    e = store.raise_exception(c, type_="STOCKOUT_RISK", package_id="p", is_a_item=True)
    assert e["status"] == "ESCALATED"
    assert "ESCALATED" in [x["action"] for x in e["events"]]


def test_s3_stays_open_no_auto_escalation():
    # S1 raises at level 2 by design (4h ack), so it always escalates.
    # A level-1 severity must stay OPEN until a human moves it.
    c = fresh()
    e = store.raise_exception(c, type_="ADDRESS_FAILURE", package_id="p")
    assert e["severity"] == "S3"
    assert e["status"] == "OPEN"
    assert e["escalated_at"] is None


def test_a_item_s1_escalates_one_level_higher():
    c = fresh()
    plain = store.raise_exception(c, type_="STOCKOUT_RISK", package_id="a")
    c2 = fresh()
    aitem = store.raise_exception(c2, type_="STOCKOUT_RISK", package_id="b", is_a_item=True)
    pa = [x["note"] for x in plain["events"] if x["action"] == "ESCALATED"][0]
    aa = [x["note"] for x in aitem["events"] if x["action"] == "ESCALATED"][0]
    assert "L3" in aa and "L2" in pa, (pa, aa)


def test_escalation_beyond_max_rejected():
    c = fresh()
    e = store.raise_exception(c, type_="DELAY", package_id="p")
    try:
        store.escalate(c, e["id"], to_level=99, actor="planner")
    except ValueError:
        return
    raise AssertionError("expected ValueError")

def test_resolve_logs_and_sets_status():
    c = fresh()
    e = store.raise_exception(c, type_="DAMAGE", package_id="p")
    r = store.resolve(c, e["id"], "replaced box, buyer notified")
    assert r["status"] == "RESOLVED"
    assert r["resolution"] == "replaced box, buyer notified"
    assert [x["action"] for x in r["events"]][-1] == "RESOLVED"


def test_breached_reports_overdue():
    c = fresh()
    e = store.raise_exception(c, type_="LOST", package_id="p")
    past = datetime.now(timezone.utc) + timedelta(hours=48)
    rows = store.breached(c, at=past)
    assert any(r["id"] == e["id"] for r in rows)
    assert rows[0]["hours_late"] > 0


def test_resolved_not_breached():
    c = fresh()
    e = store.raise_exception(c, type_="LOST", package_id="p")
    store.resolve(c, e["id"], "found")
    past = datetime.now(timezone.utc) + timedelta(hours=48)
    assert not any(r["id"] == e["id"] for r in store.breached(c, at=past))

def test_triggers_fire():
    assert rules.trigger_stockout_risk(5, is_a_item=True) == "S1"
    assert rules.trigger_stockout_risk(5, is_a_item=False) is None
    assert rules.trigger_lead_time_increase(14, 21) == "S2"
    assert rules.trigger_lead_time_increase(14, 15) is None
    assert rules.trigger_excess(30.0) == "S3"
    assert rules.trigger_excess(10.0) is None
    assert rules.trigger_phantom(200, 40) == "S1"
    assert rules.trigger_phantom(200, 190) is None
    assert rules.trigger_no_custody_scan(30, 24) == "S1"
    assert rules.trigger_no_custody_scan(10, 24) is None


def test_every_type_has_valid_severity():
    for t, (sev, desc) in rules.EXCEPTION_TYPES.items():
        assert sev in rules.VALID_SEVERITIES, t
        assert desc, t


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    print("(all passed)" if not fails else f"{fails} FAILED")
    sys.exit(1 if fails else 0)
