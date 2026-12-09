"""Run: python3 test_hyper.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import HyperOS, HyperError  # noqa: E402


def feed(os_, island, n, prefix):
    for i in range(n):
        os_.ingest(f"{prefix}-{i}", "order_placed", island=island, category="electronics", amount_mvr=450)


def test_ingest_idempotent_and_validated():
    os_ = HyperOS()
    r1 = os_.ingest("e1", "order_placed", island="HITHADHOO", category="boats")
    r2 = os_.ingest("e1", "order_placed", island="HITHADHOO", category="boats")  # retry/offline resend
    assert r1["inserted"] and r2["duplicate"] and not r2["inserted"]
    assert os_.health()["events"] == 1  # chaos absorbed: counted once
    for bad in (lambda: os_.ingest("e2", "moon_landing"), lambda: os_.ingest("", "order_placed")):
        try:
            bad(); raise AssertionError("should reject")
        except HyperError:
            pass


def test_self_structuring_pickup_then_hub():
    os_ = HyperOS()
    feed(os_, "HITHADHOO", 25, "hit")           # >= pickup threshold (20), < hub (120)
    feed(os_, "MALE", 130, "mal")               # >= hub threshold
    made = os_.analyze(pickup_threshold=20, hub_threshold=120, lane_threshold=8, category_threshold=10_000)
    kinds = {(m["kind"], m["subject"]) for m in made}
    assert ("PROMOTE_PICKUP_POINT", "pickup:HITHADHOO") in kinds
    assert ("OPEN_MICRO_HUB", "hub:MALE") in kinds
    # idempotent analysis: re-running creates no duplicates
    assert os_.analyze(pickup_threshold=20, hub_threshold=120, lane_threshold=8, category_threshold=10_000) == []


def test_consolidation_route_from_cargo_lanes():
    os_ = HyperOS()
    for i in range(9):
        os_.ingest(f"lane-{i}", "cargo_booked", island="MALE", ref="MALE->HITHADHOO")
    made = os_.analyze(lane_threshold=8, pickup_threshold=10_000, hub_threshold=10_000, category_threshold=10_000)
    assert any(m["kind"] == "CONSOLIDATION_ROUTE" and "MALE->HITHADHOO" in m["subject"] for m in made)


def test_proposal_lifecycle_requires_human_approval():
    os_ = HyperOS()
    feed(os_, "KULHUDHUFFUSHI", 30, "kul")
    pid = os_.analyze(pickup_threshold=20, hub_threshold=10_000, lane_threshold=10_000, category_threshold=10_000)[0]["id"]
    try:
        os_.activate(pid, "sys")  # cannot self-execute
        raise AssertionError("activate before approve should fail")
    except HyperError:
        pass
    os_.decide(pid, approve=True, actor="owner-asif")
    os_.activate(pid, "owner-asif")
    assert os_.proposals("ACTIVE")[0]["id"] == pid
    assert os_.health()["events"] >= 32  # 30 orders + 2 system events, all in one ledger


def test_supply_demand_counters_speed_surface():
    os_ = HyperOS()
    feed(os_, "MAAFUSHI", 5, "maf")
    os_.ingest("s1", "listing_created", island="MAAFUSHI", category="furniture")
    h = os_.health()
    assert h["top_demand_islands"][0]["island"] == "MAAFUSHI"
    supplies = [dict(r) for r in os_.db.execute("SELECT * FROM counters WHERE kind='supply_by_island'")]
    assert supplies and supplies[0]["value"] == 1  # materialised counter, no ledger rescan needed


def test_facilities_all_carry_99_narration():
    from engine import FACILITIES_99
    assert len(FACILITIES_99) >= 8
    for facility, names in FACILITIES_99.items():
        assert len(names) == 3 and all(names), (facility, names)  # L1/L2/L3 Name per facility




def test_fefo_risk_proposal():
    import time as _t
    os_ = HyperOS()
    now = _t.time()
    for i in range(6):
        os_.ingest(f"fefo-{i}", "stock_low", island="MALE", category="fish",
                   payload={"goods_class": "perishable", "expiry_at": now + 3600}, at=now)
    # far-expiry perishables must NOT raise risk
    os_.ingest("fefo-far", "stock_low", island="MALE", category="fish",
               payload={"goods_class": "perishable", "expiry_at": now + 30 * 86400}, at=now)
    made = os_.analyze(fefo_threshold=5, pickup_threshold=10_000, hub_threshold=10_000,
                       lane_threshold=10_000, category_threshold=10_000)
    assert any(m["kind"] == "FEFO_REVIEW" and "MALE:fish" in m["subject"] for m in made), made


def test_costed_proposal_evidence():
    import json as _json
    os_ = HyperOS()
    feed(os_, "GAN", 25, "gan")  # feed() uses amount 450 each
    os_.analyze(pickup_threshold=20, hub_threshold=10_000, lane_threshold=10_000, category_threshold=10_000)
    p = [x for x in os_.proposals("PROPOSED") if x["subject"] == "pickup:GAN"][0]
    ev = _json.loads(p["evidence_json"])
    assert ev["estimated_value_mvr"] == 25 * 450, ev  # observed ledger value, not an invented quote


def test_forecast_baseline_selection():
    import time as _t
    from forecast import forecast_island, WEEK
    os_ = HyperOS()
    now = int(_t.time())
    series = [10, 12, 11, 13, 12, 14, 13, 15, 14, 16]  # 10 weeks, gentle trend+rhythm
    idx = 0
    for w, count in enumerate(series):
        for _ in range(count):
            os_.ingest(f"fc-{idx}", "order_placed", island="KULHUDHUFFUSHI", at=(now - (len(series) - w) * WEEK) + idx)
            idx += 1
    f = forecast_island(os_, "KULHUDHUFFUSHI", now=now)
    assert f["weeks_observed"] >= 10 and f["forecast_next_week"] > 0
    assert f["method"] in ("naive", "moving_average4", "seasonal_naive4")
    assert f["backtest_mae"], f
    empty = forecast_island(os_, "NOWHERE")
    assert empty["forecast_next_week"] == 0.0 and empty["method"] == "none"


def test_adapters_tracking_and_catalogue_idempotent():
    import sqlite3 as _sq
    import tempfile as _tf
    from adapters import emit_from_tracking, emit_from_maldiv_catalogue
    os_ = HyperOS()
    # tracking adapter against the repo's real tracking.db (read-only use)
    r1 = emit_from_tracking(os_)
    assert r1["emitted"] > 0, r1
    r2 = emit_from_tracking(os_)
    assert r2["emitted"] == 0 and r2["duplicates"] == r1["emitted"], (r1, r2)  # rerun changes nothing
    # Mal.Div catalogue adapter against the real data.js (420 products)
    c1 = emit_from_maldiv_catalogue(os_)
    assert c1["emitted"] >= 400, c1
    c2 = emit_from_maldiv_catalogue(os_)
    assert c2["emitted"] == 0 and c2["duplicates"] == c1["emitted"], (c1, c2)


def test_plan_route_nationwide_and_honest_gap():
    from adapters import plan_route
    inside = plan_route("MALE", "RASDHOO", day=1, minute=540)
    assert inside["verified"] and inside["graph"] in ("central", "nationwide"), inside
    far = plan_route("MALE", "HITHADHOO", day=1, minute=480)
    # source bundle does not link Male<->Addu within horizon: honest unverified, never invented
    assert far["verified"] is False and "cargo-exchange" in far["note"], far


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print(f"PASS {t.__name__}")
    print(f"\n(all {len(tests)} passed)")
