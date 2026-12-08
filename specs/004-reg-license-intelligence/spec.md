# Feature Specification: Maldives Regulatory & License Intelligence

**Feature Branch**: `004-reg-license-intelligence`  
**Created**: 2026-12-04  
**Status**: Draft  
**Input**: User description: "Research Maldives websites (including public reviews/comments) for MMA, MIRA, Economic Ministry, Customs, and data collection/storage rules; correlate with our business model; identify gaps/factors to align for licensing; determine what is enacted vs effective vs requires justification for licensing; produce a compliance checklist for wallets and maintenance obligations. Context: Mal-dev is verification/licensed-escrow orchestration (MVR, verification-only before PSP onboarding); Wazan is separate data/telemetry entity; no unverified regulatory citation may become a build requirement; legal review by Maldives-qualified counsel required before live fund orchestration."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Regulatory Source Register & Law-Status Tracking (Priority: P1)

As a founder/operator, I can see a structured register of official Maldives regulatory sources and the current status of relevant rules (enacted, effective, proposed, guidance) so that I know which obligations are binding now, which are upcoming, and which claims remain unverified.

**Why this priority**: Licensing and build decisions depend on distinguishing binding law from drafts, commentary, or unverified summaries. A wrong "effective" date or invented requirement can create compliance and financial risk.

**Independent Test**: Can be fully tested by reviewing the register for a single domain (e.g., payment services/e-money) and confirming each entry has source, status, effective date (or "unknown"), and verification note.

**Acceptance Scenarios**:

1. **Given** a regulatory topic (MMA payment services, MIRA tax, Economic Ministry business registration, Customs, data protection/storage), **When** the register is reviewed, **Then** each record shows issuing authority, instrument name/number, status (enacted/effective/proposed/guidance/unknown), effective date or "not verified", source location, and last-reviewed date.
2. **Given** a public claim or summary without a gazetted/official source, **When** it is added to the register, **Then** it is marked "unverified" and cannot be labeled as a binding build requirement.
3. **Given** an instrument with an effective date, **When** the effective date is in the future or unknown, **Then** the register shows it as "not yet effective" or "effective date unverified" and flags the operational impact.

---

### User Story 2 - License Readiness & Evidence Checklist (Priority: P2)

As a founder/operator, I can generate a license-readiness checklist that maps each licensing/registration obligation to required evidence, responsible owner, due date, and verification status so that I can prepare a complete application package and know what must be justified to the regulator.

**Why this priority**: Once binding rules are identified, the business needs a concrete path to lawful launch. Missing evidence or unclear justification causes delays and rejection.

**Independent Test**: Can be fully tested by selecting "verification-only launch" or "licensed-escrow orchestration" scope and confirming the checklist outputs only scope-relevant obligations with evidence fields and owner/status.

**Acceptance Scenarios**:

1. **Given** the business operates in verification-only mode (no client funds held, no e-money issued), **When** the checklist is generated, **Then** it includes business registration/economic-ministry, tax registration, data-handling, customs (if applicable), and consumer/terms obligations, and clearly marks PSP/e-money licensing as "not applicable until live fund orchestration" with counsel-confirmation gate.
2. **Given** the business plans live licensed-escrow orchestration, **When** the checklist is generated, **Then** it includes MMA licensing/authorization questions, custodian/PSP agreement evidence, capital/security-deposit evidence (only if confirmed applicable), AML/KYC/sanctions controls, customer-fund segregation evidence, reconciliation policy, and a "counsel-confirmed" gate before submission.
3. **Given** an obligation that requires justification to a regulator, **When** the item is viewed, **Then** it shows the justification prompt, required evidence artifacts, and pass/fail criteria for "ready to submit".

---

### User Story 3 - Public-Signal & Ambiguity Register for Counsel Review (Priority: P3)

As a founder/operator, I can review public reviews/comments and regulatory ambiguities in a structured register so that I can understand market sentiment and bring precise, lawful clarification questions to Maldives-qualified counsel before making business-model decisions.

**Why this priority**: Public signals reveal operational pain points and trust issues; ambiguities reveal where counsel must confirm interpretation. Both reduce launch risk, but only after binding rules and license evidence are understood.

**Independent Test**: Can be fully tested by reviewing one ambiguity record and one public-signal record and confirming each has source, date, claim, confidence, business impact, and required next action.

**Acceptance Scenarios**:

1. **Given** public reviews/comments about payments, delivery, escrow, or refunds on Maldives websites/platforms, **When** they are captured, **Then** each record includes source, date, excerpt/summary, sentiment theme, and relevance to Mal-dev/Wazan without storing unnecessary personal data.
2. **Given** a rule text that is ambiguous, silent, or conflicting across sources, **When** it is recorded, **Then** the entry is labeled "ambiguity/gap – counsel review required" with the exact question, affected business decision, risk level, and "no implementation until counsel confirms".
3. **Given** an ambiguity that could affect scope (e.g., whether orchestration constitutes regulated payment service), **When** the register is reviewed, **Then** it shows the conservative default (verification-only / no client funds) and the evidence needed to change that decision.

