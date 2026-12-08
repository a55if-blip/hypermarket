# Admin Backend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Rust Axum admin service that derives read access from the three live SQLite schemas and exposes a small set of typed, audited admin mutations.

**Architecture:** A new `admin-backend/` workspace crate with a `lib.rs` router assembly (testable in-process) and a thin `main.rs` binary. Reads are generated from `sqlite_master`/`PRAGMA table_info`; writes go only through typed handlers that insert into append-only tables. The tracking DB's existing `handlers` table supplies admin identity via a sha256-hashed API key.

**Tech Stack:** Rust 1.100.0, axum 0.8.9, tokio, rusqlite 0.41.1, serde/serde_json, sha2 0.10.x, thiserror, tower (tests only).

**Spec:** `docs/superpowers/specs/2026-12-04-admin-backend-design.md`

## Global Constraints

- Workspace resolver is `"2"`; existing members `organism-core`, `organism-wasm`, `organism-stage` must keep building.
- Default DB paths: `aggregator/aggregator.db`, `tracking/tracking.db`, `maldiv-agent/data/inventory.sqlite3`, resolved relative to workspace root.
- Default bind `127.0.0.1:8932`; admin key only from `ADMIN_API_KEY` env; absence is a startup error, never a default key.
- Admin key is sha256 hex compared to `tracking.handlers.api_key_hash` where `role='admin'` AND `active=1`.
- `scan_events` is append-only: no UPDATE/DELETE route, ever. `admin_audit` is append-only too.
- Table/column identifiers from requests must be validated against live metadata and quoted; values must be bound parameters.
- `price_mvr IS NULL` + `price_status='not_listed'` is a fact: JSON `null` must be preserved, never coerced or dropped.
- No secrets in source; no network calls at runtime; no claims of unimplemented features.

## Review Focus

These inputs and failure modes are not fully pinned by any single task's happy path; each is paired with a test in the owning task below.

1. **SQL identifier injection via `:store`/`:table`/filter keys** — a request for an unknown or crafted table/column must return 4xx and never reach the DB as raw SQL. → Task 3 test `unknown_table_is_rejected_without_query_execution`.
2. **Unauthenticated read and mutation access** — missing/wrong key must return 401 on every route except `/health`. → Task 4 test `protected_routes_require_admin_key` and Task 5 test `mutation_requires_admin_key`.
3. **Attempts to mutate `scan_events`** — there must be no route that updates or deletes custody events, and a repeated `client_event_id` must be idempotent. → Task 5 tests `no_update_or_delete_route_for_scan_events` and `duplicate_client_event_id_is_idempotent`.
4. **Null price semantics** — a `not_listed` offer must return `price_mvr: null`, not `0`, omitted, or a guessed value. → Task 4 test `null_price_stays_null`.
5. **Missing DB files / unconfigured key at startup** — must fail with a clear error, not panic or silently serve empty data. → Task 1 test `missing_admin_key_is_startup_error`.

---

### Task 1: Workspace scaffold, config, error type

**Files:**
- Modify: `Cargo.toml` (add `"admin-backend"` member)
- Create: `admin-backend/Cargo.toml`
- Create: `admin-backend/src/config.rs`
- Create: `admin-backend/src/error.rs`
- Create: `admin-backend/src/lib.rs` (temporary: re-exports only)
- Test: `admin-backend/tests/config.rs`

**Interfaces:**
- Produces: `config::Config { aggregator_path: PathBuf, tracking_path: PathBuf, inventory_path: PathBuf, bind: String, admin_api_key: String }`; `Config::from_env() -> Result<Config, AppError>`; `Config::with_defaults() -> Config` (test helper).
- Produces: `error::AppError` variants `BadRequest(String)`, `Unauthorized`, `NotFound(String)`, `Db(String)`, `Config(String)`, `Internal(String)`; implements `IntoResponse` as `(StatusCode, Json<ErrorBody>)`, `ErrorBody { error: String }`. Status mapping: BadRequest 400, Unauthorized 401, NotFound 404, Config/Internal/Db 500.

