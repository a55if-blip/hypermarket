# Leader-agent ledger — provenance enforcement (2026-12-08)

Brief: resolve plan/handoff conflict, then enforce FR-003 provenance at every
ingestion boundary (default-deny). Constraints preserved: escrow Task L4 gate,
no deploy/commit/push/live migration. Operator note: production/seller-submit
sources `seller_feed`/`seller_csv` must be registered+approved in the live DB
(`provenance.ensure_approved_source`) before ingestion will accept them.

| iteration | gap | change | command | result |
|---|---|---|---|---|
| 0 | plan/handoff conflict | tasks/plan.md + tasks/todo.md correction; escrow L4 preserved | read diff | done |
| 1 | no gate at ingestion | RED tests test_provenance_ingestion.py (13) | python3 aggregator/test_provenance_ingestion.py | 13 FAIL (unregistered wrote rows: added=1) |
| 2 | gate implementation | provenance registry+expiry, feed_ingest/feed_import/OSM/sqlite_sync/build gates | focused suites | PASS (see below) |
| 3 | tuple-row registry reads | cursor-description row mapping | test_provenance_ingestion.py | PASS 13/13 |
| 4 | full-suite gate | no change | `./scripts/verify.sh --quiet` (twice, final tree) | exit 0; ALL SUITES PASS; aggregator 51 checks; `git diff --check` clean |
