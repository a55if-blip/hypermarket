# Canonical listing contract — short design (2026-12-08)

## Intent
Priority 3 of the approved hypermarket build order: one consistent listing
shape for goods and services so buyer search/comparison (Priority 4) builds on
a single contract instead of two divergent row shapes. Spec basis:
`specs/006-unified-buyer-seller-hub/spec.md` FR-010/FR-011.

## Approaches considered
- **A. Merge into one physical `listings` table** (migrate offers +
  service_offerings, dual-write/backfill). Rejected for this milestone:
  destructive-migration risk against existing FKs/snapshots/history, and it
  buys nothing the read contract doesn't.
- **B. Read-model contract over existing tables (picked).** `aggregator/listings.py`
  exposes a frozen `CanonicalListing` + `list_listings()`/`get_listings()` over
  a SQL `UNION ALL` of `offers` and `service_offerings`; the same SQL is
  published as the `canonical_listings` view in `schema.sql` for other
  consumers. Non-destructive, preserves all history, gate from Priority 2
  unchanged (ingestion still provenance-gated; this reads already-ingested rows).
- **C. Leave two shapes, document mapping only.** Rejected: no executable
  contract for Priority 4 to build/test against.

## Contract
`CanonicalListing`: `listing_id` (`good:<offer_id>` / `service:<offering_id>`,
globally unique), `kind`, `title`, `price_mvr`, `price_status`
(`listed`/`not_listed`), `seller_name`, `seller_status`, `island`, `atoll`,
`url`, `source`, `observed_at`, `condition`, `scope`, `subject_id`,
`subject_name`, `brand`, and `extras` (kind-specific: product/location for
goods; provider/typical-rate/contacts for services).

Rules: unknowns stay explicit (`None` price with `not_listed`; `None` island;
seller status `not_stated`) — never fabricated (FR-011). Service island falls
back offering → provider. Ordering: listed-price first, price asc,
`observed_at` desc, id asc. `max_mvr` excludes only *listed* prices above the
cap; `not_listed` rows are unknown-price, not over-budget, so they remain.

## Non-goals
No schema merge/backfill, no change to `store.unified_search` semantics, no
UI/search endpoint changes (Priority 4), no ingestion changes.

## Verify
`python3 aggregator/test_listings.py`; `./scripts/verify.sh --quiet`.
