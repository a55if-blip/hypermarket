"""Tests. Run: python3 test_demand.py"""
from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import classify, forecast, safety, opex

# --- classification ------------------------------------------------------- #

def test_cv_flat_series_is_x():
    assert classify.xyz_class([100, 100, 100, 100]) == "X"


def test_cv_erratic_is_z():
    assert classify.xyz_class([0, 500, 0, 900, 5]) == "Z"


def test_cv_moderate_is_y():
    # CV = 0.592 -> Y band (0.5-1.0)
    assert abs(classify.coefficient_of_variation([50, 200, 60, 190, 100]) - 0.592) < 0.01
    assert classify.xyz_class([50, 200, 60, 190, 100]) == "Y"


def test_cv_none_on_thin_data():
    assert classify.coefficient_of_variation([5]) is None
    assert classify.xyz_class([5]) == "X"


def test_abc_dominant_item_is_a():
    r = classify.abc_class([("big", 800)] + [(f"s{i}", 10) for i in range(9)])
    assert r["big"] == "A"


def test_abc_empty():
    assert classify.abc_class([]) == {}


def test_abc_all_zero_falls_back_to_c():
    r = classify.abc_class([("a", 0), ("b", 0)])
    assert set(r.values()) == {"C"}


def test_segment_combines_both():
    # Flat demand -> X, dominant margin -> A
    assert classify.segment(800, [100, 100, 100]) == "AX"

# --- pattern detection + method selection --------------------------------- #

def test_detect_new_product():
    assert forecast.detect_pattern([], is_new=True) == "new_product"


def test_detect_promo():
    assert forecast.detect_pattern([10, 10, 10], has_promo=True) == "promotional"


def test_detect_intermittent():
    s = [0, 0, 0, 5, 0, 0, 0, 0, 3, 0]
    assert forecast.detect_pattern(s) == "intermittent"


def test_detect_trending():
    s = [10, 11, 12, 13, 20, 25, 30, 40]
    assert forecast.detect_pattern(s) == "trending"


def test_detect_stable():
    s = [100, 102, 99, 101, 100, 103, 98, 100]
    assert forecast.detect_pattern(s) == "stable"


def test_select_method_covers_all_patterns():
    for p in forecast.PATTERNS:
        m = forecast.select_method(p)
        assert m.primary and m.fallback and m.review_trigger
    try:
        forecast.select_method("wobbly")
    except ValueError:
        return
    raise AssertionError("expected ValueError")

# --- accuracy metrics ------------------------------------------------------ #

def test_wmape_known_value():
    a = [100, 100, 100]
    f = [110, 90, 100]
    # sum|err| = 10+10+0 = 20 ; sum|a| = 300
    assert abs(forecast.wmape(a, f) - 20 / 300) < 1e-9


def test_wmape_none_when_no_actuals():
    assert forecast.wmape([0, 0], [1, 1]) is None


def test_bias_sign_convention():
    # forecast above actual -> positive bias -> overstock risk
    assert forecast.bias([100], [120]) > 0
    assert forecast.bias([100], [80]) < 0


def test_bias_ok_threshold():
    assert forecast.bias_ok(0.03) is True
    assert forecast.bias_ok(0.12) is False
    assert forecast.bias_ok(None) is None


def test_tracking_signal_flags_drift():
    # Forecast persistently too low: error always positive.
    a = [100] * 10
    f = [80] * 10
    ts = forecast.tracking_signal(a, f)
    assert forecast.needs_intervention(ts) is True


def test_tracking_signal_zero_when_perfect():
    assert forecast.tracking_signal([1, 2, 3], [1, 2, 3]) == 0.0
    assert forecast.needs_intervention(0.0) is False


def test_mape_rejects_zero_actuals_only():
    assert forecast.mape([0], [5]) is None
    assert forecast.mape([10], [5]) is not None

# --- safety stock ---------------------------------------------------------- #

