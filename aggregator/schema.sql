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

CREATE INDEX IF NOT EXISTS idx_service_offerings_provider ON service_offerings(provider_id);
CREATE INDEX IF NOT EXISTS idx_service_offerings_scope ON service_offerings(service_scope);
CREATE INDEX IF NOT EXISTS idx_service_offerings_island ON service_offerings(island);
CREATE INDEX IF NOT EXISTS idx_service_providers_scope ON service_providers(scope);
CREATE INDEX IF NOT EXISTS idx_service_providers_island ON service_providers(island);
