# Living UI/UX Organism Guide Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a living, entertaining, accessible UI/UX guide with golden-ratio elastic auto-healing and optional local co-adaptation, based on `specs/002-rust-flash-organism-guide/spec.md`.

**Architecture:** Reuse the existing `organism-guide`, `organism-core`, `organism-stage`, and `organism-wasm`. Keep accessibility/safety invariants outside adaptation. Add only missing transparency, controls, still/offline fallbacks, and verification. Existing Rust + WASM + Ruffle/Rash technical direction is in `docs/superpowers/specs/2026-12-03-rust-flash-living-organism-design.md`.

**Tech Stack:** Existing project stack; no new dependency in this plan. Spec Kit checklist `specs/002-rust-flash-organism-guide/checklists/requirements.md` is input, not implementation proof.

**Spec:** `specs/002-rust-flash-organism-guide/spec.md`

**Checklist:** `specs/002-rust-flash-organism-guide/checklists/requirements.md`

## Global Constraints

- **FR-001**: The guide MUST present a living, interactive organism rather than a static document; it MUST remain understandable when adaptation and motion are disabled.
- **FR-002**: The guide MUST be entertaining but calm enough to read; motion MUST not require endless animation or induce nausea; reduced-motion and still versions MUST preserve all information and actions.
- **FR-003**: Golden-ratio proportionality MUST be offered as a flexible layout tool, not mandatory purity; accessibility, readability, hit targets, contrast, zoom, localization, keyboard, and screen-reader needs MUST override proportion.
- **FR-004**: Fluid and elastic responses MUST remain bounded; auto-healing MUST restore safe readable states, preserve content and actions, avoid hiding errors, and provide deterministic reset.
- **FR-005**: The guide MUST explain and teach its own UI/UX and interaction model; it MUST teach users how to adjust comfort and how the system responds.
- **FR-006**: Co-adaptation MUST be optional; local learning MUST not collect raw keystrokes, page contents, identity, credentials, sensitive traits, or external identifiers; users MUST be able to inspect, pause, reset, clear, pin, override, and disable adaptation.
- **FR-007**: No behavior change MUST be irreversible, silent, punishing, manipulative, or applied to accessibility/safety invariants; no fake consciousness or unsupported claim is allowed.
- **FR-008**: All controls MUST be keyboard accessible; content MUST be screen-reader understandable; semantic readouts MUST supplement visual-only cues; hit targets and contrast MUST meet accessibility requirements.
- **FR-009**: The guide MUST work offline/local-only by default; no user data or telemetry MUST leave the local environment unless explicitly and separately authorized.
- **FR-010**: Missing assets, unavailable motion/animation support, unavailable legacy content, invalid input, or non-finite values MUST produce safe fallbacks without crashing or hiding meaning.
- **FR-011**: Legacy animated content, where included, MUST preserve meaning, provide accessible equivalents, avoid trusted untrusted-content execution, block unnecessary external access, and provide a still/static fallback.
- **FR-012**: Users MUST receive accurate plain-language explanations; no measured improvement, privacy guarantee, compatibility, or performance claim MUST be made without evidence.
- **SC-001**: In usability testing, at least 90% of readers can complete the primary guided interaction and identify the auto-healing, elasticity, and co-adaptation rules without external help.
- **SC-002**: 100% of interactive elements in sampled checks are keyboard operable; automated accessibility checks report no serious/critical issues; reduced-motion and still versions preserve content/actions; WCAG 2.2 AA is the target.
- **SC-003**: 100% of sampled adaptation events can be explained in plain language; pause/reset/clear/override/pin work; no silent irreversible changes; no sensitive data collection.
- **SC-004**: Extreme and invalid-input tests produce safe finite layouts; readability, contrast, hit targets, content, and actions remain; no crash or hidden error.
- **SC-005**: Offline/local-only mode works; no telemetry or user data is sent externally by default; missing assets/features have fallbacks.
- **SC-006**: Golden-ratio and elastic examples are reproducible; recovery restores a safe readable state; no unsupported claims.
- No `[NEEDS CLARIFICATION]`; no `[FEATURE NAME]`; no `[DATE]`; no `[Priority]`; no `[Brief Title]`; no `[Describe this...]`; no `[NEEDS...]`.
- Existing technical constraints remain binding; no new dependency; no unverified `speckit-plan` command; no `slopcop` claim; no browser/usability/privacy/a11y success without observed evidence.