- [ ] **Step 1: Write failing tests** in `admin-backend/tests/config.rs`:
  - `defaults_point_at_real_db_files` — `Config::with_defaults()` paths end with the three exact filenames from Global Constraints and bind is `127.0.0.1:8932`.
  - `missing_admin_key_is_startup_error` — with `ADMIN_API_KEY` removed from env, `Config::from_env()` returns `Err(AppError::Config(_))` containing the string `ADMIN_API_KEY`.
  - `error_mapping_is_honest` — construct each `AppError` variant, call `IntoResponse`, assert the expected status code and that the JSON body's `error` field is non-empty.

- [ ] **Step 2: Run the test to verify it fails**
  Run: `cargo test -p admin-backend --test config`
  Expected: compile failure (no `admin-backend` crate yet).

- [ ] **Step 3: Implement scaffold, `Config`, and `AppError`**
  Add the workspace member and crate manifest with pinned deps: `axum = "0.8.9"`, `tokio = { version = "1", features = ["macros","rt-multi-thread"] }`, `rusqlite = { version = "0.41", features = ["bundled"] }`, `serde = { version = "1", features = ["derive"] }`, `serde_json = "1"`, `sha2 = "0.10"`, `hex = "0.4"`, `thiserror = "2"`. Dev-deps: `tower = { version = "0.5", features = ["util"] }`. Use `std::env::var` for env reads; do not use `dotenv`. Implement `IntoResponse` manually with axum's `Json`.

- [ ] **Step 4: Run test to verify it passes**
  Run: `cargo test -p admin-backend --test config`
  Expected: 3 passed.

- [ ] **Step 5: Commit**
  `git add Cargo.toml admin-backend/ && git commit -m "feat(admin): scaffold crate, config and error types"`

---

### Task 2: Store registry and schema introspection

**Files:**
- Create: `admin-backend/src/store.rs` (`Store` enum + path registry)
- Create: `admin-backend/src/schema.rs` (`TableMeta`, `ColumnMeta`, introspection functions)
- Test: `admin-backend/tests/schema.rs`

**Interfaces:**
- Consumes: `config::Config`, `error::AppError` (Task 1).
- Produces: `store::Store` enum `Aggregator | Tracking | Inventory`, impl `FromStr` (case-insensitive names `aggregator`, `tracking`, `inventory`) and `as_str`; `store::Registry { paths: HashMap<Store, PathBuf> }`, `Registry::from_config(&Config) -> Self`, `Registry::connect(&self, Store) -> Result<Connection, AppError>` (open read-write; callers that only read use read-only SQL), `Registry::tables(&self, Store) -> Result<Vec<TableMeta>, AppError>`.
- Produces: `schema::TableMeta { name: String, columns: Vec<ColumnMeta>, primary_key: Vec<String> }`; `schema::ColumnMeta { name: String, decl_type: String, not_null: bool, primary_key: bool }`; `schema::find_table<'a>(tables: &'a [TableMeta], name: &str) -> Option<&'a TableMeta>`; `schema::quote_ident(name: &str) -> Option<String>` returning `Some("\"escaped\"")` only for names matching `^[A-Za-z_][A-Za-z0-9_]*$`, else `None`.

- [ ] **Step 1: Write failing tests** in `admin-backend/tests/schema.rs`. Use a helper that copies each real DB from the repo path into `std::env::temp_dir()` with a unique name and removes it at drop; never open the originals for writes.
  - `all_three_stores_expose_expected_tables` — aggregator contains `sellers`, `products`, `offers`, `price_snapshots`; tracking contains `handlers`, `locations`, `orders`, `packages`, `scan_events`, `webhook_outbox`; inventory contains `sellers`, `products`, `runs`.
  - `column_metadata_matches_tracking_scan_events` — `scan_events` columns include `package_id`, `client_event_id`, `handler_id`, `event_type`, `device_time`, and `primary_key` contains `id`.
  - `quote_ident_rejects_injection` — `quote_ident("offers; DROP TABLE offers")` is `None`; `quote_ident("price_mvr")` is `Some("\"price_mvr\"")`.

- [ ] **Step 2: Run test to verify it fails**
  Run: `cargo test -p admin-backend --test schema`
  Expected: compile failure (missing `store`/`schema` modules).

- [ ] **Step 3: Implement `Store`, `Registry`, and introspection**
  Read `sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'` ordered by name; for each table parse `PRAGMA table_info(<quoted>)` into `ColumnMeta` (`pk > 0` means primary key). Return `AppError::Db` on any sqlite error. Do not use `unwrap`/`expect` in library code.