def test_safety_stock_demand_only_known_value():
    # SS = 1.65 * 10 * sqrt(4+1) = 36.90
    v = safety.safety_stock_demand_only(z=1.65, sigma_d=10, lead_time=4, review_period=1)
    assert abs(v - 36.895) < 0.01, v


def test_safety_stock_rejects_negative():
    try:
        safety.safety_stock_demand_only(z=1.65, sigma_d=-1, lead_time=4)
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_lead_time_variability_inflates():
    # Same demand sigma, but uncertain lead time -> more stock.
    demand_only = safety.safety_stock_demand_only(z=1.65, sigma_d=10, lead_time=7)
    with_lt = safety.safety_stock_with_lead_time(
        z=1.65, sigma_d=10, lead_time=7, avg_demand=50, sigma_lt=4)
    assert with_lt > demand_only, (demand_only, with_lt)


def test_high_lt_cv_needs_inflation():
    assert safety.needs_lead_time_inflation(avg_lt=10, sigma_lt=4) is True
    assert safety.needs_lead_time_inflation(avg_lt=10, sigma_lt=1) is False


def test_z_for_service_level_accuracy():
    assert abs(safety.z_for_service_level(0.95) - 1.65) < 0.02
    assert abs(safety.z_for_service_level(0.99) - 2.33) < 0.02


def test_segment_service_levels():
    assert safety.segment_service_level("AX") == (0.975, 1.96)
    assert safety.segment_service_level("CZ") == (0.85, 1.04)
    try:
        safety.segment_service_level("QZ")
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_eoq_known_value():
    # sqrt(2*1200*50/3) = sqrt(40000) = 200
    assert abs(safety.eoq(annual_demand=1200, order_cost=50, holding_cost_per_unit=3) - 200) < 1e-9


def test_round_to_case_pack():
    # EOQ 847 in cases of 24 -> 864
    assert safety.round_to_pack(847, 24) == 864
    assert safety.round_to_pack(10, 1) == 10


def test_inventory_position():
    # OH 100 + OO 50 - BO 10 - Committed 30 = 110
    assert safety.inventory_position(100, 50, 10, 30) == 110


def test_rop_plus_safety():
    # 20/day * 7 days + 50 safety = 190
    assert safety.reorder_point(avg_demand=20, lead_time=7, safety=50) == 190


def test_min_max():
    lo, hi = safety.min_max(avg_demand=20, lead_time=7, safety=50, e=864)
    assert lo == 190 and hi == 1054


# --- FR-013: held-out validation gate ------------------------------------- #

def test_held_out_allows_false_without_sufficient_evidence():
    # FR-013: no predictive claim ships without measured held-out validation.
    ev = forecast.evaluate_held_out(actual=[], forecast=[])
    assert ev.sufficient is False
    assert forecast.held_out_allows(ev) is False


def test_held_out_allows_true_with_measured_validation():
    actual = [100.0, 102.0, 99.0, 101.0, 100.0, 103.0, 98.0, 100.0, 97.0, 99.0]
    forecast_values = [101.0, 103.0, 98.0, 102.0, 99.0, 104.0, 97.0, 101.0, 98.0, 100.0]
    ev = forecast.evaluate_held_out(actual=actual, forecast=forecast_values)
    assert ev.sufficient is True
    assert forecast.held_out_allows(ev) is True


def test_held_out_blocks_thin_series_without_validation():
    # FR-013: a predictive claim needs held-out evidence; thin data is not enough.
    ev = forecast.evaluate_held_out(actual=[5.0], forecast=[6.0])
    assert ev.sufficient is False
    assert forecast.held_out_allows(ev) is False


# --- FR-013: opex per 1,000 observations ---------------------------------- #

def test_opex_per_1000_known_value():
    # 50 minor units over 100 observations -> 500 per 1,000 observations.
    assert abs(opex.opex_per_1000(observations=100, cost_minor=50.0) - 500.0) < 1e-9


def test_opex_per_1000_none_when_no_observations():
    assert opex.opex_per_1000(observations=0, cost_minor=50.0) is None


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
