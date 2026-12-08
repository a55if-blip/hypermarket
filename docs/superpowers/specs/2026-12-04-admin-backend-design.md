# Design: Rust admin backend over the existing data stores

**Date:** 2026-12-04
**Status:** Approved by human partner (scope: all three stores; hybrid approach; Axum + rusqlite; admin API-key auth)
**Branch:** `rust-flash-organism`

## Intent and why

The project already collects and stores real data in three SQLite databases, but there is no programmatic admin surface over it. The partner asked to "build the admin backend from the data" in Rust. "From the data" is taken literally: the live schemas are the source of truth for reads, so the backend reflects the data as it actually exists rather than a parallel, hand-maintained model.

The backend is for an operator who needs to inspect what was collected and perform a small number of safe, audited administrative actions. It is not a consumer-facing API and not a rewrite of the Python collectors.

## Goals

- One Rust service that reads all three stores:
  - `aggregator/aggregator.db` — `sellers`, `products`, `offers`, `price_snapshots`
  - `tracking/tracking.db` — `handlers`, `locations`, `orders`, `packages`, `scan_events`, `webhook_outbox`
  - `maldiv-agent/data/inventory.sqlite3` — `sellers`, `products`, `runs`
- Schema-derived read access: table list, columns, rows, filters, and detail lookups generated from `sqlite_master` / `PRAGMA table_info`.
- A thin typed layer for the few mutations that need domain semantics.
- Admin authentication reusing the existing tracking `handlers` model.
- An append-only audit trail for every mutation.
- Runnable, tested, and verifiable with the project's real Rust toolchain.

## Non-goals

- No UI or frontend; this is backend only.
- No rewriting of `maldives-scraper`, `aggregator`, `tracking`, or `maldiv-agent` Python code.
- No generic `UPDATE`/`DELETE`/`DROP` API over arbitrary tables.
- No writes to `scan_events` except the explicit append-only custody-scan action.
- No secrets in source; no credentials in the design or tests.
- No claims of "industry standard", "production ready", or unimplemented features.

## Anti-goals (what would make this a failure)

- A backend that silently invents fields or values not present in the data.
- A generic write endpoint that can mutate or erase evidence (`scan_events`) or arbitrary schema.
- A service that claims success without observed test/smoke output.
- A service requiring network access at runtime; all dependencies must resolve and tests must run locally.

## Constraints

- Existing Cargo workspace with resolver 2; new crate must be a workspace member without disturbing the organism crates.
- `rusqlite` 0.41.1, `tokio`, `tower-http`, `serde`, `serde_json` already in the local cargo cache; `axum` fetchable (network confirmed available at design time).
- Databases live under iCloud-synced paths; the service must not assume it owns them. Open read-only for inspection where possible; write mode only for the explicit mutation paths.
- `tracking/schema.sql` states `scan_events` is append-only: never UPDATE, never DELETE. This is authoritative.
- `price_mvr IS NULL` with `price_status='not_listed'` is a real fact, not a gap to fill or drop.

## Approaches considered

### 1. Generic schema-driven admin

Expose every table through `/api/{store}/{table}` with list/detail/filter built from PRAGMA metadata. Truly data-derived, smallest code surface, automatic coverage of new columns and tables. Weakness: no domain semantics — it cannot express "curate a seller's status", "record a custody scan", or "rotate a handler key" safely.

### 2. Typed domain API

Hand-write models and endpoints per store: sellers, offers, orders, packages, scans, inventory. Rich semantics and self-documenting responses. Weakness: duplicates the schema in code, needs edits on schema drift, and is far more code for the same inspection needs.

### 3. Hybrid (chosen)

Generic, schema-derived reads for inspection and search across all three stores, plus a small typed layer for the actions that require semantics. Every mutation is explicit, validated, and audited. This keeps the "from the data" property where it matters (reads) while keeping writes safe and honest. The partner chose this approach.

## The how, as decided

### Crate layout

```
admin-backend/
  Cargo.toml
  src/
    main.rs          # config from env, build router, bind address
    lib.rs           # app state + router assembly (testable)
    config.rs        # DB paths, bind address, admin key env
    error.rs         # typed error -> HTTP status + JSON body
    auth.rs          # sha256 key check against tracking.handlers (role admin)
    db.rs            # store registry, read-only/read-write open, PRAGMA introspection
    schema.rs        # table/column metadata types derived from sqlite_master
    read.rs          # generic /api/{store}/{table} list/detail/filter handlers
    mutate.rs        # typed admin actions + audit writes
    audit.rs         # append-only admin_audit table creation + writer
  tests/
    smoke.rs         # integration tests against copied DBs
```

### Configuration

- `ADMIN_DB_AGGREGATOR`, `ADMIN_DB_TRACKING`, `ADMIN_DB_INVENTORY` (defaults to the repo-relative paths above).
- `ADMIN_BIND` (default `127.0.0.1:8932`).
- `ADMIN_API_KEY` — sha256 hash is compared against `handlers.api_key_hash` with `role='admin'` and `active=1`; missing env means the service refuses to start with a clear error.

### HTTP surface

- `GET /health` — liveness plus store names; no data.
- `GET /api/stores` — registered stores and their table names from live schema metadata.
- `GET /api/:store/:table` — columns from PRAGMA, rows as JSON objects, `limit`/`offset`/simple `column=value` filters, allow-listed identifiers only.
- `GET /api/:store/:table/:id` — one row by primary key.
- `POST /api/admin/sellers/:id/status` — typed: set `status` to `known` or `not_stated`.
- `POST /api/admin/scans` — typed: append one custody scan event (validated event type, idempotency via `client_event_id`, never UPDATE/DELETE).
- `POST /api/admin/handlers/:id/rotate` — typed: set a new sha256 key hash for an admin/agent handler.
- Every mutation requires the admin key and writes one row to `admin_audit` (actor handler id, action, target, timestamp, outcome).

### Identifier safety

Table and column names are never interpolated from raw user input. They are resolved against the live `sqlite_master`/PRAGMA metadata and quoted; unknown names return 404/400. Values are always bound parameters.

### Append-only guarantees

`admin_audit` and `scan_events` have no update or delete routes. The service opens those stores in a mode where the typed actions only INSERT.

### Testing strategy

- Unit tests for identifier validation, error mapping, auth hashing, and metadata parsing.
- Integration tests with temporary copies of the three real DB files (copied into a temp dir, never the originals): schema endpoints return the expected tables; read filters work; `NULL` prices remain `null`; unauthenticated requests are rejected; a scan append creates exactly one event and duplicate `client_event_id` is idempotent; mutations produce audit rows; no route can update or delete `scan_events`.
- Verification commands: `cargo test`, `cargo clippy --workspace -- -D warnings`, `cargo fmt --check`.

## What is left to the builder

All implementation details not decided above are the builder's call, as long as they preserve the goals, constraints, and anti-goals. In particular: exact status codes, JSON envelope shape, filter syntax details, and whether the typed scan action reuses tracking's existing idempotency rules. Any such decision that would add a new write path, expose secrets, or weaken the append-only guarantee must come back to the partner instead.
