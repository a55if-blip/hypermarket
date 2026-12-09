# Seller KYB & customer due diligence workflow

## Marketplace seller KYB (`payments/kyb.py`)

States: `draft → submitted → approved` (or `rejected`/`suspended`).
Evidence required before approval: business registration, beneficial
owners, bank-account verification, merchant-account approval. A seller
`can_trade()` only when approved **and** linked to a bank-approved
merchant account **and** evidence-complete. Decisions record a named
actor; suspension requires a reason. This workflow is a marketplace
control — it is not bank merchant onboarding and not regulated eKYC.

## Responsibility allocation (confirm in writing with bank/PSP)

| Control | Hypermarket | Bank / licensed PSP |
|---|---|---|
| Business registration & ownership pre-checks | collects references, risk-flags | merchant KYB decision |
| Beneficial owner / signatory verification | records declarations | verifies per its CDD duties |
| Bank-account verification | confirms account title matches seller | account confirmation |
| Sanctions / PEP screening | marketplace-layer screening where allocated; escalate hits | screening per regulated duties |
| Buyer CDD (2026/R-95 eCDD etc.) | risk-based, as allocated by counsel memo | per payment-service duties |
| Ongoing monitoring / periodic review | listing + behaviour signals, re-verify on change | transaction monitoring |
| SAR/escalation | escalate suspicious activity to the regulated party/authorities as counsel directs | regulated reporting |

## Data minimisation

Do not store identity documents, card numbers, CVVs, or banking
passwords in the marketplace DB. Store verification *outcomes*,
references, and evidence pointers only. Retention per the registry
retention rules and counsel-confirmed schedule.

## Restricted accounts & escalation

Non-approved/suspended sellers cannot check out (`can_trade()` false).
Compliance cases (`compliance_cases` table) track KYB reviews, sanctions
hits, PEP reviews, suspicious activity, disputes and chargebacks with
owner + status until closed.
