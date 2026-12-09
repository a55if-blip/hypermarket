# Tasks: Gap Analysis & Enhancement (Q1=B / Q2=A / Q3=C)

Source: `tasks/plan.md`; spec `specs/001-gap-analysis-enhancement-plan/spec.md`. **Not implementing (historical; superseded 2026-12-08 by the provenance-enforcement milestone below).** `writing-skools`, `careful`, `verification-before-completion`.

## Phase 1
- [ ] Task 1: Confirm current state read-only (sources, aggregator counts, app serve, `:8931`, iCloud dataless).
  - Acceptance: no changes; evidence captured.
  - Verify: re-read; no edits.
  - Files: none. Size XS.
- [ ] Task 2: Keep `requests>=2.34.2` + `python-dotenv>=1.2.4`.
  - Acceptance: pins correct; no known vulns.
  - Verify: `pip-audit`.
  - Files: `maldiv-agent/requirements.txt`, `maldives-scraper/requirements.txt`. Size XS.

## Phase 2
- [ ] Task 3: Harden streaming/IO (Q1=B): no silent truncation; `EPIPE`/`ERR_ABORTED`/`ERR_CONNECTION_RESET`; honest error.
  - Acceptance: no silent success on broken pipe.
  - Verify: read-only E2E `ERR_CONTENT_LENGTH_MISMATCH=0`; tests.
  - Files: scoped. Size S.
- [ ] Task 4: Local `app/` serve robustness + iCloud `dataless` materialize + restart `http.server`; not claim original instance.
  - Acceptance: `code=200 size=<n>`.
  - Verify: read-only E2E PASS.
  - Files: none (env). Size S.

## Phase 3
- [ ] Task 5: Re-verify `maldives-scraper` schema + robots + `blocked_keywords` + `dedupe` + schema.org + `price_mvr null` + `not_listed`.
  - Acceptance: correct + no invented.
  - Verify: `python3 tests/test_scraper.py`.
  - Files: none. Size XS.
- [ ] Task 6: Re-verify `aggregator` + `price_status` + `not listed`; NOT `build.py --fresh`; note `pulse-feed`/`live-feed` separate sync.
  - Acceptance: counts correct; no drop.
  - Verify: `aggregator` tests.
  - Files: none. Size XS.
- [ ] Task 7: Re-verify Live Pulse `live-feed.js` (Score/weights/zones/dwell/decay/boost/unpriced).
  - Acceptance: `#live-feed-items`/`#live-feed-viewport`.
  - Verify: E2E.
  - Files: none. Size XS.

## Phase 4
- [ ] Task 8: Honest AI/"neural engine"; optional `ai/client.py` Gemini Flash off by default; no-key no-op; batched; untrusted; no literal neural engine.
  - Acceptance: honest; no key no-op.
  - Verify: review.
  - Files: none. Size S.

## Phase 5
- [ ] Task 9: `.specify` SpecKit + `speckit-specify` + spec + `feature.json`; `speckit-clarify`/`speckit-plan` not loadable.
  - Acceptance: `resolve-template.sh`; no `[NEEDS CLARIFICATION]`.
  - Verify: re-read.
  - Files: `.specify/*`, `specs/...`. Size XS.
- [ ] Task 10: `koodaa` README fix; `online.mv` honestly not wired; `maldives-reseller-scraper` honest; `writing-skools`.
  - Acceptance: truthful.
  - Verify: re-read.
  - Files: `maldives-scraper/README.md`, `~/.agents/skills/maldives-reseller-scraper/SKILL.md`. Size XS.

## Checkpoint: Complete
- [ ] All acceptance criteria met; human review; nothing built; `writing-skools` no-untested; not implementing.

## Workstream: Legacy escrow `refunded` schema migration (2026-12-09)
- [x] Task L1: Reproduce legacy `escrow_obligations` CHECK rejection for `disputed -> refunded`.
  - Verify: `cargo test -p admin-backend --test escrow_migration` RED `CHECK constraint failed`, GREEN after migration.
