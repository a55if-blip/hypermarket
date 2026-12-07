"""Method selection by demand pattern, plus accuracy metrics.

The selection table mirrors the demand-planning decision framework. It picks a
method; it does not fit one. Fitting needs history this module deliberately
does not assume exists.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MethodChoice:
    primary: str
    fallback: str
    review_trigger: str
    rationale: str


# Demand pattern -> choice. Keys are the classifier's vocabulary.
PATTERNS = {
    "stable":  "Weighted moving average (4-8 weeks)",
    "trending": "Holt's double exponential smoothing",
    "seasonal": "Holt-Winters (multiplicative if growing, additive if stable)",
    "intermittent": "Croston's / SBA (Syntetos-Boylan)",
    "promotional": "Causal regression: baseline + promo lift layer",
    "new_product": "Analogous item profile with lifecycle curve",
    "event_driven": "Regression with external regressors",
}

FALLBACKS = {
    "stable": "Single exponential smoothing",
    "trending": "Linear regression on recent 26 weeks",
    "seasonal": "STL decomposition + SES on residual",
    "intermittent": "Bootstrap on demand intervals",
    "promotional": "Analogous item lift + baseline",
    "new_product": "Category average with decay toward actual",
    "event_driven": "Manual override with documented rationale",
}

TRIGGERS = {
    "stable": "WMAPE > 25% for 4 consecutive weeks",
    "trending": "Tracking signal exceeds +/-4",
    "seasonal": "Season-over-season pattern correlation < 0.7",
    "intermittent": "Mean inter-demand interval shifts > 30%",
    "promotional": "Post-promo actuals deviate > 40% from forecast",
    "new_product": "Own-data WMAPE stabilises below analogous-based WMAPE",
    "event_driven": "Regressor-to-demand correlation < 0.6, or event error > 30% twice",
}


def detect_pattern(series: list[float], *, has_promo: bool = False,
                   is_new: bool = False, intermittent_threshold: float = 0.30) -> str:
    """Coarse classifier. Prefer a human override when the data is thin."""
    if is_new:
        return "new_product"
    if has_promo:
        return "promotional"
    zeros = sum(1 for v in series if v == 0)
    if series and zeros / len(series) > intermittent_threshold:
        return "intermittent"
    if len(series) >= 8:
        head = series[: len(series) // 2]
        tail = series[len(series) // 2:]
        hm, tm = sum(head) / len(head), sum(tail) / len(tail)
        if hm > 0 and abs(tm - hm) / hm > 0.25:
            return "trending"
    return "stable"


def select_method(pattern: str) -> MethodChoice:
    if pattern not in PATTERNS:
        raise ValueError(f"unknown demand pattern: {pattern!r}")
    return MethodChoice(
        primary=PATTERNS[pattern],
        fallback=FALLBACKS[pattern],
        review_trigger=TRIGGERS[pattern],
        rationale=f"pattern={pattern}",
    )


# --- accuracy metrics ----------------------------------------------------- #

def wmape(actual: list[float], forecast: list[float]) -> float | None:
    """Sum|err| / Sum|actual|. The finance metric: reflects dollars.
    None when there are no actuals to divide by."""
    if len(actual) != len(forecast):
        raise ValueError("actual and forecast must be the same length")
    denom = sum(abs(a) for a in actual)
    if denom == 0:
        return None
    return sum(abs(a - f) for a, f in zip(actual, forecast)) / denom


def mape(actual: list[float], forecast: list[float]) -> float | None:
    """Breaks on near-zero actuals. Use only at 50+ units/week."""
    if len(actual) != len(forecast):
        raise ValueError("actual and forecast must be the same length")
    pairs = [(a, f) for a, f in zip(actual, forecast) if a != 0]
    if not pairs:
        return None
    return sum(abs((a - f) / a) for a, f in pairs) / len(pairs)


def bias(actual: list[float], forecast: list[float]) -> float | None:
    """Mean signed error as a share of actuals.
    Positive = forecast too high (overstock). Negative = too low (stockout)."""
    if len(actual) != len(forecast):
        raise ValueError("actual and forecast must be the same length")
    denom = sum(abs(a) for a in actual)
    if denom == 0:
        return None
    return sum(f - a for a, f in zip(actual, forecast)) / denom


def tracking_signal(actual: list[float], forecast: list[float]) -> float | None:
    """Cumulative error / MAD. Beyond +/-4 the model has drifted."""
    if len(actual) != len(forecast) or not actual:
        return None
    errs = [a - f for a, f in zip(actual, forecast)]
    mad = sum(abs(e) for e in errs) / len(errs)
    if mad == 0:
        return 0.0
    return sum(errs) / mad


def bias_ok(b: float | None, threshold: float = 0.05) -> bool | None:
    """< +/-5% is healthy; > +/-10% is a structural problem, not noise."""
    if b is None:
        return None
    return abs(b) <= threshold


def needs_intervention(ts: float | None, threshold: float = 4.0) -> bool | None:
    if ts is None:
        return None
    return abs(ts) > threshold


# --- FR-013: held-out validation gate ------------------------------------- #

MIN_HELDOUT_SAMPLES = 10


@dataclass(frozen=True)
class HeldOutEvaluation:
    actual: list[float]
    forecast: list[float]
    wmape: float | None
    bias: float | None
    sufficient: bool


def evaluate_held_out(actual: list[float], forecast: list[float]) -> HeldOutEvaluation:
    """FR-013: evaluate a forecast on held-out actuals.

    Returns the accuracy evidence (wmape/bias) plus a sufficiency flag; a
    predictive claim is only actionable when the evaluation is sufficient.
    """
    if len(actual) != len(forecast):
        raise ValueError("actual and forecast must be the same length")
    ev_wmape = wmape(actual, forecast)
    ev_bias = bias(actual, forecast)
    sufficient = len(actual) >= MIN_HELDOUT_SAMPLES and ev_wmape is not None and ev_bias is not None
    return HeldOutEvaluation(
        actual=actual,
        forecast=forecast,
        wmape=ev_wmape,
        bias=ev_bias,
        sufficient=sufficient,
    )


def held_out_allows(e: HeldOutEvaluation) -> bool:
    """FR-013: no predictive claim ships without measured held-out validation."""
    return e.sufficient
