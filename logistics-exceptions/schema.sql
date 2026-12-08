-- Logistics exception management: detect, triage, escalate, resolve.
-- An exception is a fact about a shipment, not a log line. It carries its own
-- severity, owner, SLA clock and disposition.

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS exceptions (
  id            TEXT PRIMARY KEY,
  package_id    TEXT NOT NULL,
  type          TEXT NOT NULL,
  severity      TEXT NOT NULL CHECK (severity IN ('S1','S2','S3','S4')),
  status        TEXT NOT NULL DEFAULT 'OPEN'
                CHECK (status IN ('OPEN','ESCALATED','RESOLVED','CLOSED')),
  detail        TEXT,
  raised_at     TEXT NOT NULL,
  due_at        TEXT NOT NULL,          -- SLA deadline, computed from severity
  escalated_at  TEXT,
  resolved_at   TEXT,
  resolution    TEXT,
  -- Denormalised so reporting does not need joins.
  origin        TEXT,
  destination   TEXT,
  is_a_item     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS exception_events (
  id           TEXT PRIMARY KEY,
  exception_id TEXT NOT NULL REFERENCES exceptions(id),
  at           TEXT NOT NULL,
  actor        TEXT NOT NULL,           -- level or system
  action       TEXT NOT NULL,           -- RAISED|ESCALATED|NOTE|RESOLVED|CLOSED
  note         TEXT
);

CREATE INDEX IF NOT EXISTS idx_exc_status  ON exceptions(status, severity);
CREATE INDEX IF NOT EXISTS idx_exc_pkg     ON exceptions(package_id);
CREATE INDEX IF NOT EXISTS idx_exc_due     ON exceptions(due_at);
CREATE INDEX IF NOT EXISTS idx_ev_exc      ON exception_events(exception_id, at);