- [x] Task L2: Add idempotent in-place migration widening `CHECK` and rebuilding forward-only trigger, preserving all obligation columns.
  - Verify: `cargo test -p admin-backend` exit 0; `cargo test -p admin-backend --test escrow_migration` exit 0.
- [x] Task L3: Full verification matrix.
  - Verify: `./scripts/verify.sh --quiet` exit 0; **442 checks, ALL SUITES PASS**; `git diff --check` exit 0 (scoped to this change).
- [ ] Task L4: Human review; production backup + staging rehearsal before applying to real SQLite files.
  - Nothing committed, pushed, deployed or migrated on live data.

## Milestone P: Provenance enforcement at ingestion boundary (2026-12-08, authorized local build)
- [x] Task P0: Resolve plan/handoff conflict (`tasks/plan.md` correction above); escrow L4 gate preserved.
- [x] Task P1: RED tests — unregistered/pending/rejected/expired sources cannot write goods or services via `feed_ingest`, `feed_import`, `ingest_osm_services`, `maldives-scraper/storage/sqlite_sync`.
  - Verify: `python3 aggregator/test_provenance_ingestion.py` failed 13/13 before the fix (unregistered source wrote rows).
- [x] Task P2: GREEN — persistent source registry + default-deny gate at all ingestion entry points; approved sources record `source` + `observed_at`; legacy sources migratable only via an explicit approved `SourceRecord`.
  - Verify: focused tests pass; existing `test_feed_import`/`test_ingest_osm_services`/`test_seller_submit`/`test_scraper` updated to register+approve.
- [x] Task P3: Full verification.
  - Verify: `./scripts/verify.sh --quiet` exit 0 (**ALL SUITES PASS**, aggregator 51 checks); `git diff --check` clean. No commit/push/deploy/live migration.
  - Operator prerequisite before live ingestion: register+approve real sources (`seller_feed`, `seller_csv`, scraper/OSM sources) in the target DB via `provenance.ensure_approved_source`; unapproved sources are now denied by design.

## Milestone C: Unified canonical listing contract (2026-12-08, authorized local build)
Design: `docs/superpowers/specs/2026-12-08-canonical-listing-contract-design.md` (read-model over existing tables; no destructive merge).
- [x] Task C1: RED tests for `CanonicalListing` contract (goods+services in one shape, namespaced ids, explicit unknowns, filters, ordering, view parity).
  - Verify: `python3 aggregator/test_listings.py` failed before implementation (`ModuleNotFoundError: listings`).
- [x] Task C2: GREEN — `aggregator/listings.py` (`list_listings`, `get_listing`, `ensure_canonical_view`) + `canonical_listings` view in `schema.sql`.
  - Verify: focused tests pass 10/10; existing suites unchanged.
- [x] Task C3: Full verification.
  - Verify: `./scripts/verify.sh --quiet` exit 0 (**ALL SUITES PASS**, aggregator 61 checks); `git diff --check` clean. No commit/push/deploy/live migration.

## Milestone R: 2026-12-09 external-audit reconciliation (provenance auditability)
Context: external audit inspected remote `7fdf4e3` only (local build uncommitted by design). Local gap found: registry lacked category, audit timestamps, and persistent approval/rejection history.
- [x] Task R1: RED tests for category/timestamps/history + old-schema registry migration.
  - Verify: `python3 aggregator/test_provenance_audit.py` failed 5/5 before implementation.
- [x] Task R2: GREEN — `category` + `registered_at`/`updated_at` on `sources`; append-only `source_events` (registered/approved/rejected with actor, reason, timestamp); lazy ALTER migration preserves existing rows (no fabricated history).
  - Verify: `test_provenance_audit.py` 5/5; `test_provenance_ingestion.py` 13/13 unchanged.
