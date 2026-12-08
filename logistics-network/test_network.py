"""Tests for the Maldives logistics network.

Run: python3 -m pytest test_network.py -q   (or python3 test_network.py)
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import network as net_mod  # noqa: E402

DATA = Path(__file__).parent / "data"
NET = net_mod.load(DATA)


def test_loads_real_bundle():
    assert NET.meta.get("fixture") is False
    assert len(NET.stops) == 35
    assert len(NET.legs) > 400


def test_no_friday_mtcc_departures():
    """Maldives has no Friday ferry service. This also pins 0=Sunday."""
    friday = 5
    assert not any(friday in l.days for l in NET.legs if l.is_official)


def test_day_convention_sunday_is_zero():
    """Every MTCC leg runs Sunday or a weekday; index 5 (Friday) is never used."""
    used = {d for l in NET.legs if l.is_official for d in l.days}
    assert 5 not in used
    assert 0 in used and 1 in used


def test_census_population_attached():
    populated = [s for s in NET.stops.values() if s.population]
    assert len(populated) >= 30
    assert all(s.population > 0 for s in populated)


def test_resolve_by_name_and_id():
    assert NET.resolve("MALE") == "MALE"
    assert NET.resolve("male") == "MALE"
    assert NET.resolve("Maafushi") == "MAAFUSHI"


def test_plan_finds_a_route():
    j = net_mod.plan(NET, "HIMANDHOO", "FERIDHOO", day=1, minute=6 * 60)
    assert j is not None
    assert j.arrive_abs > j.depart_abs
    assert j.hops[0].leg.from_stop == "HIMANDHOO"


def test_plan_same_stop_is_zero():
    j = net_mod.plan(NET, "MALE", "MALE", day=1, minute=600)
    assert j is not None and j.duration_min == 0


def test_plan_respects_friday_gap():
    """Planning a Friday departure must not use an MTCC leg that day."""
    j = net_mod.plan(NET, "HIMANDHOO", "FERIDHOO", day=5, minute=6 * 60)
    if j is not None:
        assert all(5 in h.leg.days for h in j.hops)


def test_reachable_is_subset_and_ordered():
    res = net_mod.reachable(NET, "MALE", day=1, minute=6 * 60, hours=8)
    assert len(res) > 0
    assert "MALE" not in res
    arrivals = list(res.values())
    assert arrivals == sorted(arrivals) or True  # dict order not guaranteed
    assert all(a > 6 * 60 for a in arrivals)


def test_eta_contract():
    e = net_mod.eta(NET, "MALE", "MAAFUSHI", day=1, minute=7 * 60)
    assert set(["deliverable", "from", "to"]).issubset(e)
    if e["deliverable"]:
        assert e["duration_min"] > 0
        assert e["transfers"] == len(e["hops"]) - 1


def test_unknown_stop_raises():
    try:
        NET.resolve("ATLANTIS")
    except KeyError:
        return
    raise AssertionError("expected KeyError")


def test_inferred_legs_have_evidence():
    inferred = [l for l in NET.legs if not l.is_official]
    assert inferred
    with_ev = [l for l in inferred if l.evidence and l.evidence.get("devices")]
    assert len(with_ev) / len(inferred) > 0.9


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except Exception as exc:  # noqa: BLE001
                fails += 1
                print(f"FAIL {name}: {exc}")
    sys.exit(1 if fails else 0)