- [ ] **Step 4: Run test to verify it passes**
  Run: `cargo test -p admin-backend --test schema`
  Expected: 3 passed.

- [ ] **Step 5: Commit**
  `git add admin-backend/src/store.rs admin-backend/src/schema.rs admin-backend/tests/schema.rs && git commit -m "feat(admin): schema-derived store registry"`

---

### Task 3: Auth against tracking handlers

**Files:**
- Create: `admin-backend/src/auth.rs`
- Test: `admin-backend/tests/auth.rs`

**Interfaces:**
- Consumes: `error::AppError` (Task 1); tracking `Connection` (Task 2).
- Produces: `auth::HandlerIdentity { id: String, role: String }`; `auth::authorize(headers: &HeaderMap, conn: &Connection) -> Result<HandlerIdentity, AppError>` — reads `X-Api-Key`, sha256-hex digests it, queries `handlers WHERE api_key_hash = ?1 AND active = 1`, requires `role='admin'`, returns `Unauthorized` on any failure including missing header and DB error.
- Produces: `auth::sha256_hex(input: &str) -> String` for tests and key rotation.

- [ ] **Step 1: Write failing tests** in `admin-backend/tests/auth.rs` (temp copy of tracking DB; use its seeded `dev-admin-key` with hash computed by `sha256_hex`):
  - `valid_admin_key_is_accepted` — returns `HandlerIdentity` with role `admin`.
  - `wrong_or_missing_key_is_rejected` — both cases return `AppError::Unauthorized`.
  - `inactive_or_non_admin_handler_is_rejected` — insert a `courier` handler with a known hash, then a second test flips `active=0` on the admin; both return `Unauthorized`.

- [ ] **Step 2: Run test to verify it fails**
  Run: `cargo test -p admin-backend --test auth`
  Expected: compile failure (missing `auth` module).

- [ ] **Step 3: Implement auth**
  Use `sha2::Sha256` + `hex::encode`. Compare hashes in SQL with a bound parameter. Constant-time comparison of the stored hash is not required because the lookup is by exact hash; do not log the key.

- [ ] **Step 4: Run test to verify it passes**
  Run: `cargo test -p admin-backend --test auth`
  Expected: 3 passed.

- [ ] **Step 5: Commit**
  `git add admin-backend/src/auth.rs admin-backend/tests/auth.rs && git commit -m "feat(admin): admin API-key authentication"`

---

### Task 4: Generic schema-derived read API and router assembly

**Files:**
- Create: `admin-backend/src/read.rs`
- Modify: `admin-backend/src/lib.rs` (define `AppState`, `build_router`, `run`)
- Create: `admin-backend/src/main.rs`
- Test: `admin-backend/tests/read_api.rs`

**Interfaces:**
- Consumes: `store::Registry`, `schema::{TableMeta, ColumnMeta, find_table, quote_ident}`, `auth::authorize`, `error::AppError` (Tasks 1–3).
- Produces: `AppState { registry: Arc<Registry> }` with `Clone`; `build_router(state: AppState) -> Router`; `run(config: Config) -> Result<(), AppError>` binding `config.bind`.
- Produces JSON shapes: `{"store":"aggregator","tables":[{"name":...,"columns":[{"name","decl_type","not_null","primary_key"}],"primary_key":[...]}]}` for `/api/stores`; `{"store","table","columns":[...],"rows":[{...}],"limit","offset"}` for list; `{"store","table","row":{...}}` for detail.
- Query params: `limit` (default 50, max 500), `offset` (default 0), and `column=value` filters where `column` must exist in `TableMeta`.

- [ ] **Step 1: Write failing tests** in `admin-backend/tests/read_api.rs`. Build the router with `build_router` and a temp-copy registry; call routes with `tower::ServiceExt::oneshot` and `axum::body::Body`; include `X-Api-Key: <sha256 of dev-admin-key>` on protected calls.
  - `health_and_stores_are_accessible` — `/health` returns 200 without a key; `/api/stores` returns 200 with a key and lists all three store names.
  - `protected_routes_require_admin_key` — `/api/stores`, `/api/aggregator/offers`, and `/api/tracking/scan_events` each return 401 without a key.
  - `list_rows_returns_columns_and_filters` — `/api/aggregator/offers?price_status=not_listed&limit=5` returns 200, every row has `price_status == "not_listed"`, and `rows.len() <= 5`.
  - `null_price_stays_null` — from the same result, any row with `price_status='not_listed'` has JSON `price_mvr == Value::Null`.
  - `unknown_table_is_rejected_without_query_execution` — `/api/aggregator/offers%3BDROP+TABLE+offers` returns 404 or 400 and a subsequent valid request to `/api/aggregator/offers` still succeeds with rows.
  - `detail_by_primary_key` — pick an id from the list result, GET `/api/aggregator/offers/<id>`, assert 200 and matching `id`.

