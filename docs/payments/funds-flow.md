# Funds-flow design — seller-direct settlement (proposed)

> Subject to each bank's written approval of the exact structure and to
> the MMA classification in `regulatory-classification.md`. Nothing here
> authorises pooled balances, wallets, escrow, or automatic seller
> payouts.

## Model A (recommended initial): each seller is its own merchant

```mermaid
flowchart LR
  B[Buyer] -->|card payment at bank-hosted checkout| G{BML Gateway<br/>or MIB Global Pay}
  G -->|settlement to seller's bank account| S[Seller merchant account]
  B -.->|order details, no funds| H[Hypermarket<br/>catalogue · orders · KYB checks]
  H -->|commission invoice| S
  S -->|commission fee paid| H
  G -->|signed callback / settlement report| H
```

- Buyer pays the **seller's** approved merchant account (BML or MIB).
  Hypermarket never receives, holds, or distributes the sale proceeds.
- Hypermarket's commission is invoiced to the seller separately (its own
  revenue), booked by `payments/ledger.py` (receivable/revenue only).
- One marketplace order therefore has exactly one seller and one
  merchant account — enforced by `state_machine.assert_single_merchant_order`.
- Multi-seller carts are split into per-seller orders/payments, or used
  only under a bank/PSP arrangement that expressly permits aggregation.

## Model B (scalable alternative): licensed PSP marketplace settlement

A PSP licensed for that activity contractually supports aggregation and
seller settlement (safeguarding, settlement timelines, reporting per its
licence). Hypermarket integrates via the provider adapter
(`payments/provider.py`) — the order/payment core does not change.
Requires the PSP's written marketplace terms; still subject to MMA
classification.

## Model C (prohibited without clearance): pooled collection by Hypermarket

Hypermarket collects all sellers' proceeds into its own account and
distributes them. **Do not implement** without specific legal/regulatory
clearance. MIB Global Pay's published merchant terms prohibit processing
on behalf of another merchant / allowing another party to use its
merchant services, and require prior bank authorisation for the cart and
refund policy — verify the current terms version at onboarding
(mib.com.mv merchant downloads) rather than relying on this summary.

## Invariants the code enforces today

- `PAID` is reachable only via an authenticated provider callback event
  (`state_machine.py`), never a redirect/client assertion.
- Payment/refund records carry unique external ids + idempotency keys
  (`migrations/postgres/payments_schema.sql`).
- Commission journals balance and never mix client-liability with
  operating accounts (`payments/ledger.py`).
- Every payment reconciles to a settlement line or lands in an
  exception queue (`payments/reconcile.py`).