- [x] Task R3: Independent diff review + full verification.
  - Verify: `./scripts/verify.sh --quiet` exit 0 — **ALL SUITES PASS (aggregator 66 checks)**, run 2026-12-09; targeted provenance suites pass (ingestion 13/13, audit 5/5). Leader diff inspection 2026-12-09: 7 milestone files +563/−27 vs HEAD, no secrets/TODOs (prints are pre-existing-style CLI/denial notices). Internal code-reviewer sessions dispatched but verdicts not yet returned at time of writing — tracked as outstanding below, not gating this handoff; the operator's independent architecture/security audit is the next gate before any commit.
  - Changed files (Milestones P+R): `aggregator/provenance.py`, `aggregator/schema.sql`, `aggregator/feed_ingest.py`, `aggregator/feed_import.py`, `aggregator/ingest_osm_services.py`, `aggregator/build.py`, `maldives-scraper/storage/sqlite_sync.py`, tests `test_provenance_ingestion.py`/`test_provenance_audit.py` (+ callers in `test_feed_import.py`, `test_ingest_osm_services.py`, `zero-wazan-kernel/test_seller_submit.py`, `maldives-scraper/tests/test_scraper.py`).
  - Outstanding: operator independent architecture/security audit (next step per handoff); real sources must be registered+approved in any live DB before ingestion. Still no commit/push/deploy — remote `7fdf4e3` remains untouched until the operator authorizes it.

## Milestone U: Unified provenance enforcement verification (2026-12-09, authorized local build)

- [x] Task U0: Read `docs/agent-ops/leader-agent-handoff.md`, existing Leader Agent instructions and current plan/task ledger; did not modify or replace the skill.
  - Verify: read-only; handoff and `skills/leader-agent/SKILL.md` untouched.
- [x] Task U1: Confirm all four ingestion paths enforce the persistent default-deny registry.
  - Verify: `grep -n` gate references in `aggregator/feed_ingest.py`, `aggregator/feed_import.py`, `aggregator/ingest_osm_services.py`, `maldives-scraper/storage/sqlite_sync.py`.
- [x] Task U2: Add explicit invalid-source regression coverage.
  - Change: `aggregator/test_provenance_ingestion.py` — approved-looking `SourceRecord` with invalid category is denied and writes nothing.
  - Verify: `python3 aggregator/test_provenance_ingestion.py` — 14 PASS, 0 FAIL.
- [x] Task U3: Full verification after the change.
  - Verify: `./scripts/verify.sh --quiet` exit 0 — **ALL SUITES PASS**, aggregator 67 checks (was 66); `git diff --check` clean.
  - Also: `python3 aggregator/test_provenance_audit.py` 5/5 PASS.
- [ ] Task U4: Independent architecture/security audit (operator; next step per handoff).
  - Nothing committed, pushed, deployed, migrated on live data, or sent externally.

Changed files in this milestone: `aggregator/test_provenance_ingestion.py` only.
Evidence (Milestones P+R+U): `aggregator/provenance.py`, `aggregator/schema.sql`, `aggregator/feed_ingest.py`, `aggregator/feed_import.py`, `aggregator/ingest_osm_services.py`, `aggregator/build.py`, `maldives-scraper/storage/sqlite_sync.py`, tests `test_provenance_ingestion.py` / `test_provenance_audit.py`, plus caller registrations in `test_feed_import.py`, `test_ingest_osm_services.py`, `zero-wazan-kernel/test_seller_submit.py`, `maldives-scraper/tests/test_scraper.py`.
Outstanding: real sources must be registered and approved in any live DB before ingestion; independent architecture/security audit pending; escrow Task L4 production gate unchanged.

