"""SQLite -> PostgreSQL migration utility (repeatable, idempotent, audited).

Pipeline per store profile: read source tables in FK-safe order, emit one
PostgreSQL dump of `INSERT ... ON CONFLICT (<key>) DO NOTHING` statements
(safe to re-run/retry — existing rows are never duplicated or overwritten),
and produce a reconciliation report (per-table row counts + SHA-256 row
checksums over canonicalised values). Apply with psql against a staging/
Cloud SQL target using db_config env (`--apply`); nothing here touches
production by itself and no secret is ever an argument or baked in.

Profiles cover the production stores inventoried in README.md:
aggregator (aggregator.db) and tracking (tracking.db, which co-hosts the
event log and the admin ledger/escrow/audit/registry/recon tables).
Secondary stores (exceptions.db, live-commerce) are inventoried, not
migrated by these profiles — see README "Out of scope".
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import db_config

HERE = Path(__file__).resolve().parent


class MigrationError(ValueError):
    pass


def _t(conflict, booleans=()):
    return {"conflict": tuple(conflict), "booleans": frozenset(booleans)}


# FK-safe order: parents before children within each profile.
PROFILES = {
    "aggregator": {"tables": {
        "sellers": _t(["id"]),
        "products": _t(["id"]),
        "sources": _t(["source"], booleans=["permitted_access"]),
        "source_events": _t(["id"]),
        "offers": _t(["id"]),
        "price_snapshots": _t(["id"]),
        "service_providers": _t(["id"]),
        "service_offerings": _t(["id"]),
    }},
    "tracking": {"tables": {
        "handlers": _t(["id"], booleans=["active"]),
        "locations": _t(["id"]),
        "orders": _t(["id"]),
        "packages": _t(["id"]),
        "scan_events": _t(["id"], booleans=["synced_late"]),
        "webhook_outbox": _t(["id"], booleans=["delivered"]),
        "events": _t(["seq"]),
        "consumer_offsets": _t(["consumer_id"]),
        "processed_events": _t(["consumer_id", "event_id"]),
        "dead_letter_queue": _t(["id"]),
        "admin_audit": _t(["id"]),
        "godowns": _t(["id"], booleans=["active"]),
        "shipping_lines": _t(["id"], booleans=["active"]),
        "psp_statements": _t(["id"]),
        "ledger_accounts": _t(["id"]),
        "ledger_settings": _t(["key"]),
        "ledger_entries": _t(["id"]),
        "escrow_obligations": _t(["id"]),
        "escrow_idempotency": _t(["key"]),
    }},
}

# Tables present only in the source SQLite schema files (helpers/views),
# never data to migrate.
_NON_DATA = {"sqlite_sequence"}


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA table_info({_qident(table)})")]


def _qident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _canon(value) -> str:
    if value is None:
        return "\x00NULL"
    if value is True:
        return "1"
    if value is False:
        return "0"
    if isinstance(value, bytes):
        return "b:" + value.hex()
    return str(value)


def table_checksum(conn: sqlite3.Connection, table: str,
                   columns: list[str]) -> tuple[int, str]:
    """(row count, sha256) over rows ordered by every column canonically."""
    h = hashlib.sha256()
    quoted = ", ".join(_qident(c) for c in columns)
    rows = conn.execute(f"SELECT {quoted} FROM {_qident(table)}").fetchall()
    canon_rows = sorted("\x1f".join(_canon(v) for v in row) for row in rows)
    for line in canon_rows:
        h.update(line.encode("utf-8"))
        h.update(b"\n")
    return len(rows), h.hexdigest()


def _pg_literal(value, boolean: bool) -> str:
    if value is None:
        return "NULL"
    if boolean:
        return "TRUE" if value in (1, True) else "FALSE"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        import math
        if not math.isfinite(value):
            raise MigrationError(f"non-finite numeric value cannot be migrated: {value!r}")
        return repr(value)
    if isinstance(value, bytes):
        raise MigrationError("BLOB values need an explicit profile decision; "
                             "refusing to guess an encoding")
    text = str(value)
    if "\\" in text:
        return "E'" + text.replace("\\", "\\\\").replace("'", "''") + "'"
    return "'" + text.replace("'", "''") + "'"


def emit_dump(src: sqlite3.Connection, profile_name: str,
              strict: bool = False) -> tuple[str, dict]:
    """Return (PostgreSQL dump SQL, reconciliation report for the source)."""
    if profile_name not in PROFILES:
        raise MigrationError(f"unknown profile {profile_name!r} "
                             f"(expected {sorted(PROFILES)})")
    tables = PROFILES[profile_name]["tables"]
    present = {r[0] for r in src.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")} - _NON_DATA
    unmapped = sorted(present - set(tables))
    if strict and unmapped:
        raise MigrationError(f"unmapped source tables (strict): {unmapped}")
    lines = [
        "-- Generated by migrations/postgres/sqlite_to_postgres.py",
        f"-- profile={profile_name} strict={strict} (idempotent: ON CONFLICT DO NOTHING)",
        "BEGIN;",
    ]
    report_tables = {}
    for table, spec in tables.items():
        if table not in present:
            continue
        columns = _columns(src, table)
        missing_pk = [c for c in spec["conflict"] if c not in columns]
        if missing_pk:
            raise MigrationError(f"{table}: conflict key {missing_pk} not in source")
        count, digest = table_checksum(src, table, columns)
        report_tables[table] = {"count": count, "sha256": digest,
                                "conflict": list(spec["conflict"])}
        col_sql = ", ".join(_qident(c) for c in columns)
        conflict_sql = ", ".join(_qident(c) for c in spec["conflict"])
        quoted = ", ".join(_qident(c) for c in columns)
        for row in src.execute(f"SELECT {quoted} FROM {_qident(table)}"):
            literals = ", ".join(
                _pg_literal(v, c in spec["booleans"])
                for c, v in zip(columns, row))
            lines.append(
                f"INSERT INTO {_qident(table)} ({col_sql}) VALUES ({literals}) "
                f"ON CONFLICT ({conflict_sql}) DO NOTHING;")
    lines.append("COMMIT;")
    report = {"profile": profile_name, "tables": report_tables,
              "unmapped_tables": unmapped}
    return "\n".join(lines) + "\n", report


def reconcile(src: sqlite3.Connection, dest: sqlite3.Connection,
              profile_name: str) -> dict:
    """Compare source vs destination (same-shape connection) per table."""
    tables = PROFILES[profile_name]["tables"]
    diffs = []
    compared = {}
    src_tables = {r[0] for r in src.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    for table in tables:
        if table not in src_tables:
            continue
        columns = _columns(src, table)
        s_count, s_digest = table_checksum(src, table, columns)
        dest_columns = _columns(dest, table)
        if set(dest_columns) != set(columns):
            diffs.append(f"{table}: column mismatch src={columns} dest={dest_columns}")
            continue
        order = [c for c in columns]
        d_count, d_digest = table_checksum(dest, table, order)
        compared[table] = {"source_count": s_count, "dest_count": d_count,
                           "source_sha256": s_digest, "dest_sha256": d_digest}
        if (s_count, s_digest) != (d_count, d_digest):
            diffs.append(f"{table}: count/checksum mismatch "
                         f"src=({s_count},{s_digest[:12]}…) dest=({d_count},{d_digest[:12]}…)")
    return {"profile": profile_name, "ok": not diffs, "tables": compared,
            "diffs": diffs}


def apply_dump_via_psql(dump_path: Path, cfg: db_config.DatabaseConfig) -> None:
    """Apply a dump to PostgreSQL via psql (password only via env)."""
    psql = _find_psql()
    args = [psql, "-v", "ON_ERROR_STOP=1", "--single-transaction",
            "-X", "-q", "-f", str(dump_path)]
    result = subprocess.run(args, env=cfg.psql_env(), capture_output=True, text=True)
    if result.returncode != 0:
        raise MigrationError(f"psql apply failed: {result.stderr.strip()[:2000]}")


def _find_psql() -> str:
    import shutil
    found = shutil.which("psql")
    if not found:
        raise MigrationError("psql not found on PATH")
    return found


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", required=True, choices=sorted(PROFILES))
    ap.add_argument("--src", required=True, help="source .db file (read-only)")
    ap.add_argument("--out", required=True, help="dump .sql output path")
    ap.add_argument("--report", help="reconciliation report JSON path")
    ap.add_argument("--strict", action="store_true",
                    help="fail if the source has tables outside the profile")
    ap.add_argument("--apply", action="store_true",
                    help="also apply to PostgreSQL configured by {PROFILE}_PG_* env")
    args = ap.parse_args(argv)
    src = sqlite3.connect(f"file:{Path(args.src).resolve()}?mode=ro", uri=True)
    try:
        dump, report = emit_dump(src, args.profile, strict=args.strict)
    finally:
        src.close()
    out = Path(args.out)
    out.write_text(dump)
    print(f"{args.profile}: {len(dump.splitlines())} dump lines -> {out}")
    for table, info in report["tables"].items():
        print(f"  {table}: {info['count']} rows sha256={info['sha256'][:16]}…")
    if report["unmapped_tables"]:
        print(f"  UNMAPPED (not migrated): {report['unmapped_tables']}", file=sys.stderr)
    if args.report:
        Path(args.report).write_text(json.dumps(report, indent=2) + "\n")
    if args.apply:
        service = "events" if args.profile == "tracking" else args.profile
        cfg = db_config.load_config(service)
        print(f"applying via psql to {cfg.redacted()}")
        apply_dump_via_psql(out, cfg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
