"""Versioned, repeatable PostgreSQL schema migration runner.

Applies migrations in order, recording each applied version in
`schema_migrations` (created by 001_base). Re-running skips applied
versions. Configuration is env-only via db_config (never secrets in
source/argv). Applies a single transaction per migration via psql.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

import db_config

HERE = Path(__file__).resolve().parent
MIGRATIONS = [
    ("001_base", HERE / "schema.sql"),
    ("002_payments", HERE / "payments_schema.sql"),
]


def _psql(cfg: db_config.DatabaseConfig, args: list[str], check: bool = True):
    psql = shutil.which("psql")
    if not psql:
        raise RuntimeError("psql not found on PATH")
    result = subprocess.run([psql, "-X", "-q", "-A", "-t", *args],
                            env=cfg.psql_env(), capture_output=True, text=True)
    if check and result.returncode != 0:
        raise RuntimeError(f"psql failed: {result.stderr.strip()[:2000]}")
    return result


_VERSION_RE = re.compile(r"^\d{3}_[a-z_]+$")


def _check_version(version: str) -> str:
    # Versions are interpolated into psql SQL strings; allowlist them so
    # a future parameterised version can never inject SQL.
    if not _VERSION_RE.match(version):
        raise RuntimeError(f"invalid migration version {version!r}")
    return version


def _applied(cfg: db_config.DatabaseConfig, version: str) -> bool:
    _check_version(version)
    r = _psql(cfg, ["-c", f"SELECT 1 FROM schema_migrations WHERE version='{version}'"],
              check=False)
    return r.returncode == 0 and r.stdout.strip() == "1"


def apply_migrations(cfg: db_config.DatabaseConfig) -> list[str]:
    applied_now = []
    for version, path in MIGRATIONS:
        _check_version(version)
        if not path.exists():
            raise RuntimeError(f"migration file missing: {path}")
        if _applied(cfg, version):
            print(f"skip {version} (already applied)")
            continue
        _psql(cfg, ["-v", "ON_ERROR_STOP=1", "--single-transaction", "-f", str(path)])
        _psql(cfg, ["-c",
                    "INSERT INTO schema_migrations(version, notes) VALUES "
                    f"('{version}', 'applied by migrate.py') "
                    "ON CONFLICT (version) DO NOTHING"])
        print(f"applied {version}")
        applied_now.append(version)
    return applied_now


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--service", default="aggregator",
                    choices=db_config.SERVICES)
    args = ap.parse_args(argv)
    cfg = db_config.load_config(args.service)
    print(f"target {cfg.redacted()}")
    apply_migrations(cfg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