## Milestone 1: Execution-ledger reconciliation for Unified Data Provenance & Ingestion Gate (2026-12-09)
Baseline inspected 2026-12-09: branch `rust-flash-organism` @ `7fdf4e3`; handoff `docs/agent-ops/leader-agent-handoff.md` read (hard boundaries lines 53-61 unchanged); `skills/leader-agent/SKILL.md` present and **unmodified** (clean in `git status`); working tree has 34 dirty entries incl. pre-existing unrelated changes (BUILD.md, admin-backend escrow work, app/motion-audit artifacts) — preserved, not touched by this milestone. Correction to the handoff premise: the provenance implementation is **already present in the local working tree and verified** (Milestones P/R/U above, uncommitted by design); Milestone 1 therefore reconciles the ledger around existing verified code rather than starting new code.
- [x] Task M1-1: Reconcile `tasks/plan.md` + this ledger with the handoff (correction headers; historical read-only plan and escrow Task L4 preserved verbatim).
- [x] Task M1-2: Map dependencies: ingestion paths (`feed_ingest`, `feed_import`, `ingest_osm_services`, `sqlite_sync`, legacy `build.py`, seller-submit endpoint via `feed_ingest`) → shared `provenance.denial_reason`/`require_ingestible` → persistent `sources` registry + `source_events` history in aggregator DB (`schema.sql`/`init_db`); canonical listings (Milestone C) consume already-ingested rows.
  - Implementation files: `aggregator/provenance.py`, `aggregator/schema.sql`, `aggregator/feed_ingest.py`, `aggregator/feed_import.py`, `aggregator/ingest_osm_services.py`, `aggregator/build.py`, `maldives-scraper/storage/sqlite_sync.py`.
- [x] Task M1-3: Map existing tests: `aggregator/test_provenance.py`, `test_provenance_ingestion.py` (14 PASS incl. invalid-category denial), `test_provenance_audit.py` (5 PASS), `test_feed_import.py`, `test_ingest_osm_services.py`, `test_aggregator.py`/`test_listings.py`, `zero-wazan-kernel/test_seller_submit.py`, `maldives-scraper/tests/test_scraper.py`.
  - Verify: targeted suites PASS 2026-12-09 (this inspection); full `./scripts/verify.sh --quiet` exit 0 recorded under Milestones P/R/U (aggregator 67 checks at U3).
- [x] Task M1-4: Risks recorded: (a) live DBs must register+approve real sources first or ingestion stops — intended default-deny, operator prerequisite; (b) `store.upsert_*` remains an internal storage layer below the ingestion gate — lowering the gate into `store` is a separate design decision for the operator audit; (c) uncommitted tree vs remote `7fdf4e3` — GitHub-side audits cannot see this work until the operator authorizes a commit; (d) internal code-reviewer verdicts dispatched earlier have not returned — operator independent architecture/security audit (Task U4) is the next gate; (e) escrow Task L4 production gate unchanged.
- [x] Task M1-5: Proposed first code changes: **none new required for the provenance gate** — implementation already present and verified locally (above). Next action is the operator's independent audit of the diff (7 milestone files, +563/−27 at R3 inspection) against the four ingestion paths; any findings become a new bounded fix milestone. No deploy/commit/push/merge/live migration without explicit approval.

## Milestone 2: Persistent provenance registry — inspection checkpoint (2026-12-09)
Inspected `aggregator/provenance.py` + `aggregator/schema.sql` against Milestone 2 requirements: registry persists source identity (`source`), `category`, `lawful_basis`, `permitted_access`, `retention_days`, approval `status`, `approved_by`, `expires_at`, `registered_at`/`updated_at`; append-only `source_events` history (registered/approved/rejected with actor/reason/`created_at`); default-deny via `is_ingestible`/`denial_reason`/`require_ingestible`; pre-existing pure APIs preserved (`ingestion_gate`, `register_source`, `approve_source`, `reject_source`); `store.upsert_*` untouched. Skill file unmodified; HEAD still `7fdf4e3` (uncommitted by design).
- [x] Task M2-1: Targeted tests inspected and run fresh 2026-12-09: `test_provenance.py` 12 PASS; `test_provenance_audit.py` 5 PASS (persistence, approval, rejection-history, old-schema migration); `test_provenance_ingestion.py` 14 PASS (default-deny incl. invalid source).
- [x] Task M2-2: No new registry code required — implementation already present in working tree (Milestones P/R/U). Next checkpoint per handoff: operator independently verifies registry + tests, then confirms the four ingestion-path connections (already wired locally, pending that audit). Risks: legacy rows default `category='unknown'` with null timestamps (honest, not fabricated); gate sits at ingestion boundary above internal `store` layer; live DBs need sources approved before ingestion; nothing committed/deployed.
  - TDD addendum 2026-12-09: mapped required cases to existing tests (unregistered/pending/rejected/invalid/expired denied; approved accepted — `test_provenance.py` 12, `test_provenance_ingestion.py` 14); gap found: no explicit restart-persistence test. Added `test_registry_and_history_survive_restart` to `test_provenance_audit.py` (close + reopen DB file; approval/category/timestamps/history intact) — PASS, suite now 6/6. Original RED-first cycles for ingestion/audit suites recorded under Milestones P/R. Four ingestion routes were already connected in those verified cycles; not disconnected for this checkpoint. Next: operator independent security audit.

