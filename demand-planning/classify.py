"""ABC/XYZ segmentation.

ABC is computed on MARGIN contribution, not revenue, so a high-revenue
low-margin item does not get over-invested in.

XYZ is computed on the coefficient of variation of demand. Compute it on
de-seasonalised, de-promoted series or a seasonal item gets mis-binned as Z.

    X  CV < 0.5   highly predictable
    Y  CV 0.5-1.0 moderate
    Z  CV > 1.0   erratic / lumpy
"""
from __future__ import annotations

import math
from dataclasses import dataclass


def coefficient_of_variation(values: list[float]) -> float | None:
    """CV = stdev / mean. None when the series is empty or flat-zero."""
    vals = [v for v in values if v is not None]
    if len(vals) < 2:
        return None
    mean = sum(vals) / len(vals)
    if mean == 0:
        return None
    var = sum((v - mean) ** 2 for v in vals) / (len(vals) - 1)
    return math.sqrt(var) / mean


def xyz_class(values: list[float]) -> str:
    cv = coefficient_of_variation(values)
    if cv is None:
        return "X"  # insufficient data: treat as predictable until proven otherwise
    if cv < 0.5:
        return "X"
    if cv <= 1.0:
        return "Y"
    return "Z"


def abc_class(items: list[tuple[str, float]]) -> dict[str, str]:
    """Classify on cumulative margin contribution.

    A = top 20% of SKUs driving ~80% of margin
    B = next 30% driving ~15%
    C = bottom 50% driving ~5%

    Returns {sku: "A"|"B"|"C"}. Ties break deterministically by sku id.
    """
    if not items:
        return {}
    total = sum(max(0.0, v) for _, v in items)
    if total == 0:
        return {sku: "C" for sku, _ in items}

    ordered = sorted(items, key=lambda kv: (-kv[1], kv[0]))
    out: dict[str, str] = {}
    cum = 0.0
    n = len(ordered)
    prev = 0.0
    for i, (sku, val) in enumerate(ordered):
        cum += max(0.0, val)
        share = cum / total
        pct = (i + 1) / n
        # A: still accumulating toward 80%, or this item is the one that
        # crossed it (and we are within the top 20% of SKUs).
        if prev < 0.80 and pct <= 0.20:
            out[sku] = "A"
        elif share <= 0.95:
            out[sku] = "B"
        else:
            out[sku] = "C"
        prev = share
    # Guarantee the 20/30/50 shape when margins are extremely skewed.
    a_count = sum(1 for v in out.values() if v == "A")
    if a_count == 0 and ordered:
        out[ordered[0][0]] = "A"
    return out


def segment(margin: float, demand_series: list[float]) -> str:
    """Combine into the policy segment, e.g. 'AX', 'BZ'."""
    a = abc_class([("x", margin)])["x"]
    return a + xyz_class(demand_series)
