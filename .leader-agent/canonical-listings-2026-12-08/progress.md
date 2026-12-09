# Leader-agent ledger — canonical listing contract (2026-12-08)

Design: docs/superpowers/specs/2026-12-08-canonical-listing-contract-design.md
Approach B (read-model UNION + view); physical table merge rejected (migration risk).

| iteration | gap | change | command | result |
|---|---|---|---|---|
| 0 | no goods/services contract | design doc + tasks/todo Milestone C | read specs/006, BUILD.md | done |
| 1 | no contract code | RED test_listings.py (10) | python3 aggregator/test_listings.py | FAIL ModuleNotFoundError: listings |
| 2 | contract | aggregator/listings.py + canonical_listings view in schema.sql | python3 aggregator/test_listings.py | PASS 10/10 |
| 3 | full-suite gate | no code change | `./scripts/verify.sh --quiet` | exit 0; ALL SUITES PASS; aggregator 61 checks |