## Review Focus

- **Accessibility regression:** tiny viewport, zoom, keyboard-only, screen reader, reduced motion, reduced transparency, high contrast, hit target, contrast; expected same information/actions and no serious/critical a11y issue. Owning Tasks 2 and 6 test.
- **Adaptation surprise/privacy:** hidden change, no explanation, no pause/reset/clear/pin/override, sensitive data, external telemetry, no reduced-motion/accessibility override. Expected explicit local-only inspectable reversible controls. Owning Tasks 3 and 6 test.
- **Auto-healing failure:** NaN/Inf, extreme input, unsafe bounds, missing assets, no animation support, frame drop, no reset; expected finite readable safe reset without hiding errors. Owning Tasks 1 and 4 test.
- **No-JS/offline/legacy fallback:** no WASM, no JavaScript, no Ruffle/Rash, missing asset, no external service; expected still content and controls remain. Owning Tasks 1 and 5 test.
- **Claim integrity:** unsupported measured improvement, privacy, compatibility, performance, consciousness; expected plain language + no claim without evidence. Owning Tasks 2 and 6 test.

---

## File Structure

### Existing reused
- `organism-guide/src/main.ts`: entrypoint, controls, live rendering, partner wiring.
- `organism-guide/src/organism-guide.ts`: `applyAccessibility`, layout states, still fallback.
- `organism-guide/src/organismBridge.ts`: semantic telemetry + safe bridge.
- `organism-guide/src/atollsLayer.ts`: optional spatial content; no invented data.
- `organism-core/src/phi.rs`, `spring.rs`, `healer.rs`, `neural.rs`, `orchestrator.rs`: safe golden-ratio/spring/healing/adaptation core.
- `organism-stage/src/ruffle.rs`, `rash.rs`: optional legacy/stage adapters + fallback.
- `organism-wasm/src/lib.rs`: thin bridge.

### New/updated by this plan
- `organism-guide/src/adaptationControls.ts` + test: explicit inspect/pause/reset/clear/pin/override/disable + semantic status.
- `organism-guide/src/accessibleCues.ts` + test: visual cues supplemented by semantic readouts; no sole animation.
- `organism-guide/src/fallbackGuide.ts` + test: no-JS/offline/missing-asset/no-animation still mode + no external.
- `organism-guide/src/localAdaptation.ts` + test: local-only optional versioned resettable profile; no sensitive data; no external sync.
- `organism-guide/src/verification.ts` + test or test-only checklist: no unsupported claims; evidence references.
- `docs/superpowers/plans/2026-12-04-rust-flash-organism-guide.md`: this plan.
- `specs/002-rust-flash-organism-guide/` unchanged by implementation unless spec update is separately approved.

---

### Task 1: Baseline audit against spec + current implementation

**Files:** Read spec/checklist; read existing organism files; no code changes.

**Interfaces:** Produces `GapReport` in `organism-guide/src/verification.ts`; consumes `specs/002...`, `checklists/requirements.md`, existing components.

- [ ] **Step 1: Write failing test** `test_baseline_requires_still_offline_and_no_claims`. Test no-JS/no-WASM/no-asset still mode; no telemetry; no claims; no silent profile. RED.
- [ ] **Step 2: Run test to verify it fails.** Actual package test command; no invented script.
- [ ] **Step 3: Record gap report, not build.** `pub`/export `assessLivingGuide(specText, implementationText): GapReport`. No product code before gaps known.
- [ ] **Step 4: Run test to verify it passes.** Actual package test + no `[NEEDS CLARIFICATION]`.
- [ ] **Step 5: Commit** `test: audit living organism spec coverage` if git repo; no push.

### Task 2: Accessible semantic readouts + reduced-motion still version

**Files:** `organism-guide/src/accessibleCues.ts`, `organism-guide/src/main.ts`, `organism-guide/src/organism-guide.ts`, test.

**Interfaces:** `renderAccessibleCue(cue, doc): void`; `setStillMode(root, enabled): void`; uses `applyAccessibility`. No `innerHTML`.

