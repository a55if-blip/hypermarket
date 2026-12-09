-- Mal.Div seller / price aggregator.
-- Answers: "who in the Maldives sells this product, and at what price?"
-- and, explicitly, "who sells it with NO price listed".

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS sellers
(
    id TEXT PRIMARY KEY,
    -- slug of the seller name
    name TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('known', 'not_stated')),
    island TEXT,
    profile_url TEXT,
    first_seen TEXT,
    last_seen TEXT
);

-- A canonical product: the thing being sold, independent of who sells it.
CREATE TABLE IF NOT EXISTS products
(
    id TEXT PRIMARY KEY,
    -- = signature
    brand TEXT,
    canonical_name TEXT NOT NULL,
    signature TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

-- One row per seller listing. An offer may have no price — that is a fact,
-- not a gap to be filled with a guess.
CREATE TABLE IF NOT EXISTS offers
(
    id TEXT PRIMARY KEY,
    product_id TEXT NOT NULL REFERENCES products(id),
    seller_id TEXT NOT NULL REFERENCES sellers(id),
    title_raw TEXT NOT NULL,
    price_mvr REAL,
    -- NULL means genuinely unknown
    price_status TEXT NOT NULL CHECK (price_status IN ('listed', 'not_listed')),
    condition TEXT,
    location TEXT,
    island TEXT,
    url TEXT,
    source TEXT,
    observed_at TEXT NOT NULL
);

-- Price history, so "not listed today" can become "listed tomorrow" and we can
-- show movement rather than a single frozen number.
CREATE TABLE IF NOT EXISTS price_snapshots
(
    id TEXT PRIMARY KEY,
    offer_id TEXT NOT NULL REFERENCES offers(id),
    price_mvr REAL,
    price_status TEXT NOT NULL,
    observed_at TEXT NOT NULL
);

-- Source provenance registry (FR-003): default-deny. Ingestion entry points
-- require an approved, unexpired row here (see aggregator/provenance.py).
CREATE TABLE IF NOT EXISTS sources
(
    source TEXT PRIMARY KEY,
    lawful_basis TEXT NOT NULL,
    retention_days INTEGER NOT NULL,
    permitted_access INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected')),
    approved_by TEXT,
    rejection_reason TEXT,
    expires_at TEXT,
    category TEXT NOT NULL DEFAULT 'unknown',
    registered_at TEXT,
    updated_at TEXT,
    name TEXT,
    origin TEXT,
    approved_at TEXT,
    revoked_at TEXT
);

-- Append-only approval/rejection history (auditability): transitions append
-- events here; the `sources` row keeps only current state.
CREATE TABLE IF NOT EXISTS source_events
(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    event TEXT NOT NULL CHECK (event IN ('registered', 'approved', 'rejected')),
    actor TEXT,
    reason TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_offers_product ON offers(product_id);
CREATE INDEX IF NOT EXISTS idx_offers_seller ON offers(seller_id);
CREATE INDEX IF NOT EXISTS idx_offers_status ON offers(price_status);
CREATE INDEX IF NOT EXISTS idx_snap_offer ON price_snapshots(offer_id, observed_at);

-- ---------------------------------------------------------------------------
-- Phase 2: Service providers and offerings (unified goods + services hub)
-- Answers: "who in the Maldives provides this service, and at what rate?"
-- Mirrors the goods schema so goods and services can be queried side by side.
-- ---------------------------------------------------------------------------

-- A service provider: a business or individual offering services.
CREATE TABLE IF NOT EXISTS service_providers
(
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('known', 'not_stated')),
    scope TEXT NOT NULL,                 -- e.g. "AC & HVAC", "Plumbing", "Electrical"
    island TEXT,
    atoll TEXT,
    contact_mobile TEXT,
    contact_email TEXT,
    typical_rate_mvr REAL,               -- typical starting rate, MVR
    profile_url TEXT,
    first_seen TEXT,
    last_seen TEXT
);

-- One row per service offering. Price may be null (quote on request).
CREATE TABLE IF NOT EXISTS service_offerings
(
    id TEXT PRIMARY KEY,
    provider_id TEXT NOT NULL REFERENCES service_providers(id),
    service_scope TEXT NOT NULL,
    title_raw TEXT NOT NULL,
    price_mvr REAL,
    price_status TEXT NOT NULL CHECK (price_status IN ('listed', 'not_listed')),
    island TEXT,
    url TEXT,
    source TEXT,
    observed_at TEXT NOT NULL
);

-- Canonical listing contract view (Priority 3): one row shape for goods and
-- services over offers/service_offerings. Mirror of aggregator/listings.py UNION_SQL.
CREATE VIEW IF NOT EXISTS canonical_listings AS
SELECT 'good:' || o.id AS listing_id, 'good' AS kind, o.id AS record_id,
       o.title_raw AS title, o.price_mvr AS price_mvr, o.price_status AS price_status,
       s.name AS seller_name, s.status AS seller_status, o.island AS island,
       NULL AS atoll, o.url AS url, o.source AS source, o.observed_at AS observed_at,
       o.condition AS condition, NULL AS scope, o.product_id AS subject_id,
       p.canonical_name AS subject_name, p.brand AS brand, o.location AS location,
       NULL AS typical_rate_mvr, NULL AS contact_mobile, NULL AS contact_email,
       o.product_id AS product_id, NULL AS provider_id
  FROM offers o
  JOIN sellers s ON s.id = o.seller_id
  JOIN products p ON p.id = o.product_id
UNION ALL
SELECT 'service:' || o.id, 'service', o.id, o.title_raw, o.price_mvr, o.price_status,
       pr.name, pr.status, COALESCE(o.island, pr.island), pr.atoll, o.url, o.source,
       o.observed_at, NULL, o.service_scope, pr.id, pr.name, NULL, NULL,
       pr.typical_rate_mvr, pr.contact_mobile, pr.contact_email, NULL, pr.id
  FROM service_offerings o
  JOIN service_providers pr ON pr.id = o.provider_id;

CREATE INDEX IF NOT EXISTS idx_service_offerings_provider ON service_offerings(provider_id);
CREATE INDEX IF NOT EXISTS idx_service_offerings_scope ON service_offerings(service_scope);
CREATE INDEX IF NOT EXISTS idx_service_offerings_island ON service_offerings(island);
CREATE INDEX IF NOT EXISTS idx_service_providers_scope ON service_providers(scope);
CREATE INDEX IF NOT EXISTS idx_service_providers_island ON service_providers(island);