- [ ] **Step 2: Run test to verify it fails**
  Run: `cargo test -p admin-backend --test read_api`
  Expected: compile failure (missing `read`/router).

- [ ] **Step 3: Implement read handlers and router**
  Routes: `/health`, `/api/stores`, `/api/:store/:table`, `/api/:store/:table/:id`. Resolve `Store` via `FromStr`; resolve table via `find_table`; reject unknown with `NotFound`/`BadRequest`. Build SQL with quoted validated identifiers and bound filter values (`WHERE col = ?` joined by AND), `LIMIT ? OFFSET ?`. Use `rusqlite::Row` column names to build `serde_json::Map<String, Value>`; map sqlite `NULL` to `Value::Null`. `main.rs` calls `Config::from_env()`, `Registry::from_config`, `build_router`, then axum's server on `config.bind`; on error, print to stderr and exit non-zero. No `unwrap`/`expect` in library code.

- [ ] **Step 4: Run test to verify it passes**
  Run: `cargo test -p admin-backend --test read_api`
  Expected: 6 passed.

- [ ] **Step 5: Commit**
  `git add admin-backend/src/read.rs admin-backend/src/lib.rs admin-backend/src/main.rs admin-backend/tests/read_api.rs && git commit -m "feat(admin): schema-derived read API and server"`

---

### Task 5: Typed mutations, audit trail, and append-only guarantees

**Files:**
- Create: `admin-backend/src/mutate.rs`
- Create: `admin-backend/src/audit.rs`
- Modify: `admin-backend/src/lib.rs` (add mutation routes to `build_router` and `AppState.audit_path`)
- Test: `admin-backend/tests/mutate.rs`

**Interfaces:**
- Consumes: `auth::{authorize, sha256_hex}`, `error::AppError`, `store::Registry`, `schema::quote_ident` (Tasks 1–4).
- Produces: request bodies as serde structs: `SellerStatusRequest { status: String }`, `ScanRequest { package_id, client_event_id, handler_id, location_id: Option<String>, event_type: String, device_time: String, note: Option<String> }`, `RotateRequest { new_key: String }`.
- Produces: `audit::ensure_audit_table(conn: &Connection) -> Result<(), AppError>` creating `admin_audit (id TEXT PRIMARY KEY, actor_id TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL, outcome TEXT NOT NULL, created_at TEXT NOT NULL)`; `audit::record(conn, actor_id, action, target, outcome) -> Result<(), AppError>`; no update/delete helper exists.
- Produces: `mutate::set_seller_status(conn, id, status)`, `mutate::append_scan(conn, req, actor_id)`, `mutate::rotate_handler_key(conn, id, new_hash)`, all `-> Result<serde_json::Value, AppError>`. Audit rows are written for both success and failure outcomes of each typed action.

