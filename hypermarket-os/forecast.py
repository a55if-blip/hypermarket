"""Baseline-first demand forecasting (Tesco lesson: earn the data before modelling it).

Methods, all computed from the hypermarket ledger's own order events:
  naive          — next week = last week
  moving_average — mean of the last k weeks (k=4 default)
  seasonal_naive — next week = same week 4 weeks ago (monthly-ish cycle on weekly buckets)
Selection: backtest each method on the held-out tail (last 4 weeks), pick the lowest MAE.
No ML until volume + backtests support it — this module *is* the baseline the ML must beat.
"""
from __future__ import annotations

import time
from collections import defaultdict

WEEK = 7 * 86400


def weekly_series(hyper, island: str, *, now: float | None = None) -> list[int]:
    """Demand (order_placed/order_paid) per ISO week-bucket, oldest→newest, trailing zeros trimmed at the head."""
    now = now or time.time()
    rows = hyper.db.execute(
        "SELECT ingested_at FROM events WHERE island=? AND type IN ('order_placed','order_paid') ORDER BY ingested_at",
        (island,)).fetchall()
    if not rows:
        return []
    buckets: dict[int, int] = defaultdict(int)
    for r in rows:
        buckets[int(r["ingested_at"] // WEEK)] += 1
    lo, hi = min(buckets), int(now // WEEK)
    return [buckets.get(w, 0) for w in range(lo, hi + 1)]


def _naive(train):
    return float(train[-1]) if train else 0.0


def _moving_average(train, k=4):
    tail = train[-k:]
    return sum(tail) / len(tail) if tail else 0.0


def _seasonal_naive(train, lag=4):
    return float(train[-lag]) if len(train) >= lag else _naive(train)


METHODS = {"naive": _naive, "moving_average4": _moving_average, "seasonal_naive4": _seasonal_naive}


def backtest(series: list[int], holdout: int = 4) -> dict:
    """MAE per method over the held-out tail; methods needing lag>train are skipped there."""
    if len(series) < holdout + 2:
        return {}
    train, test = series[:-holdout], series[-holdout:]
    out = {}
    for name, fn in METHODS.items():
        errs = []
        for i in range(len(test)):
            hist = train + test[:i]
            if name == "seasonal_naive4" and len(hist) < 4:
                continue
            errs.append(abs(fn(hist) - test[i]))
        if errs:
            out[name] = round(sum(errs) / len(errs), 3)
    return out


def forecast_island(hyper, island: str, *, now: float | None = None) -> dict:
    series = weekly_series(hyper, island, now=now)
    if not series:
        return {"island": island, "weeks_observed": 0, "forecast_next_week": 0.0,
                "method": "none", "backtest_mae": {}, "note": "no demand events yet — naive baseline is 0 until data exists"}
    scores = backtest(series)
    method = min(scores, key=scores.get) if scores else "moving_average4"
    return {"island": island, "weeks_observed": len(series), "series": series,
            "forecast_next_week": round(METHODS[method](series), 2),
            "method": method, "backtest_mae": scores,
            "note": "baseline-only forecast; beat this MAE before any ML is trusted"}