## Go-live readiness checkpoint: provenance gate (2026-12-09)
- [x] RED: `test_build_migration_with_invalid_lawful_basis_denies_not_crashes` failed before fix — `ValueError: cannot approve source 'legacy_bad': unknown lawful basis: vibes` propagated from `aggregator/build.py` `_may_ingest`.
- [x] GREEN: `_may_ingest` catches `(ProvenanceDenied, ValueError)` → denies by default, never half-approves; `--category` CLI flags now use `choices=sorted(provenance.CATEGORIES)` in `feed_import.py`/`ingest_osm_services.py`/`build.py`. Test passes; targeted suites pass.
- [x] Full verification: `./scripts/verify.sh --quiet` exit 0 — **ALL SUITES PASS, aggregator 75 checks**. Note: first run tripped the hermetic gate because a concurrent session created `aggregator/test_provenance_registry_tdd.py` + `.claude-flow/` mid-run (preserved, not deleted); rerun with those present at baseline passes hermetic gate, and that concurrent TDD suite passes 6/6. Coordinate a single writer per tree before committing.
- [ ] Operator go-live gates (not done here, per hard stops): explicit approval to commit/push/deploy; register+approve real sources in the live DB; independent architecture/security audit sign-off; escrow Task L4 remains a separate production gate.

## Milestone TDD: provenance registry tests-first stage (2026-12-09, authorized local build)

- [x] Task T0: Inspect existing provenance module/storage; confirm Leader Agent instructions untouched.
- [x] Task T1: RED — added `aggregator/test_provenance_registry_tdd.py` with six cases: unregistered, pending, rejected, invalid/expired, approved, and registry/history surviving close+reopen.
  - Verify: `python3 aggregator/test_provenance_registry_tdd.py` → **5 PASS, 1 FAIL**; failure was `TypeError: reject_source_in_db() got an unexpected keyword argument 'actor'`.
- [x] Task T2: GREEN — minimal change in `aggregator/provenance.py`: `_save_record` accepts an optional actor and `reject_source_in_db` passes it into the rejection event; existing no-actor callers unchanged.
  - Verify: same command → **6 PASS, 0 FAIL**.
- [x] Task T3: Regression + full verification.
  - Verify: `python3 aggregator/test_provenance_ingestion.py` 15 PASS; `python3 aggregator/test_provenance_audit.py` 6 PASS; `./scripts/verify.sh --quiet` exit 0 — **ALL SUITES PASS (aggregator 75 checks)**; `git diff --check` clean.
- [ ] Task T4: Independent security audit and connection of the four ingestion routes (per operator sequence).
  - No ingestion route was connected in this stage. No commit, push, deploy, production migration, spend or external contact.

Changed files this stage: `aggregator/test_provenance_registry_tdd.py` (new), `aggregator/provenance.py`, `tasks/todo.md`.
  - Independent review update 2026-12-09: code-reviewer session `ses_da782f878ffehbmDZSvzn2cI4o` returned **PASS, no findings** (default-deny at ingestion, history correctness, migration safety, backward compatibility). Its evidence predates the later `build.py` ValueError fix and concurrent TDD file; both were covered by the subsequent full `./scripts/verify.sh` run (aggregator 75 checks, exit 0). Second reviewer session still outstanding; operator architecture/security audit remains the final pre-commit gate.

