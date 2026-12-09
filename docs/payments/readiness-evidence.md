# Production-readiness evidence — payments & durable storage

Honest gate accounting as of 2026-12-09 (engineering sprint). This file
is the evidence index; it certifies nothing about external approvals.

| Gate | Needed before | Engineering evidence (this repo) | External dependency |
|---|---|---|---|
| Security review (Phase 0) | release candidate | unregistered-record fix + 3 P0 tests, verify.sh green; **independent review still pending** | reviewer verdict |
| Durable database | production data | PG schema (base + payments), migration utility proven on real local PG (idempotent dump ×2, reconciliation, ledger/escrow guards) | staging provisioning + restore rehearsal (operator approval) |
| Regulatory classification | production payments | `regulatory-classification.md`, role allocation | Maldivian counsel memo + MMA/bank confirmation |
| Banking approval | real card payments | adapter interface + mock providers + signed-callback tests; BML/MIB specs from public pages | BML/MIB merchant approval + test credentials + docs |
| Shariah review | MIB-based launch claims | `islamic-commerce-policy.md` checklist | qualified adviser written review |
| End-to-end pilot | public launch | state machine, KYB gating, reconciliation tests (mock) | staging bank integrations + pilot sellers |

## Browser evidence note

gstack-browse: Aside is not installed on this Mac (Darwin) and the
headless fallback's Chromium is not downloaded (`npx playwright install`
required — not run without approval). Bank facts above therefore come
from direct fetches of official public pages (mib.com.mv Global Pay,
bankofmaldives.com.mv Business Portal) on 2026-12-09, **not** from a
browser session. Re-verify against current terms at onboarding.

## Skills note

`/find-skills` search ("payment integration") returned only generic or
non-Maldives PSP skills (WeChat Pay, Alipay, generic Stripe-style,
≤3.3K installs) — none covers BML/MIB/MMA. None installed; generic
idempotency/webhook patterns were applied directly. `/reverse-api-engineer`
(0.17.0 installed) was deliberately **not** run against bank sites: no
credentials/docs, and bank adapters must follow bank-supplied
documentation, not captured private traffic.

## Domain (.mv) — indicative only

Authoritative .mv WHOIS was unreachable from this environment (IANA
returns only the TLD record). DNS A-record check 2026-12-09:
`ibay.com.mv` resolves (in use); `ibay.mv`, `hypermarket.mv`,
`gohypermarket.mv`, `maldiveshypermarket.mv`, `hypermarket.com.mv`,
`shopibay.mv`, `ibaymaldives.mv` have no A record. **No A record ≠
available** — confirm registration availability/price with the .mv
registry (Dhiraagu) before claiming or purchasing any name.

## Go-live definition (unchanged)

A real customer can discover a genuine listing, compare trustworthy
offers, contact a real seller, order, complete an **approved** payment
flow, receive fulfilment/tracking, and get support for cancellation/
refund/dispute — while the operator can recover, reconcile, investigate
events, and control seller/source access. Not yet met; the external
approvals above are the critical path.