- [ ] **Step 1: Write failing tests** `test_visual_cue_has_semantic_readout`, `test_reduced_motion_preserves_content_and_actions`, `test_keyboard_accessible_controls`, `test_hit_target_contrast_zoom`, `test_no_fake_consciousness`. RED.
- [ ] **Step 2: Run test to verify it fails.**
- [ ] **Step 3: Implement minimal accessible rendering.** Visual cue + `aria-live`/semantic text; keyboard; no sole animation; no hiding content; no unsafe; no `unwrap!`.
- [ ] **Step 4: Run test to verify it passes.** Actual `tsc --noEmit`, Node test, accessibility check if available; no claim without output.
- [ ] **Step 5: Commit** `feat: add accessible living guide readouts`.

### Task 3: Adaptation transparency + user controls

**Files:** `organism-guide/src/adaptationControls.ts`, `organism-guide/src/localAdaptation.ts`, `organism-guide/src/main.ts`, tests.

**Interfaces:** `AdaptationState`, `AdaptationEvent`, `setUserPause`, `setReducedMotion`, `disableAdaptation`, `pin`, `unpin`, `override`, `reset`, `clearProfile`, `explainLastChange`. No `clearLayers`/`clearFullLayers`.

- [ ] **Step 1: Write failing tests** `test_every_adaptation_event_has_plain_language`, `test_pause_reset_clear_pin_override_disable`, `test_accessibility_and_safety_cannot_be_adapted`, `test_no_silent_irreversible_change`, `test_no_sensitive_data`. RED.
- [ ] **Step 2: Run test to verify it fails.**
- [ ] **Step 3: Implement minimal controls.** Default optional local-only; no external; no raw keystrokes/content/identity/credentials/sensitive traits/external identifiers; user pin/override wins; no punishing.
- [ ] **Step 4: Run test to verify it passes.** Actual tests + privacy test; no claim without evidence.
- [ ] **Step 5: Commit** `feat: make adaptation inspectable and reversible`.

### Task 4: Golden-ratio elastic auto-healing safe layout

**Files:** Reuse `organism-core/src/phi.rs`, `spring.rs`, `healer.rs`, `neural.rs`, `orchestrator.rs`; add missing tests.

**Interfaces:** Existing `PHI`, `INV_PHI`, `COMPLEMENT`; `PhiLayoutState`; `compute_phi_split`; `phi_step`; `golden_spiral_point`; `ElasticSpring`; `HealingEvent`; `HealingReport`; `heal_organism`; `OrganismGuide::reset`. No `unsafe`, no production `unwrap`.

- [ ] **Step 1: Write failing tests** `test_golden_ratio_does_not_override_accessibility`, `test_elasticity_bounded`, `test_non_finite_and_extreme_inputs_safe`, `test_autohealing_restores_readable_state`, `test_deterministic_reset`, `test_reduced_motion`. RED.
- [ ] **Step 2: Run `cargo test --workspace ...` focused to verify fail.**
- [ ] **Step 3: Implement minimal safe layout/recovery.** Preserve content/actions; no hidden error; no claim measured improvement.
- [ ] **Step 4: Run `cargo test`, `cargo clippy --workspace -- -D warnings`, `cargo fmt --check`.** Observed output required.
- [ ] **Step 5: Commit** `fix: harden golden ratio elastic recovery`.

### Task 5: Still/offline fallback + optional legacy content

**Files:** `organism-guide/src/fallbackGuide.ts`, `organism-stage/src/ruffle.rs`, `organism-stage/src/rash.rs`, tests.

**Interfaces:** `renderStillGuide(root): void`, `setOffline(root, enabled): void`, `fallbackToStatic(reason): void`. Legacy content uses existing `organism-stage`; no trusted SWF; no external network; no `innerHTML`; no `unwrap!`; no `unsafe`.

- [ ] **Step 1: Write failing tests** `test_no_js_no_wasm_still_content`, `test_offline_local_only`, `test_missing_asset_fallback`, `test_no_animation_support`, `test_legacy_meaning_and_a11y_preserved`, `test_untrusted_content_blocked`. RED.
- [ ] **Step 2: Run test to verify it fails.**
- [ ] **Step 3: Implement minimal fallback.** Same content/actions; no external; no claim AS3/legacy full compatibility; static accessible alternative.
- [ ] **Step 4: Run Rust + Node tests; optional `wasm-pack` only after explicit approval.** No claim `wasm-pack` generated unless observed.
- [ ] **Step 5: Commit** `feat: add offline still fallback`.

