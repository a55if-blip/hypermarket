"""Tests for the SQLite -> PostgreSQL migration path (P0 durable storage).

Tier 1 (always): dump emission, escaping, boolean conversion, FK-safe
table order, reconciliation checksums, idempotent re-apply, config safety.
Tier 2 (when initdb/psql exist): schema applies on a real throwaway local
PostgreSQL cluster, dump applies twice without duplicating, ledger/escrow
guards fire. Skipped (not failed) where PostgreSQL binaries are absent.

Run: python3 test_postgres_migration.py
"""
from __future__ import annotations

import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import db_config  # noqa: E402
import sqlite_to_postgres as m  # noqa: E402

PG_AVAILABLE = all(shutil.which(x) for x in ("initdb", "pg_ctl", "psql", "postgres", "pg_dump"))


def _src_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE sellers (id TEXT PRIMARY KEY, name TEXT, status TEXT,
          island TEXT, profile_url TEXT, first_seen TEXT, last_seen TEXT);
        CREATE TABLE products (id TEXT PRIMARY KEY, brand TEXT,
          canonical_name TEXT, signature TEXT UNIQUE, created_at TEXT);
        CREATE TABLE sources (source TEXT PRIMARY KEY, lawful_basis TEXT,
          retention_days INTEGER, permitted_access INTEGER, status TEXT,
          approved_by TEXT, rejection_reason TEXT, expires_at TEXT,
          category TEXT, registered_at TEXT, updated_at TEXT, name TEXT,
          origin TEXT, approved_at TEXT, revoked_at TEXT);
        CREATE TABLE source_events (id INTEGER PRIMARY KEY AUTOINCREMENT,
          source TEXT, event TEXT, actor TEXT, reason TEXT, created_at TEXT);
        CREATE TABLE offers (id TEXT PRIMARY KEY, product_id TEXT,
          seller_id TEXT, title_raw TEXT, price_mvr REAL, price_status TEXT,
          condition TEXT, location TEXT, island TEXT, url TEXT, source TEXT,
          observed_at TEXT);
        CREATE TABLE price_snapshots (id TEXT PRIMARY KEY, offer_id TEXT,
          price_mvr REAL, price_status TEXT, observed_at TEXT);
        CREATE TABLE service_providers (id TEXT PRIMARY KEY, name TEXT,
          status TEXT, scope TEXT, island TEXT, atoll TEXT,
          contact_mobile TEXT, contact_email TEXT, typical_rate_mvr REAL,
          profile_url TEXT, first_seen TEXT, last_seen TEXT);
        CREATE TABLE service_offerings (id TEXT PRIMARY KEY, provider_id TEXT,
          service_scope TEXT, title_raw TEXT, price_mvr REAL,
          price_status TEXT, island TEXT, url TEXT, source TEXT,
          observed_at TEXT);
        """
    )
    conn.execute("INSERT INTO sellers VALUES ('s1','O''Brien \\ Shop','known','Male',NULL,'t0','t1')")
    conn.execute("INSERT INTO products VALUES ('p1','brand','Widget — ünïcode','sig1','t0')")
    conn.execute(
        "INSERT INTO sources VALUES ('feed1','contract',180,1,'approved',"
        "'ops_lead',NULL,NULL,'seller_feed','t0','t1',NULL,NULL,'t1',NULL)")
    conn.execute("INSERT INTO source_events (source,event,actor,reason,created_at)"
                 " VALUES ('feed1','registered','ops_lead',NULL,'t0')")
    conn.execute("INSERT INTO offers VALUES ('o1','p1','s1','Widget',NULL,"
                 "'not_listed',NULL,NULL,'Male',NULL,'feed1','t1')")
    conn.execute("INSERT INTO service_providers VALUES ('sp1','Prov','known',"
                 "'Plumbing','Male',NULL,NULL,NULL,NULL,NULL,'t0','t1')")
    conn.execute("INSERT INTO service_offerings VALUES ('so1','sp1','Plumbing',"
                 "'Fix',25.5,'listed','Male',NULL,'feed1','t1')")
    return conn


def _dest_sqlite(src: sqlite3.Connection) -> sqlite3.Connection:
    """Create a destination with the same columns (placeholder dialect)."""
    dest = sqlite3.connect(":memory:")
    for table, spec in m.PROFILES["aggregator"]["tables"].items():
        cols = [r[1] for r in src.execute(f"PRAGMA table_info({table})")]
        if not cols:
            continue
        pk = ", ".join(spec["conflict"])
        coldefs = ", ".join(f'"{c}"' for c in cols)
        dest.execute(f"CREATE TABLE {table} ({coldefs}, PRIMARY KEY ({pk}))")
    return dest


def _for_sqlite(dump: str) -> str:
    """Translate PG E'…' literals to SQLite '…' (undoubling backslashes)."""
    import re
    return re.sub(r"E'((?:[^']|'')*)'",
                  lambda mo: "'" + mo.group(1).replace("\\\\", "\\") + "'", dump)


def test_dump_reconciles_and_is_idempotent():
    src = _src_db()
    dump, report = m.emit_dump(src, "aggregator")
    assert report["unmapped_tables"] == [], report
    assert "O''Brien" in dump  # single quotes escaped PG-style
    assert "TRUE" in dump  # sources.permitted_access bool conversion
    dest = _dest_sqlite(src)
    dest.executescript(_for_sqlite(dump))
    result = m.reconcile(src, dest, "aggregator")
    assert result["ok"], result
    # Safe retry: applying the same dump again must not duplicate rows.
    dest.executescript(_for_sqlite(dump))
    result2 = m.reconcile(src, dest, "aggregator")
    assert result2["ok"], result2


def test_unmapped_source_table_is_reported_and_strict_mode_fails():
    src = _src_db()
    src.execute("CREATE TABLE mystery_table (id TEXT)")
    _, report = m.emit_dump(src, "aggregator")
    assert report["unmapped_tables"] == ["mystery_table"], report
    try:
        m.emit_dump(src, "aggregator", strict=True)
    except m.MigrationError:
        pass
    else:
        raise AssertionError("strict mode must fail on unmapped tables")


def test_db_config_env_only_and_masked():
    env = {
        "AGGREGATOR_PG_HOST": "10.0.0.5", "AGGREGATOR_PG_PORT": "5432",
        "AGGREGATOR_PG_DB": "ibay_aggregator", "AGGREGATOR_PG_USER": "ibay_app",
        "AGGREGATOR_PG_PASSWORD": "s3cr3t-value", "AGGREGATOR_PG_SSLMODE": "require",
    }
    cfg = db_config.load_config("aggregator", env=env)
    assert cfg.dbname == "ibay_aggregator" and cfg.port == 5432
    assert "s3cr3t-value" not in repr(cfg) and "s3cr3t-value" not in cfg.redacted()
    assert cfg.psql_env()["PGPASSWORD"] == "s3cr3t-value"
    try:
        db_config.load_config("aggregator", env={})
    except db_config.ConfigError:
        pass
    else:
        raise AssertionError("missing PG config must fail closed, never default")


def test_db_config_fail_closed_inputs():
    # MEDIUM (review slice 3): URL without user, bogus sslmode, and a
    # remote host without a password must all fail closed.
    for url in ("postgresql://:pw@db.example.com:5432/x?sslmode=require",
                "postgresql://u:p@db.example.com:5432/x?sslmode=bogus",
                "postgresql://u@db.example.com:5432/x?sslmode=require",
                "postgresql://u:p@db.example.com:0/x?sslmode=require",
                "postgresql://u:p@db.example.com:notaport/x"):
        try:
            db_config.load_config("aggregator", env={"AGGREGATOR_DATABASE_URL": url})
        except db_config.ConfigError:
            pass
        else:
            raise AssertionError(f"must fail closed: {url}")
    cfg = db_config.load_config("aggregator", env={
        "AGGREGATOR_DATABASE_URL": "postgresql://u:p@db.example.com:5432/x?sslmode=require"})
    assert cfg.dbname == "x"


def test_db_config_port_range_enforced():
    for port in ("-1", "0", "99999", "abc"):
        env = {"AGGREGATOR_PG_HOST": "db.example.com", "AGGREGATOR_PG_PORT": port,
               "AGGREGATOR_PG_DB": "x", "AGGREGATOR_PG_USER": "u",
               "AGGREGATOR_PG_PASSWORD": "pw"}
        try:
            db_config.load_config("aggregator", env=env)
        except db_config.ConfigError:
            pass
        else:
            raise AssertionError(f"port {port!r} must be rejected")


def test_libpq_dsn_quotes_all_values():
    cfg = db_config.DatabaseConfig(service="aggregator", host="ho st", port=5432,
                                   dbname="db'x", user="u\\ser", password="p'w",
                                   sslmode="require")
    dsn = cfg.libpq_dsn()
    assert "host='ho st'" in dsn, dsn
    assert "dbname='db\\'x'" in dsn, dsn
    assert "user='u\\\\ser'" in dsn, dsn


def test_pg_literal_rejects_nonfinite_numbers():
    import math as _math
    import sqlite_to_postgres as m
    for bad in (float("inf"), float("-inf"), float("nan")):
        try:
            m._pg_literal(bad, False)
        except m.MigrationError:
            pass
        else:
            raise AssertionError(f"non-finite {bad} must be rejected, not emitted")
    assert m._pg_literal(3, False) == "3"
    assert m._pg_literal(2.5, False) == "2.5"


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _psql(sockdir, port, db, sql=None, file=None, check=True):
    args = ["psql", "-h", sockdir, "-p", str(port), "-U", os.environ.get("USER", "postgres"),
            "-d", db, "-v", "ON_ERROR_STOP=1", "-X", "-q", "-A", "-t"]
    if file:
        args += ["-f", str(file)]
    if sql:
        args += ["-c", sql]
    r = subprocess.run(args, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise AssertionError(f"psql failed: {r.stderr.strip()}")
    return r


def test_postgres_schema_and_dump_on_real_cluster():
    if not PG_AVAILABLE:
        print("SKIP-PG postgres binaries not available")
        return
    tmp = Path(tempfile.mkdtemp(prefix="ibay-pg-test-"))
    data, sockdir, port = tmp / "data", tmp / "sock", _free_port()
    sockdir.mkdir()
    subprocess.run(["initdb", "-D", str(data), "-U", os.environ.get("USER", "postgres")],
                   check=True, capture_output=True, text=True)
    subprocess.run(["pg_ctl", "-D", str(data), "-l", str(tmp / "pg.log"), "-w",
                    "-o", f"-k {sockdir} -p {port} -c listen_addresses=''",
                    "start"], check=True, capture_output=True, text=True)
    try:
        for _ in range(50):
            if _psql(sockdir, port, "postgres", "SELECT 1", check=False).returncode == 0:
                break
            time.sleep(0.2)
        _psql(sockdir, port, "postgres", "CREATE DATABASE ibay_test")
        _psql(sockdir, port, "ibay_test", "SELECT 1")  # warm
        # Schema applies cleanly (idempotent DDL, re-run included).
        _psql(sockdir, port, "ibay_test", file=HERE / "schema.sql")
        _psql(sockdir, port, "ibay_test", file=HERE / "schema.sql")
        # Payments extension: applies after the base schema, also twice.
        _psql(sockdir, port, "ibay_test", file=HERE / "payments_schema.sql")
        _psql(sockdir, port, "ibay_test", file=HERE / "payments_schema.sql")
        n_pay_tables = _psql(
            sockdir, port, "ibay_test",
            "SELECT count(*) FROM information_schema.tables WHERE table_name IN "
            "('marketplace_orders','payment_intents','payment_transactions',"
            "'refunds','settlements','reconciliation_runs','compliance_cases')").stdout.strip()
        assert n_pay_tables == "7", n_pay_tables
        src = _src_db()
        dump, report = m.emit_dump(src, "aggregator")
        dump_path = tmp / "dump.sql"
        dump_path.write_text(dump)
        _psql(sockdir, port, "ibay_test", file=dump_path)
        n_offers = _psql(sockdir, port, "ibay_test",
                         "SELECT count(*) FROM offers").stdout.strip()
        n_src = _psql(sockdir, port, "ibay_test",
                      "SELECT count(*) FROM sources WHERE permitted_access").stdout.strip()
        assert n_offers == "1" and n_src == "1", (n_offers, n_src)
        # Idempotent retry against PostgreSQL itself.
        _psql(sockdir, port, "ibay_test", file=dump_path)
        n_offers2 = _psql(sockdir, port, "ibay_test",
                          "SELECT count(*) FROM offers").stdout.strip()
        assert n_offers2 == "1", n_offers2
        assert report["tables"]["offers"]["count"] == 1
        # Ledger append-only guard exists in PostgreSQL.
        bad = _psql(sockdir, port, "ibay_test",
                    "INSERT INTO ledger_accounts VALUES ('a1','mal_dev','liability',"
                    "'client_liability','MVR','t');"
                    "INSERT INTO ledger_entries VALUES ('e1','j1','a1','debit',100,'MVR',NULL,'t');"
                    "UPDATE ledger_entries SET amount_minor=1 WHERE id='e1'",
                    check=False)
        assert bad.returncode != 0, "ledger_entries UPDATE must be rejected"
        # Transaction safety: unique external ids + idempotency keys.
        _psql(sockdir, port, "ibay_test",
              "INSERT INTO seller_accounts VALUES ('s1','O Shop','approved','low','t','t');"
              "INSERT INTO merchant_accounts VALUES ('m1','s1','mock','ext_mch_1','approved','t','t');"
              "INSERT INTO marketplace_orders VALUES ('mo1','s1','m1','buyer1','created','MVR',10000,0,0,'ord_k1','t','t');"
              "INSERT INTO payment_intents VALUES ('pi1','mo1','s1','m1','mock','ext_pay_1','pending',10000,'MVR','pay_k1','t','t')")
        dup_ext = _psql(sockdir, port, "ibay_test",
                        "INSERT INTO payment_intents VALUES ('pi2','mo1','s1','m1','mock',"
                        "'ext_pay_1','pending',10000,'MVR','pay_k2','t','t')", check=False)
        assert dup_ext.returncode != 0, "duplicate (provider, external_id) must fail"
        dup_key = _psql(sockdir, port, "ibay_test",
                        "INSERT INTO payment_intents VALUES ('pi3','mo1','s1','m1','mock',"
                        "'ext_pay_2','pending',10000,'MVR','pay_k1','t','t')", check=False)
        assert dup_key.returncode != 0, "duplicate idempotency_key must fail"
        # Rollback: a rolled-back transaction leaves no row behind.
        _psql(sockdir, port, "ibay_test",
              "BEGIN; INSERT INTO payment_intents VALUES ('pi_rb','mo1','s1','m1','mock',"
              "'ext_rb','pending',100,'MVR','rb_k','t','t'); ROLLBACK")
        n_rb = _psql(sockdir, port, "ibay_test",
                     "SELECT count(*) FROM payment_intents WHERE id='pi_rb'").stdout.strip()
        assert n_rb == "0", n_rb
        # Concurrency: two racing inserts with the same idempotency key —
        # exactly one wins, the other fails on the unique constraint.
        import shlex
        base = ["psql", "-h", str(sockdir), "-p", str(port),
                "-U", os.environ.get("USER", "postgres"), "-d", "ibay_test",
                "-v", "ON_ERROR_STOP=1", "-X", "-q", "-A", "-t"]
        procs = []
        for n_ in (1, 2):
            sql = (f"INSERT INTO payment_intents VALUES ('pi_conc{n_}','mo1','s1','m1','mock',"
                   f"'ext_conc{n_}','pending',100,'MVR','conc_k','t','t')")
            procs.append(subprocess.Popen(base + ["-c", sql],
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE))
        codes = [p.wait() for p in procs]
        assert codes.count(0) == 1, codes
        n_conc = _psql(sockdir, port, "ibay_test",
                       "SELECT count(*) FROM payment_intents WHERE idempotency_key='conc_k'").stdout.strip()
        assert n_conc == "1", n_conc
        # Versioned migration runner: applies schemas + records versions,
        # and is a no-op-safe repeat.
        env = dict(os.environ, AGGREGATOR_PG_HOST=str(sockdir),
                   AGGREGATOR_PG_PORT=str(port), AGGREGATOR_PG_DB="ibay_test",
                   AGGREGATOR_PG_USER=os.environ.get("USER", "postgres"),
                   AGGREGATOR_PG_PASSWORD="", AGGREGATOR_PG_SSLMODE="disable")
        for _ in range(2):
            r = subprocess.run([sys.executable, str(HERE / "migrate.py")],
                               capture_output=True, text=True, env=env)
            assert r.returncode == 0, r.stderr
        versions = _psql(sockdir, port, "ibay_test",
                         "SELECT string_agg(version, ',' ORDER BY version) FROM schema_migrations").stdout.strip()
        assert versions == "001_base,002_payments", versions
        # Restore drill: pg_dump -> fresh database -> counts reconcile.
        dump_file = tmp / "pg_backup.sql"
        env = dict(os.environ, PGHOST=str(sockdir), PGPORT=str(port),
                   PGUSER=os.environ.get("USER", "postgres"))
        subprocess.run(["pg_dump", "-d", "ibay_test", "-f", str(dump_file)],
                       check=True, capture_output=True, text=True, env=env)
        _psql(sockdir, port, "postgres", "CREATE DATABASE ibay_restore")
        _psql(sockdir, port, "ibay_restore", file=dump_file)
        r_offers = _psql(sockdir, port, "ibay_restore",
                         "SELECT count(*) FROM offers").stdout.strip()
        r_orders = _psql(sockdir, port, "ibay_restore",
                         "SELECT count(*) FROM marketplace_orders").stdout.strip()
        r_sources = _psql(sockdir, port, "ibay_restore",
                          "SELECT count(*) FROM sources WHERE status='approved'").stdout.strip()
        assert (r_offers, r_orders, r_sources) == ("1", "1", "1"), (r_offers, r_orders, r_sources)
    finally:
        subprocess.run(["pg_ctl", "-D", str(data), "-m", "immediate", "stop"],
                       capture_output=True)


if __name__ == "__main__":
    import traceback
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except Exception as exc:
                fails += 1
                print(f"FAIL {name}: {type(exc).__name__}: {exc}")
                traceback.print_exc()
    sys.exit(1 if fails else 0)
