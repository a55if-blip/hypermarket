# Bank onboarding pack — document checklist

One company pack, adapted per institution. Status = assembly target for
the operator; this engineering work neither submits nor fabricates any
document. BML: Business Portal merchant application. MIB: application
form + board resolution (BR format) to a branch/distribution centre.

| Document | Purpose | BML | MIB |
|---|---|---|---|
| Company registration + constitutional docs | legal entity verification | required | required |
| Board resolution | merchant-service authorisation | as prescribed | BR format required |
| Shareholder / beneficial-owner details | ownership & KYB | required | required |
| Directors + authorised signatories | governance | required | required |
| Business plan + revenue model | marketplace operations | required | required |
| Website, categories, sample catalogue | merchant/cart review | required | required (cart approval) |
| Funds-flow & settlement diagrams | who receives customer money | required | required |
| Refund + cancellation + dispute policy | customer protection (bank-approved) | required | required (approved) |
| Security & technical architecture | card-data protection (hosted checkout, no PAN storage) | required | required |
| Expected volumes/values | risk assessment | required | required |
| Seller onboarding/monitoring policy | third-party merchant controls | required | required |
| Shariah review documents | Islamic commerce suitability | n/a | adviser review |
| MMA classification memo (counsel) | licensing determination | as applicable | as applicable |

Pack sources (this repo): `regulatory-classification.md`,
`funds-flow.md`, `bank-integration-spec.md`, `kyb-and-compliance.md`,
`islamic-commerce-policy.md`, `migrations/postgres/README.md`.
