# P0 verification evidence — persistent provenance registry (local, 2026-12-09)

**Scope note for the independent auditor:** this work is in the local working
tree on branch `rust-flash-organism` @ `7fdf4e3`, **uncommitted** (no
commit/push/deploy authorized yet). Audits of GitHub `main` will not see it
until the operator authorizes a push. Nothing below claims remote state.

## Baseline

- Branch/HEAD: `rust-flash-organism` @ `7fdf4e3`
- Unrelated pre-existing dirty files preserved (BUILD.md, admin-backend, motion-audit, concurrent `aggregator/test_provenance_registry_tdd.py`, `.claude-flow/`)
- Leader Agent skill (`skills/leader-agent/SKILL.md`) unmodified

## RED evidence (HEAD sandbox, captured 2026-12-09)

Current suites run against `git archive HEAD` code in a temp dir:
- `test_provenance_ingestion.py`: **15 FAIL** incl. unregistered source `{'imported': 1}`
- `test_provenance_audit.py`: `AttributeError: module 'provenance' has no attribute 'get_source_history'`
- Direct-store bypass tests (added this cycle): FAILED pre-fix — `store.upsert_*` wrote unregistered data

## Enforcement points (local tree)

| Path | Gate |
|---|---|
| `aggregator/feed_ingest.py` | `provenance.denial_reason` per item + `source_record` threaded to store |
| `aggregator/feed_import.py` | `provenance.denial_reason` per row + threaded |
| `aggregator/ingest_osm_services.py` | `provenance.require_ingestible` upfront (batch) + threaded |
| `maldives-scraper/storage/sqlite_sync.py` | `provenance.denial_reason` per item + threaded |
| `aggregator/build.py` (legacy) | `_may_ingest` DB-registry gate; invalid migration params deny (ValueError caught) |
| `zero-wazan-kernel/event_log.py` projection | `provenance.denial_reason` on payload `source` (default `event_projection`); denied counted, nothing written |
| `aggregator/store.py` (boundary) | `_require_source` → `provenance.require_ingestible` in `upsert_offer` (line 87) and `upsert_service_offering` (line 224), **before any writes**; no bypass switch — internal callers register+approve (audited) |

Production `INSERT INTO offers/service_offerings` sites: only `store.py`
definitions (lines 95/232) and the gated `event_log` projection
(`INSERT OR IGNORE`). `upsert_service_provider` has no source field; it is
only reached behind already-gated service paths, and offering inserts are gated.

## Persistent registry

`sources` table: identity, category, name, origin, lawful basis, permitted
access, retention, status, approving operator, expiry, `registered_at`,
`updated_at`, `approved_at`, `revoked_at`. Append-only `source_events`:
registered/approved/rejected with actor, reason, timestamp. Lazy ALTER
migration preserves pre-existing rows (category `unknown`, no fabricated history).

## Test evidence (fresh local run 2026-12-09)

- `aggregator/test_provenance.py` — PASS (12)
- `aggregator/test_provenance_audit.py` — **8 PASS** (incl. restart + backup/restore)
- `aggregator/test_provenance_ingestion.py` — **18 PASS** (unregistered/pending/rejected/invalid/expired/revoked denied; approved accepted; direct-store bypass denied)
- `aggregator/test_provenance_registry_tdd.py` — PASS (6, concurrent-session file)
- `zero-wazan-kernel/test_event_driven_arch.py` — PASS (6, incl. projection deny/accept)
- Full suite last recorded: `./scripts/verify.sh --quiet` exit 0 — ALL SUITES PASS (aggregator 80, zero-wazan-kernel 61)

## Ledger note

`tasks/plan.md`/`todo.md` retain the historical read-only plan (unchecked
Tasks 1–10) **as history**, superseded by dated correction headers;
implementation milestones P/R/U/M1/M2/P0 are checked with evidence. Escrow
Task L4 gate unchanged.

## Remaining blockers (operator gates, not code)

1. Durable production storage: Cloud Run ephemeral SQLite (aggregator +
   tracking/event DBs), no backup config — needs chosen target (recommended
   Cloud SQL PostgreSQL) + migration approval.
2. Register+approve real sources in any live DB.
3. Commit/push/deploy authorization; independent security audit sign-off
   (first internal reviewer PASS; second outstanding).
