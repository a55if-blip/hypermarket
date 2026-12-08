-- Mal.Div delivery tracking: NFC chain-of-custody.
-- Design rule: scan_events is append-only. Never UPDATE, never DELETE.
-- A custody record that can be edited is not evidence.

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- Couriers / hub staff / ferry crew who tap tags.
CREATE TABLE IF NOT EXISTS handlers (
  id           TEXT PRIMARY KEY,
  name         TEXT NOT NULL,
  role         TEXT NOT NULL CHECK (role IN ('courier','hub','ferry','agent','admin')),
  api_key_hash TEXT NOT NULL,              -- sha256 hex of the device key
  active       INTEGER NOT NULL DEFAULT 1,
  created_at   TEXT NOT NULL
);

-- Islands / hubs / ports. Mirrors logistics-network stop ids.
CREATE TABLE IF NOT EXISTS locations (
  id     TEXT PRIMARY KEY,
  name   TEXT NOT NULL,
  atoll  TEXT,
  lat    REAL,
  lon    REAL,
  kind   TEXT NOT NULL DEFAULT 'island'
);

CREATE TABLE IF NOT EXISTS orders (
  id          TEXT PRIMARY KEY,
  buyer_ref   TEXT,                         -- external ref only, no buyer PII
  origin      TEXT NOT NULL REFERENCES locations(id),
  destination TEXT NOT NULL REFERENCES locations(id),
  created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS packages (
  id             TEXT PRIMARY KEY,
  order_id       TEXT NOT NULL REFERENCES orders(id),
  tag_uid        TEXT,                      -- NFC hardware UID: informational, clonable
  tracking_token TEXT NOT NULL UNIQUE,      -- unguessable public token (128+ bits)
  label_code     TEXT,                      -- human-readable printed fallback
  status         TEXT NOT NULL DEFAULT 'CREATED',
  created_at     TEXT NOT NULL
);

-- The chain of custody.
CREATE TABLE IF NOT EXISTS scan_events (
  id              TEXT PRIMARY KEY,
  package_id      TEXT NOT NULL REFERENCES packages(id),
  client_event_id TEXT NOT NULL,            -- device UUID: idempotency for offline replay
  handler_id      TEXT NOT NULL REFERENCES handlers(id),
  location_id     TEXT REFERENCES locations(id),
  event_type      TEXT NOT NULL CHECK (event_type IN (
                    'PICKED_UP','AT_HUB','LOADED','DEPARTED',
                    'ARRIVED','OUT_FOR_DELIVERY','DELIVERED','EXCEPTION')),
  device_time     TEXT NOT NULL,            -- captured on device; authoritative ordering
  server_time     TEXT NOT NULL,            -- when the server received it
  lat             REAL,
  lon             REAL,
  note            TEXT,
  synced_late     INTEGER NOT NULL DEFAULT 0,
  UNIQUE (package_id, client_event_id)
);

CREATE INDEX IF NOT EXISTS idx_scan_pkg_time
  ON scan_events (package_id, device_time);
CREATE INDEX IF NOT EXISTS idx_pkg_token
  ON packages (tracking_token);
CREATE INDEX IF NOT EXISTS idx_pkg_status
  ON packages (status);

-- Outbound webhooks (e.g. SMS/WhatsApp to buyer on key events).
CREATE TABLE IF NOT EXISTS webhook_outbox (
  id         TEXT PRIMARY KEY,
  package_id TEXT NOT NULL REFERENCES packages(id),
  event_type TEXT NOT NULL,
  payload    TEXT NOT NULL,
  created_at TEXT NOT NULL,
  delivered  INTEGER NOT NULL DEFAULT 0
);
