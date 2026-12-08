"""Operator loop around the live escrow consumer, with metrics.

Runs `consumer.consume_once` on an interval, accumulates counters, and can
persist a JSON snapshot after every pass. Failures never stop the loop: a
failed escrow submission is counted and retried on the next pass because its
event stays un-receipted.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from dataclasses import asdict, dataclass

import consumer
import escrow_bridge


@dataclass
class OperatorMetrics:
    runs: int = 0
    posted: int = 0
    quotes: int = 0
    failed: int = 0
    errors: int = 0
    last_error: str | None = None

    def observe(self, result: dict) -> None:
        self.runs += 1
        self.posted += int(result.get("posted", 0))
        self.quotes += int(result.get("quotes", 0))
        self.failed += int(result.get("failed", 0))

    def observe_error(self, err: Exception) -> None:
        self.runs += 1
        self.errors += 1
        self.last_error = f"{type(err).__name__}: {err}"

    def snapshot(self) -> dict:
        return asdict(self)


def resolve_api_key(explicit: str | None, env: dict | None = None) -> str | None:
    """Prefer $ADMIN_API_KEY: an argv key is visible in the process list."""
    env = os.environ if env is None else env
    value = (explicit or env.get("ADMIN_API_KEY") or "").strip()
    return value or None


def write_metrics(path: str, snapshot: dict) -> None:
    """Write the snapshot atomically so a reader never sees half a file."""
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(snapshot, handle, indent=2, sort_keys=True)
    os.replace(tmp, path)


def run_loop(conn: sqlite3.Connection, post, *, runs: int = 1,
             interval_seconds: float = 0.0, sleep=time.sleep,
             on_metrics=None, metrics_path: str | None = None) -> dict:
    if runs < 1:
        raise ValueError("runs must be >= 1")
    metrics = OperatorMetrics()
    for index in range(runs):
        try:
            metrics.observe(consumer.consume_once(conn, post))
        except Exception as err:  # noqa: BLE001 - the loop must survive
            metrics.observe_error(err)
        snapshot = metrics.snapshot()
        if on_metrics is not None:
            on_metrics(snapshot)
        if metrics_path:
            write_metrics(metrics_path, snapshot)
        if index + 1 < runs and interval_seconds > 0:
            sleep(interval_seconds)
    return metrics.snapshot()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="live-commerce SQLite database")
    parser.add_argument("--base-url", help="admin-backend base URL")
    parser.add_argument("--api-key", default=None,
                        help="admin API key (prefer $ADMIN_API_KEY; argv is visible)")
    parser.add_argument("--currency", default="MVR")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--interval", type=float, default=0.0)
    parser.add_argument("--metrics-out", help="write a JSON metrics snapshot here")
    args = parser.parse_args(argv)

    api_key = resolve_api_key(args.api_key)
    if not args.base_url or not api_key:
        print("--base-url and an API key (--api-key or $ADMIN_API_KEY) are required",
              file=sys.stderr)
        return 2

    conn = sqlite3.connect(args.db)
    try:
        consumer.ensure_tables(conn)
        post = escrow_bridge.http_post(args.base_url, api_key)
        snapshot = run_loop(
            conn, post, runs=args.runs, interval_seconds=args.interval,
            metrics_path=args.metrics_out,
        )
    finally:
        conn.close()
    print(json.dumps(snapshot, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