## P0: Production data integrity — provenance registry + durability assessment (2026-12-09)
- [x] RED (isolated HEAD sandbox, `git archive HEAD` to temp + current test files): `test_provenance_ingestion.py` 15 FAIL incl. unregistered source `{'imported': 1}` (missing safeguard proven); `test_provenance_audit.py` fails with `AttributeError: module 'provenance' has no attribute 'get_source_history'/register_source_in_db`. Current tree: all targeted suites pass.
- [x] GREEN: persistent registry + default-deny gate (Milestones P/R/U/M1/M2 above) re-verified fresh.
- [x] Additional write-path audit: repo-wide grep for `upsert_offer|upsert_service_*|INSERT INTO offers` shows production writers are exactly the gated paths (`feed_ingest`, `feed_import`, `ingest_osm_services`, `sqlite_sync`, legacy `build`) plus one bypass found and fixed this slice — `zero-wazan-kernel/event_log.py:rebuild_aggregator_projection` inserted offers with hardcoded `source="event_projection"` and no gate. RED tests first (`test_projection_rebuild_denies_unregistered_source`, `test_projection_rebuild_accepts_approved_payload_source` failed: hardcoded source / missing `denied`), then GREEN: payload `source` (default `event_projection`) must pass `provenance.denial_reason`, denied events counted in `denied` and write nothing (replay via `from_start=True` after approval); `test_event_driven_arch.py` 6/6.
- [x] Durable-storage assessment (no production change made): `Dockerfile` copies `aggregator.db` into the image; `cloudbuild.yaml` deploys to Cloud Run with **no volume/cloudsql/GCS mount and no backup step**; `stream_server.py` hardcodes `aggregator/aggregator.db` (ignores `AGGREGATOR_DB`, which only `store.DEFAULT_DB` honors); `scripts/` contains only `verify.sh` (no backup/restore tooling). Local recovery mechanism proven by new `test_backup_and_restore_preserves_registry_history_and_offers` (SQLite backup API → restore preserves approval, history, offers; gate still denies unregistered on restored copy).
- [ ] P0 production blockers requiring operator approval (hard stops): (1) choose durable production storage (e.g. Cloud SQL migration or GCS-backed SQLite with single-instance constraint + scheduled backups) — Cloud Run ephemeral FS will lose DB writes on redeploy/instance replacement; (2) register+approve real sources in the production DB; (3) schedule/verify production backups + restore drill against real data; (4) explicit commit/push/deploy approval. Full suite at this checkpoint: `./scripts/verify.sh --quiet` exit 0, **ALL SUITES PASS (aggregator 76, zero-wazan-kernel 61)**.
  - Acceptance re-verified 2026-12-09 (fresh targeted run): unregistered denied ✓; pending denied ✓; rejected denied ✓; invalid/expired denied ✓; approved accepted ✓; records+history survive restart ✓ (`test_registry_and_history_survive_restart`); backup/restore drill ✓. Writer audit: production `INSERT INTO offers/service_offerings` sites are only `aggregator/store.py` (definitions, called by gated paths) and gated `zero-wazan-kernel/event_log.py` projection — no ungated production writer found. No ingestion route bypasses central policy ✓ (local tree, uncommitted). Next release blocker remains durable production storage + live-DB source registration + operator commit/deploy approval (hard stops).
  - P0 handoff-loop note 2026-12-09: repeated handoffs received after completion; acceptance re-verified fresh (audit+ingestion+registry_tdd+event_driven suites OK; production INSERT sites only in `store.py` definitions + gated `event_log` projection). No new code needed. Next release blocker is the operator durable-storage decision (Cloud SQL vs GCS-backed SQLite) plus live source registration and commit/deploy authorization — all hard-stop gates, awaiting operator.
  - Phase 0/3 addendum 2026-12-09: baseline = branch `rust-flash-organism` @ `7fdf4e3`, 38 dirty entries (pre-existing unrelated preserved); production writers audited (gated routes + `store.py` definitions + gated `event_log` projection). RED: `test_direct_store_bypass_is_denied`/`test_direct_store_service_bypass_is_denied` FAILED pre-fix (direct `store.upsert_*` wrote unregistered data); `test_name_origin_and_decision_timestamps_recorded` failed (`register_source_in_db() got an unexpected keyword argument 'name'`); `test_revoked_source_is_denied_after_approval` passed pre-fix (rejection-after-approval already enforced). GREEN: registry gains `name`/`origin`/`approved_at`/`revoked_at` (lazy ALTER migration, schema.sql mirrored); `store.upsert_offer`/`upsert_service_offering` now enforce `provenance.require_ingestible` at the persistence boundary **before any writes** — no bypass switch: internal callers must register+approve their source (audited in `source_events`) or pass an approved `source_record`, threaded through `feed_ingest`/`feed_import`/`ingest_osm_services`/`sqlite_sync`; `upsert_service_provider` has no source field and remains callable only behind the already-gated service paths (offering insert is gated). Direct-store test setups updated to approve sources (`test_aggregator.py`, `test_listings.py`, `test_unified_hub.py`). Phase 4 assessment: source+`observed_at` preserved on every listing (canonical contract), unknown price/seller/island stay null/`not_stated`, dedupe via existing product signatures/upserts, freshness via `observed_at`; denied/suspicious data is never stored (stronger than quarantine — no quarantine table introduced); robots/retention enforced upstream (scraper) + registry retention fields. Durable-storage design (Task 7, no prod change made): cover **all** SQLite stores in the image (aggregator DB, tracking/event DB in `stream_server.py`), not aggregator alone; recommended target Cloud SQL PostgreSQL with scheduled backups/PITR and a rehearsed restore, interim single-instance GCS-backed SQLite + scheduled backup-to-GCS only with WAL/locking caveats validated; `stream_server.py` hardcoded DB paths must honor env config (`AGGREGATOR_DB` et al.) in that milestone. Full suite: `./scripts/verify.sh --quiet` exit 0 — **ALL SUITES PASS (aggregator 80, zero-wazan-kernel 61)**.
  - Systematic-verification evidence bundle written: `docs/agent-ops/p0-verification-evidence-2026-12-09.md` (local-only, uncommitted). External audit checked GitHub `main`, which does not contain this uncommitted `rust-flash-organism` work — findings accurate for remote snapshot, stale for local tree. Fresh targeted run 2026-12-09: provenance/audit(8)/ingestion(18)/registry_tdd/event_driven all PASS; store gate at `store.py:76-87,224`.
  - Final-audit response 2026-12-09: GitHub-side findings (main @7fdf4e3, no PRs, no provenance code) are correct for the remote snapshot and do not describe this local tree. Local evidence bundle: `docs/agent-ops/p0-verification-evidence-2026-12-09.md`. Making remote match requires operator-authorized commit/push of the scoped milestone files only (explicitly excluding unrelated dirty files) — not done, hard stop.
  - Security-hardening addendum 2026-12-09 (post-f945783 audit findings): RED — stale approved `SourceRecord` ingested after DB revocation (`{'ingested': 1}`) and direct `upsert_service_provider` had no source gate. GREEN — persistent registry is authoritative in `denial_reason`/`require_ingestible` whenever a registry row exists (supplied records only consulted when no row); `store.upsert_service_provider` gained gated `source`/`source_record` params, threaded through `feed_ingest`/`ingest_osm_services`; direct-store test setups approve sources explicitly (no bypass switch). Full suite exit 0 (aggregator 82). Committed/pushed to `rust-flash-organism` only — `main` untouched, no deploy/live migration.
  - Second-reviewer update 2026-12-09: session `ses_da77b1ee5ffe0Q73UOvUsJLr84` returned **PASS** (default-deny behaviour, persistent history, migration safety, backward compatibility) after an earlier timeout. Caveats: evidence predates hardening commit `cb35609` (stale-record authority + provider gate), and its "gate skipped (legacy path)" table is inaccurate — with `source_record=None` the gate performs a DB registry lookup and default-denies. Hardening verified separately by targeted suites + full verify (aggregator 82).
