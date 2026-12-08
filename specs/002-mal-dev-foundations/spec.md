# Feature Specification: Mal-dev Foundations (Verification & Licensed-Escrow Orchestration)

**Feature Branch**: `002-mal-dev-foundations`
**Created**: 2026-12-04
**Status**: Redrafted — Ready for Phase 1 Implementation
**Root**: `/Users/asifm/Documents/Craft Anything/ibay-com-mv`

## Scope & Business Model

Mal-dev is an **asset-light verification, matching, and data-orchestration platform** for domestic Maldives commerce—not a goods importer or distributor. It never takes title to physical inventory and never holds client funds autonomously:

1. **Separate Entities:** **Mal-dev** (marketplace, matching, verification, service revenue) and **Wazan** (data/telemetry engine) are separate legal entities with distinct boundaries and no circular intercompany billing.
2. **Funding & Books:** Funded by standalone operating capital and service/commission revenue in **MVR** (functional books-of-account). Operating costs are never funded from held client balances.
3. **Licensed-Escrow Orchestration:** A licensed bank escrow or authorised Payment Service Provider (PSP) holds segregated client funds; Mal-dev maintains a mirrored client-liability subledger and issues maker-checker release instructions only after verified physical + buyer-acceptance conditions are met.

## What Already Exists (Do Not Re-Specify)

- Custody scans with `client_event_id` idempotency (`admin-backend`, `tracking/tracking.db`)
- Godown and shipping-line registry behind `x-api-key` (`admin-backend/src/registry.rs`)
- ABC-XYZ classification with S1/S2 escalation (`demand-planning/`, `logistics-exceptions/`)
- `price_status = 'not_listed'` preserved as `null` (`aggregator/aggregator.db`)
- File-sink Kafka topic routing (`zero-wazan-kernel/unified_kafka_router.py`)

## Functional Requirements

| ID | Requirement | Rationale |
|---|---|---|
| **FR-001** | Every record carries a **legal-entity identifier** (`mal_dev`, `wazan`, etc.), distinct from tenant ID | Enforces Mal-dev vs. Wazan separation and prevents circularity |
| **FR-002** | Third-party prices, stock, and landed-cost estimates are tagged as **observations / service outputs**, never own inventory or own payables | Mal-dev does not take title to goods or act as importer of record |
| **FR-003** | Every external data source records **lawful basis, permitted access, and retention window** | Rights-cleared provenance is required before licensing or commercializing data |
| **FR-004** | Unknown stock and zero stock are **distinct states** (`unknown`, `zero`, `available`); neither coerces to available | Unknown third-party stock is not available supply |
| **FR-005** | Client-liability subledger and service journals use **exact integer minor-unit / decimal arithmetic** (`sum(liabilities) == segregated_provider_balance`); no tolerance band | Safeguarding invariant for licensed-escrow orchestration |
| **FR-005b** | **Refined per-currency safeguarding invariant (amended 2026-12-04):** for each currency C, `sum(client_liabilities[C]) ≤ custodian_balance[C]`, and `custodian_balance[C] − sum(client_liabilities[C]) == sum(identified_surplus_items[C])`, exactly in minor units; any shortfall is a **critical alert**, any **unexplained surplus** is an exception requiring classification, and neither is silently absorbed | Amendment refinement of the equality-only reading of FR-005 for collateralised ledgers that may hold buffers, accrued interest, or funds pending settlement |
| **FR-006** | **Rounding policy (half-even) is declared explicitly** and applied identically to a value and its reversal; scale constant and unit for A4 **confirmed**, MVR-only if Section 18 verified | Prevents Rust `f64::round` vs. JS `Math.round` cent drift on refunds/credit notes; regulatory verification pending |
| **FR-007** | Functional currency (**MVR**) and settlement/provider currency are recorded separately per ledger line | Clean service-business chart of accounts (deferred revenue, data/platform opex) |
| **FR-008** | **Daily provider reconciliation** comparing internal client-liability subledger against licensed custodian/PSP statements | Detects any drift between mirrored subledger and segregated bank/PSP balance |
| **FR-009** | **No autonomous custody & zero float commingling:** operating expenses cannot draw from held client balances; client-money entries are rejected from operating accounts at schema level | Preserves client-money segregation and prevents misappropriation |
| **FR-010** | **Two-stage release state machine:** physical `DELIVERED` scan is linked to, but distinct from, buyer acceptance / dispute-window / timeout / adjudication state | Physical delivery scan alone does not prove mutual satisfaction |
| **FR-011** | **Maker-checker approval** required for any release or refund instruction sent to the licensed custodian/PSP | No single actor or automated job moves funds unilaterally |
| **FR-012** | Posted journals and escrow instructions are immutable and corrected only by **reversal entry** | Audit integrity |
| **FR-013** | **Model & cost discipline:** no predictive claim without held-out out-of-sample validation; instrument opex per 1,000 observations | Replaces unverified `$0` opex and small-sample claims with measured metrics |
| **FR-014** | Audit events are append-only and entity-tagged; a mutation without a committed audit record is a **failed transaction** | Atomic mutation + audit guarantee (amended: audit write is the **transactional outbox** — failure rolls back the mutation) |

## Amendments (2026-12-04)

| Amendment | Status |
|---|---|
| Scale constant and unit for A4 | Confirmed; MVR-only if Section 18 verified |
| Per-currency invariant (FR-005 → FR-005b) | **Refined to ≤ plus explained surplus** |
| Audit bridge — transactional outbox | Confirmed |
| Checked arithmetic, i128 intermediates | Confirmed |
| Release completeness (invariant, not policy) | Confirmed |

Finance owner remains unnamed; apportionment policy and chart of accounts stay blocked; the arithmetic library does not.

## Enumerated Acceptance Scenarios

| ID | Scenario | Expected |
|---|---|---|
| **A1** | Query third-party stock with no observation | Returns `unknown`, not `0` and not `available` |
| **A2** | Ingest data without recorded source rights / retention | Rejected at ingestion gate |
| **A3** | Post journal where debits != credits | Rejected, exact minor-unit equality |
| **A4** | Post `-0.125` then its reversal | Reversal mirrors original to the exact laari/cent |
| **A5** | Replay custody scan with same `client_event_id` | One event, idempotent |
| **A6** | Attempt to fund operating expense from client-liability account | Rejected at schema level |
| **A7** | Physical `DELIVERED` scan arrives without buyer acceptance or window expiry | Escrow release remains `pending_acceptance`, not `released` |
| **A8** | Single-actor release instruction without checker approval | Rejected (`maker_checker_required`) |
| **A9** | Commit mutation when audit insert fails | Entire transaction rolls back (`failed`) |
| **A10** | Cross-entity query (`mal_dev` vs. `wazan`) without authorization | Empty result, not partial |

## Pre-Live Regulatory & Provider Gates

- **Named Licensed Custodian / PSP:** Must be contracted and verified before any live fund orchestration (verification-only mode can launch independently prior to PSP onboarding).
- **Maldives-Qualified Legal Review:** Confirm MMA authorisation, AML/KYC, sanctions screening, dormant-balance rules, and trust segregation before enabling Gate E.
