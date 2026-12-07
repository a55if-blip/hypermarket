"""FR-013: opex instrumentation per 1,000 observations.

Cost per 1,000 observations is the denominator FR-013 requires for opex
measurement; with no observations there is no denominator and the metric is
unknown rather than infinite or zero.
"""
from __future__ import annotations


def opex_per_1000(observations: int, cost_minor: float) -> float | None:
    """Opex per 1,000 observations; None when observations <= 0."""
    if observations <= 0:
        return None
    return cost_minor * 1000.0 / observations
