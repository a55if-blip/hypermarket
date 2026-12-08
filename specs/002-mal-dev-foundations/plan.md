# Implementation Plan: Mal-dev Foundations (`002-mal-dev-foundations`)

**Spec:** `specs/002-mal-dev-foundations/spec.md`

## Phase 1 — Exact Minor-Unit Arithmetic, Half-Even Rounding & Atomic Audit (FR-005, FR-005b, FR-006, FR-014)

- **Exact Minor-Unit Ledger & Rounding (`admin-backend` / `zero-wazan-kernel`):** Represent monetary values in integer minor units (laari/cents), enforce exact debit == credit equality (`A3`), and implement shared half-even rounding so values and reversals mirror to the cent (`A4`). **Amended (2026-12-04):** scale constant and unit for A4 confirmed; MVR-only if Section 18 verified. Arithmetic uses **checked operations with `i128` intermediates** (no silent overflow; no float drift).
- **Refined Per-Currency Safeguarding Invariant (`FR-005b`, amended):** For each currency C: `sum(client_liabilities[C]) ≤ custodian_balance[C]`, and `custodian_balance[C] − sum(client_liabilities[C]) == sum(identified_surplus_items[C])`, exactly in minor units; any shortfall is a critical alert, any unexplained surplus an exception requiring classification, neither silently absorbed.
- **Transactional Audit (`admin-backend/src/mutate.rs`, `registry.rs`, `audit.rs`):** Wrap every mutation + entity-tagged `audit::record` inside a single SQLite `Transaction` (transactional outbox) so any audit failure rolls back the mutation (`A9`). **Amended (2026-12-04):** transactional outbox confirmed.
- **Release Completeness:** release completeness is an **invariant, not a policy** (**amended 2026-12-04: confirmed**).

## Phase 2 — Entity Separation, Segregated Subledger & Two-Stage Escrow Release (FR-001, FR-007, FR-008, FR-009, FR-010, FR-011, FR-012)

- **Entity & Account Perimeter:** Add `legal_entity_id` (`mal_dev` vs. `wazan`) across records (`A10`) and separate service-operating accounts from `client_liability_subledger` with schema-level `CHECK` guards blocking operating draws from held balances (`A6`).
- **Two-Stage Release State Machine:** Separate physical `scan_events` (`DELIVERED`) from `escrow_obligations` (`pending_acceptance` -> `accepted` | `disputed` -> `checker_approved` -> `instruction_sent` -> `settled`) (`A7`, `A8`), with immutable reversal-only corrections (`FR-012`) and daily PSP statement reconciliation (`FR-008`).

## Phase 3 — Source Provenance, Stock Tri-State & Cost/Validation Instrumentation (FR-002, FR-003, FR-004, FR-013)

- **Observation & Provenance Registry:** Tag third-party offers/stock as observations (`Unknown | Zero | Available(qty)` — `A1`) and require `lawful_basis` + `retention_days` per source (`A2`).
- **Validation & Opex Metrics:** Gate predictive outputs on held-out validation splits and log cost per 1,000 observations (`FR-013`).
