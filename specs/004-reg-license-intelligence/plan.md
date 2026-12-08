# Implementation Plan: Maldives Regulatory & License Intelligence (`004-reg-license-intelligence`)

**Spec:** `specs/004-reg-license-intelligence/spec.md`  
**Status:** Draft plan  
**Scope:** Research/evidence workflow + compliance checklist artifacts (no product-code changes required by this plan)

## Goal

Produce a verified regulatory evidence base and license-readiness checklist for Mal-dev/Wazan, clearly separating binding obligations from unverified claims, and routing ambiguities to Maldives-qualified legal counsel before any regulated launch decision.

## Non-Negotiable Constraints

- **No unverified citation becomes a build requirement** (FR-004, SC-004). Official gazette/regulator text or counsel confirmation required for "verified".
- **Verification-only mode is the conservative default** until counsel confirms live client-fund/e-money/PSP orchestration scope.
- **No legal advice / no evasion guidance**. Ambiguities/gaps are recorded for counsel review with conservative defaults (FR-009).
- **Data minimization**: public comments/reviews stored as redacted summaries; no unnecessary personal data (FR-007, SC-005).
- **Source terms respected**: collect only from permitted/public sources; record lawful basis and retention (aligns with FR-003/FR-010 of 002 foundations).

## Phase 1 — Source Register & Law-Status Baseline (P1, FR-001..FR-004)

**Deliverable:** `specs/004-reg-license-intelligence/register/regulatory-register.md` + `register/sources.md`

- Build authority source list: MMA, MIRA, Ministry of Economic Development & Trade, Maldives Customs Service, data-protection/privacy authority (and official gazette where applicable).
- For each relevant instrument/claim capture: authority, instrument name/number, topic, status (`enacted/effective/not_yet_effective/proposed/guidance/public_comment/unverified`), effective date, applicability, source citation, verification status, reviewer note.
- Mark every web/media summary as `unverified` until matched to official text/counsel confirmation.
- Flag conflicts (dates/amounts/thresholds) as open items; prefer official source.

**Verification (Phase 1):**
- 100% rows have source citation + status + verification state (SC-001).
- Zero rows marked binding without verified/counsel-confirmed status (SC-004).
- Spot-check: at least MMA payment services, MIRA tax, business registration, customs import, data handling/storage.

## Phase 2 — License Readiness Checklist by Launch Mode (P2, FR-005, FR-006, FR-010, FR-011)

**Deliverable:** `specs/004-reg-license-intelligence/checklists/license-readiness-verification-only.md` + `checklists/license-readiness-licensed-escrow.md`

- Define two modes: `verification_only` (no client funds held, no e-money issued) and `licensed_escrow_orchestration` (live client funds via licensed custodian/PSP).
- For each obligation: evidence required, justification prompt, owner, due date, status, blocker, activation gate.
- Map to existing controls: entity separation (Mal-dev/Wazan), MVR minor-unit ledger, audit trail, custody scans, data provenance, no client-fund commingling (FR-010).
- Include explicit gate: "MMA/PSP licensing applicability confirmed by Maldives-qualified counsel" before live fund orchestration.

**Verification (Phase 2):**
- Checklist can be produced for selected mode in one review session (SC-002).
- Every "required now" vs "required on activation" item is labeled (FR-006).
- Pre-live gates from 002 foundations included (named licensed custodian/PSP, counsel review).

## Phase 3 — Public Signals & Ambiguity/Counsel Register (P3, FR-007, FR-008, FR-009)

**Deliverable:** `specs/004-reg-license-intelligence/register/public-signals.md` + `register/counsel-ambiguities.md`

- Capture public reviews/comments/news as sentiment signals: source, date, redacted summary, theme, confidence, relevance. No unnecessary personal data.
- Record ambiguities/gaps: question, impacted decision, conservative default, required evidence, risk, resolution status.
- Required counsel questions (minimum):
  - Does Mal-dev's verification/matching/release-instruction orchestration constitute a regulated payment service requiring MMA authorization?
  - Which MMA/PSP/custodian obligations apply in verification-only mode vs live escrow orchestration?
  - Confirm effective dates and thresholds for any cited MMA/MIRA instrument before use as build requirements.
  - Data protection/storage obligations for customer/transaction/audit data and public-comment handling.
  - Customs/importer-of-record obligations if model ever touches goods (should remain out of scope).
- Conservative default for unresolved scope questions: **verification-only, no client funds, no e-money issuance**.

**Verification (Phase 3):**
- 100% ambiguities labeled counsel-review with conservative default (SC-003).
- Public-signal records redacted/reviewable by theme (SC-005).
- No item provides evasion guidance; all gaps routed to counsel (FR-009).

## Phase 4 — Consolidated Compliance Pack & Decision Log (FR-011)

**Deliverable:** `specs/004-reg-license-intelligence/checklists/compliance-pack.md` + `register/decision-log.md`

- Exportable checklist: gaps, owners, target dates, ready/not-ready per launch mode.
- Decision log: decision, date, evidence, verifier/counsel, next review date.
- Explicit "stop/go" gates:
  - **Go (verification-only):** business registration/tax/data/terms controls evidenced; no client-fund handling.
  - **Go (live orchestration):** counsel-confirmed licensing path + named licensed custodian/PSP + segregation/reconciliation/audit controls evidenced + regulator submissions complete.
  - **Stop:** any unverified binding claim, unresolved licensing-scope ambiguity, or missing counsel sign-off.

## Execution Order (smallest safe slices)

1. Create register templates (Phase 1) — no external claims marked verified.
2. Populate official-source baseline for MMA/MIRA/Economic Ministry/Customs/data rules (Phase 1).
3. Draft mode-based checklists (Phase 2) using only verified/flagged records.
4. Add public-signal and counsel-ambiguity registers (Phase 3).
5. Produce consolidated compliance pack and decision log (Phase 4).

## Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Unverified thresholds/dates become "requirements" | `unverified` status + FR-004 gate + counsel confirmation |
| Licensing scope misread (orchestration vs PSP) | Conservative default; counsel question; verification-only launch path |
| Public-source personal data leakage | Redaction/minimum-data rule; retention limit |
| Stale/changed sources | last-reviewed/capture status; re-review cadence |
| Conflicting sources | Official gazette/regulator precedence; conflict logged |

## Definition of Done

- Register, checklists, public-signal register, ambiguity register, and compliance pack exist in `specs/004-reg-license-intelligence/`.
- SC-001..SC-005 satisfied.
- All counsel-gated items explicitly marked; no legal advice or evasion guidance present.