### Task 6: Full verification + honest claims + handoff

**Files:** No product-code claims; add evidence doc `docs/superpowers/plans/...verification.md` only if needed; no spec changes.

**Interfaces:** `VerificationReport`. Existing `SC-001..SC-006`. No `speckit-plan` claim; no `slopcop` claim.

- [ ] **Step 1: Write verification checklist test.** No `[NEEDS CLARIFICATION]`, no `[FEATURE NAME]`, no `[DATE]`, no `[Priority]`, no `[Brief Title]`, no `[Describe this...]`, no `[NEEDS...]`; no `TBD`, no `appropriate validation`, no `handle edge cases`; no `unsafe`, no `unwrap!`, no `innerHTML`, no external telemetry; no claims without evidence. RED.
- [ ] **Step 2: Run full actual commands.** Rust `cargo test --workspace`, `cargo clippy --workspace -- -D warnings`, `cargo fmt --check`, `cargo build --target wasm32-unknown-unknown --release`; TypeScript actual `tsc --noEmit`, `node --test`; `wasm-pack` only after approval; accessibility/usability/offline/privacy/browser only if actually run. No invented commands.
- [ ] **Step 3: Verify user scenarios + edge cases.** P1/P2/P3; `SC-001` 90%; `SC-002` 100% sampled keyboard + no serious/critical + WCAG 2.2 AA target; `SC-003` 100% explained + reversible; `SC-004` safe finite; `SC-005` local-only offline + fallbacks; `SC-006` reproducible. Not claim without real test.
- [ ] **Step 4: Self-review writing-plans checklist.** Spec coverage; step scan; type consistency; review focus; proportion; no `TBD`; no transcript; no unknown types. Fix inline.
- [ ] **Step 5: Commit** `docs: verify living organism guide`. No push/deploy. No `speckit-plan` unless actually available. No `slopcop` unless separately run.

---

## Self-Review

**1. Spec coverage:** FR-001 living organism; FR-002 entertaining/calm/reduced motion; FR-003 golden ratio + accessibility; FR-004 bounded elastic auto-healing/reset; FR-005 teach UI/UX + adjust comfort; FR-006 optional local no sensitive + inspect/pause/reset/clear/pin/override/disable; FR-007 no silent/irreversible/manipulative/fake; FR-008 keyboard/screen reader/semantic/hit/contrast; FR-009 local-only no telemetry; FR-010 invalid/missing/no animation/no legacy safe; FR-011 legacy meaning/a11y/no trusted/external + still; FR-012 accurate no unsupported claims. SC-001..SC-006 Task 6. `specs/002...` checklist input. No gap.

**2. Step scan:** no `TBD`, no `appropriate validation`, no `handle edge cases`, no `write tests for above`, no unnamed types. Exact signatures; test names; actual package command not invented; `wasm-pack` gated. No transcript.

**3. Type consistency:** `GapReport`, `AdaptationState`, `AdaptationEvent`, `VerificationReport`, `PhiLayoutState`, `HealingEvent`, `HealingReport`, `OrganismGuide`, `applyAccessibility`, `setStillMode`, `setUserPause`, `setReducedMotion`, `clearProfile`, `pin`, `override`, `reset`, `fallbackToStatic`, `renderStillGuide`. No `clearLayers`/`clearFullLayers`. No `unsafe`/`unwrap!`/`innerHTML`. No `unwrap!` in TS. No unknown `speckit-plan`.

**4. Review Focus:** five listed; tests added to owning tasks; no empty claim.

**5. Proportion:** plan skeleton, not transcript; no huge code dumps; reuses existing; no `TBD`.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-12-04-rust-flash-organism-guide.md`. Please review. `/speckit-plan` isn’t installed; `writing-plans` used. No execution method has been chosen for this plan. Recommend **Subagent-driven** because accessibility, local adaptation, safe recovery, fallback, and verification cross module boundaries. Ask user to confirm capture and choose **Subagent-driven** or **Native** before implementation.
