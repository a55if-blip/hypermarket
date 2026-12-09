# BML / MIB integration specification (pre-onboarding)

> Boundary: no bank API is invented, scraped, or reverse-engineered in
> this repository. Adapters are built only from documentation and test
> environments supplied by each institution after merchant approval.
> Facts below are from the banks' public pages fetched 2026-12-09
> (browser automation was unavailable — see readiness evidence) and must
> be re-verified against current terms at onboarding.

## Bank of Maldives (BML)

- Public surface: Business Portal merchant-services application (submit/
  approve applications online), Payment Gateway for online stores,
  Merchant Portal & mPOS (bankofmaldives.com.mv/business-and-sme/ways-to-bank/business-portal;
  merchant gateway pages linked from business banking).
- Adapter binding (after approval): `BmlPaymentProvider(PaymentProvider)`
  consuming BML-supplied gateway docs + test credentials. Hosted
  checkout preferred (no card data touches Hypermarket).
- Questions for BML (in writing): marketplace + per-seller merchant
  model acceptance; multi-seller cart handling; fees/settlement timing;
  refund + chargeback APIs/reports; callback signing scheme; settlement
  file format; test environment + certification process.

## Maldives Islamic Bank (MIB) — Global Pay

- Public surface: MIB Global Pay accepts MVR and USD payments from
  international card schemes, with tokenization and Verified by
  Visa / Mastercard SecureCode (3-D Secure) per mib.com.mv/e-banking/online-payment-gateway.
- Application: completed application form + board resolution (BR) to a
  branch/distribution centre (help.mib.com.mv KB). Merchant T&Cs are
  published on mib.com.mv (downloads) — read the current version.
- Hard constraints from the published terms (verify current version):
  no processing on behalf of another merchant / no third-party use of
  merchant services; prior bank authorisation for the shopping cart;
  bank-approved refund policy; Shariah principles per MIB's Shariah
  Committee govern MIB's services.
- Adapter binding (after approval): `MibGlobalPayProvider(PaymentProvider)`
  implementing MIB-supplied integration method (hosted/redirect/API as
  documented), tokenization if offered, 3DS per scheme rules.
- Questions for MIB (in writing): seller-direct marketplace acceptance;
  cart/website approval steps; refund policy approval; fees (published
  package rates exist — confirm applicable package); settlement +
  reconciliation reports; callback signing; test credentials.

## Common adapter contract

`payments/provider.py` — `create_payment`, `get_payment_status`,
`verify_callback` (signature scheme exactly as documented by the bank),
`refund_payment`, `get_settlement_report`, `reconcile`. Order lifecycle
(`payments/state_machine.py`) is provider-independent. A provider may
not mark an order paid except through a verified callback.

## Staging gate (Build 9)

Test merchant accounts + credentials per bank; hosted-checkout success/
failure; signed callbacks; duplicate-callback replay; refunds;
chargebacks; settlement file import; reconciliation; interruption tests.
Pass = the bank/provider confirms its integration testing and merchant
onboarding requirements are satisfied. **Blocked on bank approval.**
