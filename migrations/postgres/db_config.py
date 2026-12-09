"""Env-only PostgreSQL configuration for each ibay service database.

Fail-closed by design: no default host, no default credentials, nothing
secret in source. Production values come from the deployment environment
(Cloud Run env vars / Secret Manager), never from this module.

Per-service discrete vars (prefix per service):
    aggregator -> AGGREGATOR_PG_{HOST,PORT,DB,USER,PASSWORD,SSLMODE}
    tracking   -> TRACKING_PG_{HOST,PORT,DB,USER,PASSWORD,SSLMODE}
    admin      -> ADMIN_PG_{HOST,PORT,DB,USER,PASSWORD,SSLMODE}
    events     -> EVENTS_PG_{HOST,PORT,DB,USER,PASSWORD,SSLMODE}
Or one URL: {SERVICE}_DATABASE_URL=postgresql://user:pass@host:port/db?sslmode=require
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from urllib.parse import parse_qs, unquote, urlparse

SERVICES = ("aggregator", "tracking", "admin", "events")

SSLMODES = frozenset({"disable", "allow", "prefer", "require", "verify-ca", "verify-full"})


def _is_local(host: str) -> bool:
    return host in ("localhost", "127.0.0.1", "::1") or host.startswith("/")


def _validate(service: str, host: str, user: str, password: str, sslmode: str) -> None:
    """Fail closed: known sslmode only; password required off-loopback."""
    if sslmode not in SSLMODES:
        raise ConfigError(f"{service}: unsupported sslmode {sslmode!r} (expected {sorted(SSLMODES)})")
    if not user:
        raise ConfigError(f"{service}: database user is required")
    if not password and not _is_local(host):
        raise ConfigError(f"{service}: password is required for non-local host {host!r}")


class ConfigError(ValueError):
    """Missing/invalid database configuration (fail closed)."""


@dataclass(frozen=True)
class DatabaseConfig:
    service: str
    host: str
    port: int
    dbname: str
    user: str
    password: str = field(repr=False)
    sslmode: str = "require"
    connect_timeout: int = 10

    def redacted(self) -> str:
        return (f"postgresql://{self.user}:***@{self.host}:{self.port}/"
                f"{self.dbname}?sslmode={self.sslmode}")

    def __repr__(self) -> str:  # never leak the password via logs/reprs
        return (f"DatabaseConfig(service={self.service!r}, host={self.host!r}, "
                f"port={self.port}, dbname={self.dbname!r}, user={self.user!r}, "
                f"password='***', sslmode={self.sslmode!r})")

    def psql_env(self, base: dict | None = None) -> dict:
        """Environment for a psql subprocess (PGPASSWORD kept out of argv)."""
        env = dict(os.environ if base is None else base)
        env.update({"PGHOST": self.host, "PGPORT": str(self.port),
                    "PGDATABASE": self.dbname, "PGUSER": self.user,
                    "PGSSLMODE": self.sslmode,
                    "PGCONNECT_TIMEOUT": str(self.connect_timeout)})
        if self.password:
            env["PGPASSWORD"] = self.password
        return env

    def libpq_dsn(self) -> str:
        """Keyword DSN for future driver-based connections. Treat as secret.

        Every value is libpq-quoted (backslash/quote escaped) so a value
        containing spaces or quotes cannot inject extra DSN keywords.
        """
        def q(value) -> str:
            return "'" + str(value).replace("\\", "\\\\").replace("'", "\\'") + "'"
        parts = [f"host={q(self.host)}", f"port={q(self.port)}",
                 f"dbname={q(self.dbname)}", f"user={q(self.user)}",
                 f"sslmode={q(self.sslmode)}",
                 f"connect_timeout={q(self.connect_timeout)}"]
        if self.password:
            parts.append(f"password={q(self.password)}")
        return " ".join(parts)


def _prefix(service: str) -> str:
    if service not in SERVICES:
        raise ConfigError(f"unknown service {service!r} (expected {SERVICES})")
    return f"{service.upper()}_PG"


def load_config(service: str, env: dict | None = None) -> DatabaseConfig:
    env = os.environ if env is None else env
    prefix = _prefix(service)
    url = env.get(f"{service.upper()}_DATABASE_URL") or env.get("DATABASE_URL")
    # A bare DATABASE_URL is only honoured when the caller asks for that
    # service explicitly via its own var below; discrete vars win.
    if (env.get(f"{service.upper()}_DATABASE_URL")
            and not env.get(f"{prefix}_HOST")):
        return _from_url(service, url)
    values = {k: env.get(f"{prefix}_{k}", "") for k in
              ("HOST", "PORT", "DB", "USER", "PASSWORD", "SSLMODE")}
    missing = [k for k in ("HOST", "DB", "USER") if not values[k]]
    if missing:
        raise ConfigError(
            f"{service}: missing {', '.join(prefix + '_' + m for m in missing)} "
            f"(or {service.upper()}_DATABASE_URL); refusing to default")
    try:
        port = int(values["PORT"] or "5432")
    except ValueError:
        raise ConfigError(f"{service}: {prefix}_PORT must be an integer") from None
    if not 1 <= port <= 65535:
        raise ConfigError(f"{service}: {prefix}_PORT out of range 1..65535: {port}")
    sslmode = values["SSLMODE"] or "require"
    _validate(service, values["HOST"], values["USER"], values["PASSWORD"], sslmode)
    return DatabaseConfig(
        service=service, host=values["HOST"], port=port, dbname=values["DB"],
        user=values["USER"], password=values["PASSWORD"],
        sslmode=sslmode)


def _from_url(service: str, url: str) -> DatabaseConfig:
    p = urlparse(url)
    if p.scheme not in ("postgresql", "postgres") or not p.hostname or not p.path:
        raise ConfigError(f"{service}: malformed DATABASE_URL")
    try:
        port = p.port if p.port is not None else 5432
    except ValueError:
        raise ConfigError(f"{service}: invalid port in DATABASE_URL") from None
    if not 1 <= port <= 65535:
        raise ConfigError(f"{service}: port out of range 1..65535 in DATABASE_URL")
    params = parse_qs(p.query)
    sslmode = (params.get("sslmode") or ["require"])[0]
    user = unquote(p.username or "")
    password = unquote(p.password or "")
    _validate(service, p.hostname, user, password, sslmode)
    return DatabaseConfig(
        service=service, host=p.hostname, port=port,
        dbname=unquote(p.path.lstrip("/")), user=user,
        password=password, sslmode=sslmode)
