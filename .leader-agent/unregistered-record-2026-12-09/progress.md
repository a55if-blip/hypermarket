# Brief
- Objective: close unregistered-record persistence bypass (P0 security).
- Deliverable: RED test proving fabricated approved SourceRecord cannot write via store; registry-authoritative denial_reason/require_ingestible; audited legacy path (register_approved_source/ensure_approved_source) preserved; full verify + independent security review.
- Non-goals: durable storage/Cloud SQL migration, deploy, commit/push to main, touching unrelated dirty tree (BUILD.md, admin-backend, motion-audit).
- Branch: rust-flash-organism @ cb35609 (main 7fdf4e3 untouched).
- Acceptance: scripts/verify.sh --quiet exit 0; security-reviewer PASS.

| iteration | gap | change | command | result |
|---|---|---|---|---|
| 0 | audit | denial_reason falls back to caller record when no DB row (provenance.py:500); require_ingestible returns it (:526-527); store._require_source delegates (:80) | grep/read | confirmed |