---

### Edge Cases

- What happens when a source is unavailable, paywalled, or changed after capture? The record keeps last-seen date, capture status, and "source unavailable" flag; decisions relying on it are marked unverified.
- How does system handle conflicting dates/numbers across sources? The official gazetted/regulator source is preferred; conflicts remain open with a counsel/regulator-confirmation task.
- What happens when public comments contain personal data or accusations? Store only the minimum needed summary, redact personal identifiers, and mark as unverified public sentiment.
- How does system handle a law that is enacted but not yet effective? It is tracked separately from effective obligations and cannot trigger "must comply now" except for preparatory tasks.
- What happens when a requirement applies only to a business mode not yet active (e.g., e-money/PSP)? It is recorded as conditional with an activation gate.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST maintain a source register for Maldives authorities relevant to the business (MMA, MIRA, Ministry of Economic Development & Trade, Maldives Customs Service, and data-protection/privacy authorities) including official URL/location, owner, and last-reviewed date.
- **FR-002**: System MUST classify each regulatory record as `enacted`, `effective`, `not_yet_effective`, `proposed`, `guidance`, `public_comment`, or `unverified`.
- **FR-003**: System MUST record for each regulatory record: instrument title, identifier/number (if any), issuing authority, topic, effective date, applicability conditions, source citation, verification status, and reviewer note.
- **FR-004**: System MUST prevent unverified records from being marked as binding build requirements or license obligations without an explicit "verified by official source/counsel" status.
- **FR-005**: System MUST produce a license-readiness checklist that varies by business mode (`verification_only`, `licensed_escrow_orchestration`) and includes obligation, evidence required, owner, due date, status, and blocker.
- **FR-006**: System MUST distinguish "what is required now" from "what becomes required on activation of a regulated mode" (e.g., live client-fund handling).
- **FR-007**: System MUST capture public reviews/comments as sentiment signals with source, date, summary, theme, and confidence, without storing unnecessary personal data.
- **FR-008**: System MUST maintain an ambiguity/gap register for counsel review containing the question, affected decision, conservative default, required evidence, and resolution status.
- **FR-009**: System MUST flag any item that could constitute legal advice, evasion guidance, or unlawful advantage as out of scope and route it to Maldives-qualified legal counsel review.
- **FR-010**: System MUST link regulatory obligations to existing business controls where applicable (entity separation, MVR minor-unit ledger, audit trail, custody scans, data provenance, no client-fund commingling).
- **FR-011**: System MUST produce an exportable compliance checklist showing gaps, owners, target dates, and "ready/not ready" status for the selected launch mode.

### Key Entities *(include if feature involves data)*

- **Regulatory Source**: An official or public source location; attributes include authority, URL/location, type, last-reviewed date, availability.
- **Regulatory Record**: A law/regulation/guidance/claim; attributes include identifier, status, effective date, applicability, verification status, citation.
- **License Obligation**: A required registration/license/approval condition; attributes include business mode, evidence, justification prompt, owner, status.
- **Public Signal**: A review/comment/news sentiment item; attributes include source, date, theme, confidence, relevance, redacted summary.
- **Ambiguity/Gap Item**: A counsel-review question; attributes include question, impacted decision, conservative default, risk, resolution status.
- **Compliance Checklist Item**: A trackable action derived from obligations/gaps; attributes include owner, due date, blocker, readiness result.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of regulatory records used for decisions include source citation, status, and verification state.
- **SC-002**: For a selected launch mode, stakeholders can produce a complete readiness checklist with owner and status for every identified obligation in one review session.
- **SC-003**: 100% of ambiguous/conflicting items are labeled for counsel review and include a conservative default action.
- **SC-004**: Zero unverified regulatory claims are marked as binding build requirements in the register.
- **SC-005**: Public-signal records contain no unnecessary personal identifiers and are reviewable by theme within one working day of capture.

## Assumptions

- Maldives-qualified legal counsel is the final authority on legal interpretation, licensing applicability, and lawful launch decisions.
- Verification-only mode can be evaluated separately from live client-fund/e-money orchestration.
- Official regulator/gazette sources take precedence over media, blogs, or social comments.
- Public comments/reviews are sentiment signals, not evidence of legal compliance.
- The initial scope covers Maldives only and the existing Mal-dev/Wazan business model.
- Data collection will respect source terms, privacy obligations, and retention limits; no restricted data is collected without lawful basis.

## Out of Scope

- Legal advice or a substitute for Maldives-qualified counsel.
- Instructions for evading regulation, misrepresenting facts to regulators, or exploiting unlawful gaps.
- Treating unverified social/media claims as binding law.
- Live PSP/e-money launch without confirmed licensing/authorization and counsel sign-off.
