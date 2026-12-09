# Islamic commerce policy pack (for Shariah review)

> This pack prepares Hypermarket's model for review by a qualified
> Shariah adviser and, where MIB services are used, MIB's Shariah
> governance. MIB's published terms place *MIB's* services under the
> Shariah principles determined by its Shariah Committee — that does
> not by itself certify Hypermarket's contracts or commissions. Written
> adviser review is **pending**; no Shariah compliance is claimed.

## Principles encoded in the design (for adviser confirmation)

- Transparent, disclosed seller commission (basis points, invoiced
  separately — `payments/ledger.py`); no hidden charges in the buyer
  total (price + delivery + tax shown before payment).
- Clear agency vs principal roles: seller is merchant of record and
  contracting party for the goods/services; Hypermarket provides
  catalogue/order/payment-orchestration technology.
- No interest-bearing customer balances held by Hypermarket (it holds
  no customer funds at all in the seller-direct model).
- No speculative/gambling-like payment mechanics; no deceptive pricing.
- Accurate goods/service descriptions; seller identity/contact shown.
- Clear delivery, cancellation, refund and dispute obligations
  (bank-approved refund policy where MIB requires it).

## Review checklist for the adviser

- [ ] Seller agreement (agency/principal analysis, commission, fees).
- [ ] Buyer terms (contract formation, delivery, cancellation/refunds).
- [ ] Restricted-category screening list (no prohibited goods/services).
- [ ] Payment mechanics (hosted checkout, tokenization, recurring —
  if ever enabled — instalments/financing only via separately approved
  structures; none offered at launch).
- [ ] Marketing claims (no "escrow", "buyer protection", or Shariah
  certification claims until approved in writing).
- [ ] Dispute/chargeback handling fairness and evidence records.

## Pass condition

Written Shariah review of contracts, commission structure, product
restrictions and payment presentation. **Open — adviser not yet engaged
through this engineering work.**
