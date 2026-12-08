"""Safety stock, service levels, reorder point and EOQ.

Two safety-stock formulas:

  demand only     SS = Z * sigma_d * sqrt(LT + RP)
  with lead-time  SS = Z * sqrt(LT * sigma_d^2 + d_avg^2 * sigma_LT^2)

Use the second when vendor lead times move. A lead-time CV above 0.3 can add
40-60% on top of the demand-only number.
"""
from __future__ import annotations

import math

# Segment -> (target service level, z-score). From the service-level table.
SERVICE_LEVELS = {
    "AX": (0.975, 1.96),   # high value, predictable: justify the investment
    "AY": (0.95, 1.65),
    "AZ": (0.92, 1.41),    # erratic: high SL is astronomically expensive
    "BX": (0.95, 1.65),
    "BY": (0.95, 1.65),
    "BZ": (0.90, 1.28),
    "CX": (0.90, 1.28),
    "CY": (0.92, 1.41),
    "CZ": (0.85, 1.04),    # discontinuation candidate: minimal investment
}

# Convenience z-scores when you know the target directly.
Z_FOR = {0.85: 1.04, 0.90: 1.28, 0.92: 1.41, 0.95: 1.65, 0.975: 1.96, 0.99: 2.33}


def z_for_service_level(sl: float) -> float:
    if sl in Z_FOR:
        return Z_FOR[sl]
    # Normal inverse via a rational approximation (Abramowitz & Stegun 26.2.23).
    if not 0 < sl < 1:
        raise ValueError("service level must be in (0,1)")
    p = sl
    t = math.sqrt(-2 * math.log(1 - p))
    c0, c1, c2 = 2.515517, 0.802853, 0.010328
    return t - (c0 + c1 * t + c2 * t * t) / (1 + 1.432788 * t + 0.189269 * t * t + 0.001308 * t ** 3)


def segment_service_level(segment: str) -> tuple[float, float]:
    key = segment.upper()
    if key not in SERVICE_LEVELS:
        raise ValueError(f"unknown segment: {segment!r}")
    return SERVICE_LEVELS[key]


def safety_stock_demand_only(*, z: float, sigma_d: float, lead_time: float,
                             review_period: float = 0.0) -> float:
    """SS = Z * sigma_d * sqrt(LT + RP). Normal, stationary demand only."""
    if min(sigma_d, lead_time, review_period) < 0:
        raise ValueError("sigma and periods must be non-negative")
    return z * sigma_d * math.sqrt(max(0.0, lead_time + review_period))


def safety_stock_with_lead_time(*, z: float, sigma_d: float, lead_time: float,
                                avg_demand: float, sigma_lt: float) -> float:
    """Captures both demand and lead-time variability."""
    if min(sigma_d, lead_time, avg_demand, sigma_lt) < 0:
        raise ValueError("inputs must be non-negative")
    return z * math.sqrt(lead_time * sigma_d ** 2 + (avg_demand ** 2) * (sigma_lt ** 2))


def lead_time_cv(avg_lt: float, sigma_lt: float) -> float:
    if avg_lt <= 0:
        return 0.0
    return sigma_lt / avg_lt


def needs_lead_time_inflation(avg_lt: float, sigma_lt: float, threshold: float = 0.3) -> bool:
    """CV > 0.3 -> demand-only SS understates by 40-60%."""
    return lead_time_cv(avg_lt, sigma_lt) > threshold


def reorder_point(*, avg_demand: float, lead_time: float, safety: float) -> float:
    """ROP = demand during lead time + safety stock."""
    return avg_demand * lead_time + safety


def eoq(*, annual_demand: float, order_cost: float, holding_cost_per_unit: float) -> float:
    """EOQ = sqrt(2DS/H). Theoretical only until rounded to a case pack."""
    if min(annual_demand, order_cost, holding_cost_per_unit) <= 0:
        raise ValueError("all inputs must be positive")
    return math.sqrt(2 * annual_demand * order_cost / holding_cost_per_unit)


def round_to_pack(qty: float, pack: int) -> int:
    """A perfect EOQ of 847 means nothing if the vendor ships in cases of 24."""
    if pack <= 1:
        return int(math.ceil(qty))
    return int(math.ceil(qty / pack) * pack)


def min_max(*, avg_demand: float, lead_time: float, safety: float, e: float) -> tuple[float, float]:
    """Min = demand during lead time + SS. Max = Min + EOQ."""
    lo = avg_demand * lead_time + safety
    return lo, lo + e


def weeks_of_supply(on_hand: float, weekly_demand: float) -> float | None:
    if weekly_demand <= 0:
        return None
    return on_hand / weekly_demand


def inventory_position(on_hand: float, on_order: float, backorders: float,
                       committed: float) -> float:
    """IP = OH + OO - BO - Committed. Never reorder on on-hand alone."""
    return on_hand + on_order - backorders - committed


def service_level_cost_note(from_sl: float, to_sl: float) -> str:
    """95% -> 99% nearly doubles safety stock. Always say so."""
    return (f"Moving service level {from_sl:.1%} -> {to_sl:.1%} roughly doubles "
            f"safety stock; quantify the inventory investment before committing.")