- [ ] **Step 1: Write failing tests** in `admin-backend/tests/mutate.rs` using temp DB copies and the router from `build_router`:
  - `mutation_requires_admin_key` — all three POST routes return 401 without a key.
  - `seller_status_is_curved_and_audited` — POST a valid `known` status returns 200, the row changed in the temp aggregator copy, and one `admin_audit` row with `action='set_seller_status'` exists in that copy. An invalid status (`bogus`) returns 400 and still creates an audit row with `outcome='rejected'`.
  - `scan_append_is_idempotent_and_audited` — POST one valid scan (use an existing `package_id`, `handler_id`, and event type `PICKED_UP` from tracking's data) returns 200 and `scan_events` grows by exactly one; repeat with the same `client_event_id` returns 200 with `duplicate: true` and the count does not grow; two audit rows exist.
  - `duplicate_client_event_id_is_idempotent` — covered by the count assertions above.
  - `no_update_or_delete_route_for_scan_events` — `PATCH`/`DELETE` to `/api/admin/scans` and any `DELETE` to `/api/tracking/scan_events` return 405 (route absent), and the scan count is unchanged.
  - `handler_rotation_uses_sha256` — POST a rotate for the seeded admin handler with a new key; `authorize` accepts the new key and rejects the old one in the temp copy; audit row exists.

- [ ] **Step 2: Run test to verify it fails**
  Run: `cargo test -p admin-backend --test mutate`
  Expected: compile failure (missing `mutate`/`audit`).

- [ ] **Step 3: Implement audit and typed mutations**
  Create `admin_audit` in the tracking DB at startup via `ensure_audit_table` (idempotent `CREATE TABLE IF NOT EXISTS`). Validate `status` against exactly `known|not_stated`; validate `event_type` against the six values in `tracking/schema.sql`; insert scans with `INSERT ... ON CONFLICT(package_id, client_event_id) DO NOTHING` and report `duplicate` from `rows_affected`. Bind all values. Do not add any generic UPDATE/DELETE route. `main.rs` calls `ensure_audit_table` before binding.

- [ ] **Step 4: Run test to verify it passes**
  Run: `cargo test -p admin-backend --test mutate`
  Expected: 5 passed.

- [ ] **Step 5: Commit**
  `git add admin-backend/src/mutate.rs admin-backend/src/audit.rs admin-backend/src/lib.rs admin-backend/src/main.rs admin-backend/tests/mutate.rs && git commit -m "feat(admin): typed audited mutations with append-only custody scans"`

---

### Task 6: Full verification and honesty pass

**Files:**
- Modify: `admin-backend/README.md` (create: real commands, env vars, endpoints, explicit non-goals)
- No product code changes expected.

**Interfaces:**
- Consumes: all of Tasks 1–5.

- [ ] **Step 1: Run the whole crate's tests**
  Run: `cargo test -p admin-backend`
  Expected: all tests pass; record the exact count from output.

- [ ] **Step 2: Run lint with warnings denied**
  Run: `cargo clippy -p admin-backend --all-targets -- -D warnings`
  Expected: no warnings, exit 0. Fix warnings rather than suppressing them.

- [ ] **Step 3: Check formatting**
  Run: `cargo fmt --check`
  Expected: exit 0. If it fails, run `cargo fmt` and re-check.

- [ ] **Step 4: Verify the existing workspace still builds**
  Run: `cargo check --workspace`
  Expected: exit 0 for organism crates and the new crate.

- [ ] **Step 5: Confirm no secrets or unimplemented placeholders**
  Run: `grep -RniE "(sk-|api[_-]?key\s*[:=]\s*\"|TODO|unimplemented!|todo!)" admin-backend/src | head -30`
  Expected: no real secrets; no `todo!`/`unimplemented!`. Any remaining TODO must be removed or implemented.

- [ ] **Step 6: Write README with only observed commands and behavior**
  Include the verified test/lint/fmt commands, required env vars, endpoint table, and the append-only/non-goal statements from the design doc. Do not claim production readiness or implement features not built.

- [ ] **Step 7: Commit**
  `git add admin-backend/README.md && git commit -m "docs(admin): README with verified commands and non-goals"`

---

## Self-review

- **Spec coverage:** all three stores (Task 2 & 4), schema-derived reads (Task 2 & 4), typed audited mutations (Task 5), admin key auth (Task 3 & 5), append-only guarantees (Task 5), verification (Task 6), config/env safety (Task 1) are covered. No requirement lacks a task.
- **Step scan:** each step has a single checkable result; test steps carry names and assertions, code steps carry signatures and exact values, verification steps carry commands and expected output.
- **Type consistency:** `Config`, `AppError`, `Store`, `Registry`, `TableMeta`, `ColumnMeta`, `HandlerIdentity`, `AppState`, `build_router`, `sha256_hex`, `ensure_audit_table`, and the three `mutate::` functions keep one spelling across tasks.
- **Review Focus:** all five inputs from the section above are pinned by named tests in Tasks 1, 3, 4, and 5.
- **Proportion:** the plan is longer than the design doc because it carries signatures and test assertions, not full program bodies; no task contains a complete implementation transcript.
