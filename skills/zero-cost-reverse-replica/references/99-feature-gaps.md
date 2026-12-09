# 99-feature gap map — what REA, rae and Replica do not do

Project topology (BUILD.md kernel): **33 Defined** (manifest structure) ·
**33 Undefined** (judgment the tools do not carry) · **11 Coherence**
(bridges) · **22 Silent Void** (deliberately unbuilt). Names below are the
project's feature labels from the Asma ul-Husna canon (Ar-Rahman … As-Sabur,
Tirmidhi enumeration); they label engineering virtues, nothing more.

## Present in the tools (Defined, partially)

REA evidence digests, rae HAR→client + per-run cost fields, Replica guidance
components/starters. Presence is partial: each covers its slice only.

## Missing in all three — the rebuild list

| # | Feature (label) | Missing capability | This skill's rebuild |
| --- | --- | --- | --- |
| 38 | Al-Hafiz — Preserver | Evidence kept without leaking secrets (rae HARs carry cookies/tokens raw) | `scripts/redact_har.py` + hash/counts-only evidence; git-ignored raw captures |
| 40 | Al-Hasib — Reckoner | Cost enforced, not just reported | Route table requires $0 proof in run output; non-zero `total_cost_usd` = stop |
| 57 | Al-Muhsi — Accounter | Gate ledger accounting (which gate, what evidence, what's awaited) | `gate-evidence-template.md` bound to the readiness ledger |
| 52 | Al-Wakil — Trustee | Secret custody discipline | Env/secret-manager only; captured credentials expire and are never pasted, committed, or used from a HAR |
| 50 | Ash-Shahid — Witness | Provenance chain per claim | Every claim cites Evidence id, redacted-HAR hash, or dated doc URL; unknowns listed |
| 43 | Ar-Raqib — Watchful | Post-capture watching: reconciliation, DLQ, drift re-checks | Bundle requires a watch/reconcile note per payment-ish gate |
| 59 | Al-Mu'id — Restorer | Replay without re-doing the expensive step | rae `engineer` on saved HAR; REA retained Evidence; prototype rebuild from guidance |
| 90 | Al-Mani' — Preventer | Fail-closed defaults | No token/creds/sandbox → endpoint stays mock; operator endpoints 401 (see GO_LIVE.md) |
| 29–30 | Al-Hakam / Al-Adl — Judge, Just | Approval cannot be self-issued; counterparties treated fairly | Gates stay PENDING-external; public/sandbox-only capture, ToS respected, no production-session capture, no harvesting others' data (BUILD.md boundary) |
| 99 | As-Sabur — Most Patient | Blocked stays blocked without fabrication | Unknown fees/rates/approvals written as unknowns, never invented |

## Coherence bridges (the 11 that join the slices)

Al-Jami' (Gatherer) — one bundle joins REA + rae + Replica + official docs
per gate. An-Nur (Light) — fact / inference / unknown kept visibly separate.
Al-Hadi + Ar-Rashid (Guide) — the route-first table. Al-Khabir (All-Aware) —
cost, coverage limits and exclusions read before concluding absence.
Al-Basir (All-Seeing) — completeness fields (`completeness.excluded`, HAR
entry counts) checked before "not present" claims. Al-Hakim (All-Wise) —
smallest tool that answers the question. As-Salam (Peace) — captures that
need no login use no login. Al-Mu'min (Security) — fail-closed auth on
anything the bundle touches. Al-Wadud/Al-Karim — counterparties and pilot
sellers get honest status, including "not yet".

## Silent void discipline (22)

Leave unbuilt on purpose: bank credentials we do not hold, fees/rates not
quoted, approvals not granted, selector/business logic beyond evidence,
and any surface the counterparty has not offered. A void entry in the
bundle ("unknown — awaited") is a correct output, not a failure.
