# Commission-Split Journal Posting (Phase 2 Slice 2) — Design

Date: 2026-12-07 · Repo: ibay-com-mv/admin-backend · Status: approved approach (Option A), building

## Intent

When escrow releases a marketplace sale, the gross amount splits into the seller's
payable and the platform's commission. Both sides must land in the immutable ledger
atomically, with `maldiv.ledger` events that a future consumer can replay.

## Approaches considered

| # | Shape | Trade-off |
|---|-------|-----------|
| **A (chosen)** | Two journals in one `BEGIN IMMEDIATE`, bridged by a `clearing` account | Two journals/events per sale, but keeps the A6 segregation boundary explicit and auditable |
| B | Credit commission to a client-liability payable, sweep later | Same bridge needed later, plus platform money parked in the client bucket |
| C | Single journal, commission as seller deduction only | Platform fee never reaches revenue accounts |

## Decisions (owners' calls)

- **Rate**: `ledger_settings(key TEXT PRIMARY KEY, value INTEGER NOT NULL)` seeded with
  `commission_bps = 500` (5%). Read inside the posting transaction, so it changes without
  a redeploy. Integer basis points; no floats anywhere.
- **Math (i128, checked)**: `fee = round_half_even(gross * bps / 10000)` using the
  existing A4 helper (`round_half_even_ratio`), so commission follows the same
  ties-to-even convention as every other computation in this ledger; `net = gross - fee`.
  MVR minor unit is laari. `bps <= 10000`, `gross > 0`, i64 persistence bounds enforced.
  If `fee == 0` only the client-side journal posts (no empty operating journal);
  if `net == 0` the seller leg is omitted (zero-amount legs are invalid).
- **Scope**: posting helper + HTTP endpoint + tests. No consumer in this slice.

## Posting shape

Given gross `G`, fee `F`, net `N = G − F`:

- J1 (client side, escrow account's legal entity):
  DR escrow (`client_liability`, G) · CR seller payable (`client_liability`, N) ·
  CR commission clearing (`clearing`, F)
- J2 (operating side, same legal entity):
  DR commission clearing (`clearing`, F) · CR commission revenue (`operating`, F)

A6 holds in each journal: J1 has `client_liability + clearing` (allowed), J2 has
`clearing + operating` (allowed). No journal spans `mal_dev` and `wazan`; each journal
is single-entity and single-currency by the existing validator.

## Atomicity

`post_journal` currently opens its own transaction, so it cannot be nested. Refactor:

- `post_journal_in_tx(...)` — assumes an open transaction, does the inserts + audit + event.
- `post_journal(...)` — `in_immediate_transaction(|| post_journal_in_tx(...))` (behavior unchanged).
- `append_commission_split(...)`:
  1. load accounts, validate both journals with the pure validator first;
  2. one `in_immediate_transaction`: post J1, post J2 with `causation_id = J1.journal_id`;
  3. return both journal ids, fee, net.

Journal ids: `jrn_<nanos>` for J1, `jrnc_<nanos>` for J2. Event ids keep the existing
`ledger.journal_posted_<journal_id>` form, so each event is unique.

## HTTP

`POST /api/ledger/commission-splits` (auth + audit like the other ledger routes):

```json
{ "gross_minor": 100000, "escrow_account_id": "escrow_mv",
  "seller_account_id": "seller_payable_1", "clearing_account_id": "commission_clearing_mv",
  "revenue_account_id": "commission_revenue_mv" }
```

Response: `{ ok, gross_minor, fee_minor, net_minor, client_journal_id, operating_journal_id }`.

## Validation / errors

- Unknown account, class or entity mismatch, non-positive gross, bps out of range,
  currency mismatch → `AppError::BadRequest` via the existing `LedgerError` mapping.
- Required classes: escrow and seller → `client_liability`; clearing → `clearing`;
  revenue → `operating` + kind `revenue`. Enforced before any write.

## Tests

- Pure: fee rounding (floor), remainder to seller, bps 0/10000, overflow guard, huge gross.
- Integration (`tests/commission_split.rs`): happy path posts both journals + two events
  with J2 `causation_id = J1`; fee = 0 path posts one journal; wrong class rejected with
  no rows written; unbalanced or unknown account rejected; reversal of either journal
  posts the mirror; a second split is independent.

## Non-goals

- No `maldiv.ledger` consumer (next slice).
- No UI changes.
- No changes to the A6 triggers or `events::emit_in_tx`.
