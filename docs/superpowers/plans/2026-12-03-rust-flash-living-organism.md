# Rust + Flash Living-Organism Design Guide Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an interactive, accessible Rust + WebAssembly (Ruffle/Rash) “living organism” design guide with golden-ratio layout, elastic springs, auto-healing, on-device bounded co-adaptation, and diegetic teaching cues.

**Architecture:** Pure `organism-core` Rust state/math; thin `organism-wasm` bridge; isolated `organism-stage` Ruffle/Rash adapter; `organism-guide` interactive UI. Core outputs finite telemetry; browser applies transforms; accessibility and user overrides remain outside adaptation.

**Tech Stack:** Rust; `wasm32-unknown-unknown`; `wasm-bindgen`; optional `wasm-pack`; `no_std`-capable core + `libm`; TypeScript; SVG/DOM; optional pinned Ruffle; optional pinned Rash; CSS reduced-motion; no external round trips.

**Spec:** `docs/superpowers/specs/2026-12-03-rust-flash-living-organism-design.md`

## Global Constraints

- `PHI = 1.618033988749895`; `INV_PHI = 0.618033988749895`; `COMPLEMENT = 0.381966011250105`.
- `Specimen Stage = 61.8:38.2`; `Deep Study = 71.8:28.2`; `Kinetic Explorer = 55:45`; `Wayfinder/Recovery = 61.8:38.2`.
- `dt` finite; `0 <= dt <= 0.05`; semi-implicit Euler; substeps `h <= 0.004`; max 16 substeps; no-op `dt <= 0`.
- `max_speed = 4500`; `stiffness` clamp `60..=260`; `damping_ratio` clamp `0.45..=1.15`; no infinite animation; reduced-motion variant.
- Sanitize NaN/Inf before any `clamp`; Rust `f64::clamp` panics on NaN; no `unwrap`; no `unsafe`; `Result`; no production panic.
- `HealingEvent::None = 0`; `NonFiniteSanitized = 1`; `KineticEnergyClamped = 2`; `BoundsSnapped = 3`; `FrameBudgetRecovered = 4`; `Reset = 5`.
- `HealingEvent` implements `Default`; `HealingReport::default()` works; derive `Default` with `#[default] None` or manual impl.
- No per-frame heap allocation in `organism-core`; no end-to-end zero-GC claim; no zero-serialization claim for TS/DOM/Ruffle/Rash.
- `no_std` + `libm` vs `std`; `wasm32-unknown-unknown`; `wasm-bindgen`; no threads unless configured; no OS host.
- WCAG contrast; keyboard; screen reader; hit target at least 44 CSS px; zoom; RTL; localization; reduced motion; no info only via animation.
- Local-only adaptation; no silent profiling; no sensitive traits; no raw keystrokes/content/identity/credentials; no external round trips; reset; user pause/override.
- Ruffle/Rash pinned; isolated; no trusted SWF messages; no secrets; no external network by default; CSP/COOP/COEP; WebGL fallback.
- No Flash Player; no claim 100% AS3/Flash; no real consciousness; no irreversible auto-changes.

## Review Focus

- **Non-finite & extreme input:** NaN/Inf `dt`, pointer, scroll, viewport, spring state, telemetry; `dt=0`; huge `dt`; negative/tiny viewport; ordered `min <= max`; no panic; finite outputs. Owning tasks test this.
- **WASM memory & generated API:** WASM memory growth invalidating views; verify `wasm-pack` generated `init`/memory shape; `tick_ptr` alignment; `memory.buffer`; no `unwrap!`; no missing element IDs; no non-null assertions. Owning tasks test recreate `Float64Array`.
- **Frame budget & reduced motion:** frame overruns; heavy Ruffle/Rash; `FrameBudgetRecovered`; no infinite animation; reduced-motion instant/low-motion path; homeostasis doesn't hide errors. Owning tasks test calm fallback.
- **Accessibility & no dark patterns:** adaptation can't hide info, reduce contrast, shrink targets, break keyboard/screen reader, or force comfort change; user pause/reset/override; text readout; `aria-hidden` overlay not sole info. Owning tasks test a11y.
- **Ruffle/Rash failure & privacy:** SWF load failure; untrusted Flash; no external network; no telemetry leak; no secrets; no trusted `postMessage`; fallback static UI; no silent persistence. Owning tasks test fallback/privacy.

---

## Scope Check

This is several independent subsystems. This plan is ordered as one buildable slice but can be split into separate plans: `organism-core`, `organism-wasm`, `organism-stage`, `organism-guide`. Do not implement anything until this plan is reviewed. No execution method is chosen yet.

## File Structure

```
living-organism-guide/
  Cargo.toml
  docs/superpowers/specs/2026-12-03-rust-flash-living-organism-design.md
  docs/superpowers/plans/2026-12-03-rust-flash-living-organism.md
  organism-core/
    Cargo.toml
    src/lib.rs
    src/phi.rs
    src/spring.rs
    src/healer.rs
    src/neural.rs
    src/orchestrator.rs
    src/error.rs
  organism-wasm/
    Cargo.toml
    src/lib.rs
    tests/wasm_bridge.rs
  organism-stage/
    Cargo.toml
    src/lib.rs
    src/ruffle.rs
    src/rash.rs
  organism-guide/
    package.json
    tsconfig.json
    index.html
    src/main.ts
    src/organismBridge.ts
    src/organismBridge.test.ts
    src/organism-guide.ts
    src/organism-guide.test.ts
    src/styles.css
```

Existing project: empty/not a git repo; no unrelated files to preserve. If implemented in another repo, follow existing package manager/layout.

---

### Task 1: Scaffold workspace + design-guide skeleton

**Files:**
- Create: `Cargo.toml`
- Create: `organism-core/Cargo.toml`
- Create: `organism-wasm/Cargo.toml`
- Create: `organism-stage/Cargo.toml`
- Create: `organism-guide/package.json`
- Create: `organism-guide/tsconfig.json`
- Create: `organism-guide/index.html`
- Create: `organism-guide/src/styles.css`
- Modify: spec/plan paths if project root differs

**Interfaces:**
- Consumes: approved spec.
- Produces: workspace; no network installs yet; no `unsafe`; no Flash Player dependency.

- [ ] **Step 1: Write failing smoke test**

Test: `cargo metadata --no-deps` fails because no workspace; guide test command absent. Do not invent scripts for unknown stack; inspect actual package manager first in existing repo.

- [ ] **Step 2: Run test to verify it fails**

Run: `cargo metadata --no-deps`; expected fail until scaffold exists.

- [ ] **Step 3: Implement minimal scaffold**

Create workspace `resolver = "2"`, members; `organism-wasm` `crate-type = ["cdylib","rlib"]`; Rust edition chosen from installed toolchain; no `unsafe`; no dependencies initially except later `wasm-bindgen`/`libm`. `organism-guide` uses actual installed TS tooling or a tiny Node test runner; don't invent unknown checks.

- [ ] **Step 4: Run test to verify it passes**

Run: `cargo metadata --no-deps`; expected workspace. Do not claim tests until real tests added.

- [ ] **Step 5: Commit** `git add ... && git commit -m "chore: scaffold living organism workspace"` if git repo; project currently not git.

### Task 2: `organism-core::phi` golden-ratio geometry

**Files:**
- Create: `organism-core/src/phi.rs`
- Create: `organism-core/src/error.rs`
- Modify: `organism-core/src/lib.rs`
- Test: `organism-core/src/phi.rs` `#[cfg(test)]`

**Interfaces:**
- Consumes: `PHI`, `INV_PHI`, `COMPLEMENT`.
- Produces: `pub struct Rect { x,y,w,h }`, `pub struct PhiSplit { primary, secondary, base_unit }`, `pub fn compute_phi_split(viewport_w: f64, viewport_h: f64, focus_bias: f64, layout_state: PhiLayoutState) -> Result<PhiSplit, OrganismError>`, `pub fn phi_step(base_unit: f64, exponent: i8) -> f64`, `pub fn golden_spiral_point(bounds: Rect, t: f64) -> Result<(f64,f64), OrganismError>`, `pub enum PhiLayoutState { SpecimenStage, DeepStudy, KineticExplorer, WayfinderRecovery }`.

- [ ] **Step 1: Write failing tests**

Assert `PHI`, `INV_PHI`; `compute_phi_split(1000,800,...)` primary `.618`, `.718`, `.55`, `.618`; secondary sums; `phi_step` exponent clamp; `golden_spiral_point` finite in bounds; NaN/Inf/negative viewport -> `Err`, no panic; tiny viewport safe; `focus_bias` finite.

- [ ] **Step 2: Run test to verify it fails**

Run: `cargo test -p organism-core phi::`; expected unimplemented.

- [ ] **Step 3: Implement minimal `phi`**

Pure functions; no heap; `no_std`-compatible math; `libm` if `no_std`; sanitize before `clamp`; `base_unit` finite `6..=24`; ordered bounds; `DeepStudy` ratio `0.718`, `KineticExplorer` `0.55`, others `0.618`; `WayfinderRecovery` exact `INV_PHI`; accessibility clamps in caller; no `unwrap`.

- [ ] **Step 4: Run test to verify it passes**

Run: `cargo test -p organism-core phi::`; expected PASS.

- [ ] **Step 5: Commit** `feat: add golden-ratio organism geometry`.

### Task 3: `organism-core::spring` elastic spring-damper

**Files:**
- Create: `organism-core/src/spring.rs`
- Modify: `organism-core/src/lib.rs`
- Test: `organism-core/src/spring.rs` `#[cfg(test)]`

**Interfaces:**
- Produces: `pub struct ElasticSpring { position, velocity, target, stiffness, damping, max_speed }`, `new`, `apply_neural_tuning`, `step`, `impulse`, `kinetic_energy`, `reset`, `is_finite`.

- [ ] **Step 1: Write failing tests**

Assert semi-implicit Euler stability; `dt=0` no-op; `dt=NaN` no panic/no-op or `Err`; huge `dt` clamp `0.05`; substeps; no infinite outputs; max speed; `apply_neural_tuning` sanitizes; `impulse` bounded; `kinetic_energy=0.5*v*v`; reduced motion not in core but stable output; no `unwrap`.

- [ ] **Step 2: Run test to verify it fails**

Run: `cargo test -p organism-core spring::`; expected unimplemented.

- [ ] **Step 3: Implement `ElasticSpring`**

No `unwrap`; `Result` or no-op after finite check; `clamp` only after `is_finite`; no `unsafe`; `step` returns `()` but `apply_neural_tuning` safe; no heap. `step` no `dt.clamp` before finite. `apply_neural_tuning` no NaN panic. `impulse` ignores non-finite. `reset` safe.

- [ ] **Step 4: Run test to verify it passes**

Run: `cargo test -p organism-core spring::`; expected PASS.

- [ ] **Step 5: Commit** `feat: add elastic spring damper`.

### Task 4: `organism-core::healer` homeostatic auto-healing

**Files:**
- Create: `organism-core/src/healer.rs`
- Modify: `organism-core/src/lib.rs`
- Test: `organism-core/src/healer.rs` `#[cfg(test)]`

**Interfaces:**
- Produces: `pub struct HealingReport`, `pub enum HealingEvent`, `pub fn heal_organism(spring, bounds, base_unit, frame_ms, target_frame_ms, report)`.

- [ ] **Step 1: Write failing tests**

Assert `HealingReport::default()` compiles; `HealingEvent::None`; sanitize NaN/Inf; kinetic clamp; `BoundsSnapped`; `FrameBudgetRecovered`; `Reset`; `heal_count`; ordered `min<=max`; no panic on invalid bounds; no hiding `Result`; no silent failure; frame budget damping; no unbounded growth; `last_event` numeric codes for WASM `0..=5`.

- [ ] **Step 2: Run test to verify it fails**

Run: `cargo test -p organism-core healer::`; expected unimplemented.

- [ ] **Step 3: Implement `healer`**

`#[derive(Default)]` `HealingEvent` `#[default] None`; `heal_organism` sanitize all finite inputs before `clamp`; no `unwrap`; no `unsafe`; recover safe center; `Reset`; `HealingReport` update; no `last_event == None` check before `FrameBudgetRecovered` unless intended; no silent success. Keep accessibility invariants outside core. No per-frame alloc.

- [ ] **Step 4: Run test to verify it passes**

Run: `cargo test -p organism-core healer::`; expected PASS. Also verify previously failing `HealingReport::default` issue gone.

- [ ] **Step 5: Commit** `feat: add homeostatic auto healing`.

### Task 5: `organism-core::neural` on-device bounded co-adaptation

**Files:**
- Create: `organism-core/src/neural.rs`
- Modify: `organism-core/src/lib.rs`
- Test: `organism-core/src/neural.rs` `#[cfg(test)]`

**Interfaces:**
- Produces: `pub struct NeuralAdapter`, `new`, `observe_and_adapt`, `reset`, `weights`, `bias`, `elasticity`, `calmness`, `teaching_cue`, `learning_rate`, `snapshot`/`restore` versioned if persistence added.

- [ ] **Step 1: Write failing tests**

Assert fixed `[[f64;4];3]`, bias; outputs `[0,1]`; weights bias clamped; no heap; no `unwrap`; `dwell_sec`, `pointer_speed_norm`, `reversals`, `zoom_depth` sanitized; NaN/Inf no panic; no unbounded saturation; reset restores seeded state; no external network; no identity/sensitive data; reduced-motion/accessibility can clamp output in caller; not claim real neural net.

- [ ] **Step 2: Run test to verify it fails**

Run: `cargo test -p organism-core neural::`; expected unimplemented.

- [ ] **Step 3: Implement bounded adapter**

Sigmoid `clamp` after finite; homeostatic targets; bounded LMS + weight decay; `learning_rate.clamp(0.001,0.15)` after finite; outputs smoothed; no claim proven Hebbian; no silent profiling. No raw keystrokes/content/identity. No heap. `reset`.

- [ ] **Step 4: Run test to verify it passes**

Run: `cargo test -p organism-core neural::`; expected PASS.

- [ ] **Step 5: Commit** `feat: add on-device bounded adaptation`.

### Task 6: `organism-core::orchestrator` + layout states

**Files:**
- Create: `organism-core/src/orchestrator.rs`
- Modify: `organism-core/src/lib.rs`
- Test: `organism-core/src/orchestrator.rs` `#[cfg(test)]`

**Interfaces:**
- Produces: `pub struct OrganismGuide`, `new`, `resize`, `on_pointer_move`, `on_scroll`, `tick`, `reset`, `set_reduced_motion`, `set_user_pause`, `layout_state`, `telemetry`, `focus_bias`.

- [ ] **Step 1: Write failing tests**

Assert `SpecimenStage`, `DeepStudy`, `KineticExplorer`, `WayfinderRecovery`; `dwell_sec>6`, low speed -> calmness; high speed/reversals -> elasticity/teaching; `BoundsSnapped`/`FrameBudgetRecovered` -> recovery; high reversals -> teaching; ratio `.618/.718/.55/.618`; `resize`; `reset`; `reduced_motion`; `user_pause`; no NaN; no `unwrap`; no per-frame alloc.

- [ ] **Step 2: Run test to verify it fails**

Run: `cargo test -p organism-core orchestrator::`; expected unimplemented.

- [ ] **Step 3: Implement `OrganismGuide`**

`tick(dt_sec, frame_ms, pointer_speed_norm)`; sanitize; step springs; `heal_organism`; `neural.observe_and_adapt`; update dwell/reversals; `last_scroll_dir`; `zoom_depth`; `compute_phi_split` with `PhiLayoutState`; `layout_state`; reduced-motion disables elasticity but not info; user pause disables adaptation; no hidden irreversible changes; no `unwrap`; no `unsafe`. `reset` `HealingEvent::Reset`.

- [ ] **Step 4: Run test to verify it passes**

Run: `cargo test -p organism-core orchestrator::`; expected PASS.

- [ ] **Step 5: Commit** `feat: add organism orchestration and layout states`.

### Task 7: `organism-wasm::WasmOrganismBridge` + telemetry

**Files:**
- Create: `organism-wasm/src/lib.rs`
- Create: `organism-wasm/tests/wasm_bridge.rs`
- Modify: `organism-wasm/Cargo.toml`

**Interfaces:**
- Consumes: `OrganismGuide`.
- Produces: `#[wasm_bindgen] pub struct WasmOrganismBridge`, `new(width,height)`, `resize`, `on_pointer_move`, `on_scroll`, `tick_ptr(dt_sec, frame_ms, pointer_speed_px_s) -> usize`, `spring_energy`, `last_heal_code`, `layout_state_code`, `reset`, `set_reduced_motion`, `set_user_pause`, `clear_profile`. Telemetry slots exactly:

```
0 focal_x
1 focal_y
2 primary_width
3 base_unit
4 phi_step1
5 elasticity
6 calmness
7 teaching_cue
8 heal_count
9 last_heal_code
```

- [ ] **Step 1: Write failing tests**

Assert `tick_ptr` points to 10 finite `f64`; aligned; slots; `heal_count`; `last_heal_code`; `layout_state_code`; `spring_energy`; `reset`; no panic on invalid input; no `unwrap`; no `unsafe` at boundary; `wasm-bindgen` generated API inspected. Browser test verifies `Float64Array` recreated if `memory.buffer` changes; no stale view.

- [ ] **Step 2: Run test to verify it fails**

Run: `cargo test -p organism-wasm`; native test first. `wasm-pack test --headless --firefox organism-wasm` if installed; don't invent. Expected unimplemented.

- [ ] **Step 3: Implement thin bridge**

No business logic in JS; `wasm-bindgen`; `Result` at JS boundary where appropriate; no `unwrap`; no `unsafe`; `telemetry_buf: [f64;10]`; `tick_ptr` returns `self.telemetry_buf.as_ptr() as usize`; `spring_energy` separate because 10 slots are full; no strings per frame. `last_heal_code` numeric; `layout_state_code`. `clear_profile` no sensitive data.

- [ ] **Step 4: Run test to verify it passes**

Run: `cargo test -p organism-wasm`; `wasm-pack build --target web organism-wasm`; `wasm-pack test --headless --firefox organism-wasm` if installed. Inspect generated `pkg` API. No claims without output.

- [ ] **Step 5: Commit** `feat: expose wasm organism bridge`.

### Task 8: TypeScript `organismBridge.ts` + diegetic stage controller

**Files:**
- Create: `organism-guide/src/organismBridge.ts`
- Create: `organism-guide/src/organismBridge.test.ts`
- Create: `organism-guide/src/organism-guide.ts`

**Interfaces:**
- Consumes: generated `init`, `WasmOrganismBridge`, `wasm.memory`, 10-slot `tick_ptr`, `spring_energy`, `resize`, `on_pointer_move`, `on_scroll`, `reset`, `set_reduced_motion`, `set_user_pause`, `clear_profile`.
- Produces: `PhiLayoutState`, `OrganismTelemetry`, `OrganismStageElements`, `RashRuffleOrganismController`, `mount`, `destroy`, `handlePointerMove`, `handleWheel`, `handleResize`, `applyStageAndCues`, `classifyLayoutState`, `bootstrapOrganismGuide`.

- [ ] **Step 1: Write failing tests**

Use supplied `src/organismBridge.ts` as input, not executable authority. Test `classifyLayoutState`; `Float64Array` slots; `lastPointerSpeed` assigned; no stale `memory.buffer`; `destroy` removes events; no missing `!`; no `unwrap`; `Ruffle` optional; `rashSvg` overlay `aria-hidden` + text readout; reduced motion; no external network; no non-null; no `innerHTML` trusted data. Mock generated WASM.

- [ ] **Step 2: Run test to verify it fails**

Run actual package test command after inspecting `package.json`; expected missing module/failing assertions. Don't invent `npm test` if no script.

- [ ] **Step 3: Implement corrected bridge**

Correct supplied code: `private lastPointerSpeed = 0`; assign `this.lastPointerSpeed = speedPxS` in `handlePointerMove`; `this.lastPointerSpeed=0` on idle; `lastTimeMs`; safe `dt`; no `unwrap!`; no missing element; recreate `Float64Array`; no `innerHTML` untrusted; `destroy`. `layoutState` maps four states. `primaryWidth` + `secondaryWidth` match ratios. `phiStep1` safe margin. `spiral`; `edge`; `halo`; `healPulse`. `teachingCue` threshold `0.45` for spiral per added spec while TS input says `0.35`; pick one and test. Recommended `0.45`. `lastHealCode===3||4`; also high reversal state from WASM; `wayfinder`. `spring-energy halo` uses `spring_energy`, not claim if not exposed. Ruffle `load` failure caught; no `await` unhandled. `rashSvg` not sole accessible info. `aria-live` text elsewhere.

- [ ] **Step 4: Run test to verify it passes**

Run actual test + `tsc --noEmit` if TypeScript installed; no claims without output.

- [ ] **Step 5: Commit** `feat: add ruffle rash organism bridge`.

### Task 9: Ruffle/Rash stage integration + accessibility + reduced motion

**Files:**
- Create: `organism-stage/src/lib.rs`
- Create: `organism-stage/src/ruffle.rs`
- Create: `organism-stage/src/rash.rs`
- Modify: `organism-guide/src/organism-guide.ts`
- Modify: `organism-guide/src/styles.css`
- Create: `organism-guide/src/organism-guide.test.ts`

**Interfaces:**
- Consumes: `OrganismTelemetry`, `RashRuffleOrganismController`, `WasmOrganismBridge`.
- Produces: `StageAdapter`, `load_swf`, `set_timeline_cue`, `set_vector_transform`, `reset_stage`, `fallback`, `apply_reduced_motion`, `apply_accessibility`.

- [ ] **Step 1: Write failing tests**

No Flash Player; pinned Ruffle/Rash; isolated; no trusted SWF; no external network; no secrets; no `postMessage` trust; SWF failure fallback; no claim AS3 100%; reduced motion; keyboard; screen reader; contrast; hit target; `aria-hidden` overlay not sole info; `dataset.phiState` not sole semantic; no silent irreversible changes; no adaptation of contrast/target/info. CSS reduced motion test.

- [ ] **Step 2: Run test to verify it fails**

Run actual stage + guide tests; expected no adapter.

- [ ] **Step 3: Implement minimal integration**

Optional `ruffle-player`; safe `load`; no `!`; no global assumptions; `window.RufflePlayer` check; `Promise` handling; `Rash` adapter behind interface; no `Rash` assumption; CSS custom props `--phi-base-unit`, `--phi-step-1`, `--organism-calmness`, `--organism-elasticity`; reduced motion instant; fallback static. Keep `rashSvg` `pointer-events:none`. No external round trips.

- [ ] **Step 4: Run test to verify it passes**

Run actual tests + type check + browser smoke if available. No claims without evidence. Verify COOP/COEP only if needed; not claim.

- [ ] **Step 5: Commit** `feat: integrate ruffle rash with accessibility`.

### Task 10: Interactive design-guide modules + teaching + user controls

**Files:**
- Create: `organism-guide/src/organism-guide.ts`
- Create: `organism-guide/src/organism-guide.test.ts`
- Create: `organism-guide/index.html`
- Modify: `organism-guide/src/styles.css`

**Interfaces:**
- Consumes: `OrganismGuide`, `RashRuffleOrganismController`, teaching cue values.
- Produces: live specimens; physics sandbox; real-time readouts; layout-state table; gesture guide; `pause`, `reset`, `set_reduced_motion`, `set_user_pause`, `clear_profile`, `pin`, `explain`, `disable adaptation`, `restore`.

- [ ] **Step 1: Write failing tests**

Guide shows four states `61.8:38.2`, `71.8:28.2`, `55:45`, `61.8:38.2`; visual cues plus accessible text; `aria-live` readout; keyboard alternatives; user can pause/reset/override; no silent profiling; no dependence; no dark pattern; no unverified claim; `teaching_cue` optional; `last_heal_code` readout; reduced motion; screen reader. Golden spiral not sole navigation.

- [ ] **Step 2: Run test to verify it fails**

Run actual guide tests; expected no content.

- [ ] **Step 3: Implement minimal interactive guide**

Entertaining but not noisy; diegetic cues fade; calm reading; no infinite animation; no flattery; no fake consciousness; no measured improvement claim. `Ruffle/Rash` optional. Show how organism adapts and teaches user; show user can adjust comfort; no silent irreversible changes. `prefers-reduced-motion`; `prefers-contrast`; `prefers-reduced-transparency` if supported. Not reduce semantic info.

- [ ] **Step 4: Run test to verify it passes**

Run actual tests + a11y check if available + manual keyboard/screen reader + browser smoke. No claims without evidence.

- [ ] **Step 5: Commit** `feat: add interactive living organism guide`.

### Task 11: Full verification + docs + review

**Files:**
- Modify: `organism-core/src/lib.rs`
- Modify: `organism-wasm/src/lib.rs`
- Modify: `organism-guide/src/*`
- Create: `docs/superpowers/plans/...verification.md` if needed

**Interfaces:**
- Consumes: all previous.
- Produces: observed test/lint/type/WASM/browser/privacy/a11y evidence; no `unwrap`; no `unsafe`; no network; no claims not run.

- [ ] **Step 1: Write verification checklist test**

Check `cargo fmt --check`; `cargo check`; `cargo clippy -- -D warnings`; `cargo test`; `cargo test --target wasm32-unknown-unknown` or `wasm-pack test`; `wasm-pack build --target web organism-wasm`; `tsc --noEmit`; actual package test; `pnpm/npm/yarn` actual; `cargo audit` if installed; `npm audit` if applicable; `grep` no `unsafe`, no `unwrap`, no `unwrap!`, no external network; no `TBD`; no unpinned Ruffle/Rash. No invented commands.

- [ ] **Step 2: Run verification**

Run commands; expected outputs recorded. If a tool missing, say missing; not green. `cargo test` native + WASM. Browser tests. a11y. privacy. no claims from user-pasted uncompiled code.

- [ ] **Step 3: Self-review against writing-plans checklist**

Spec coverage; step scan; type consistency; review focus; proportion; no `TBD`; no transcript; no unknown types. Fix inline. Check `WasmOrganismBridge` names; `HealingEvent::Default`; no `lastPointerSpeed` missing; `PhiLayoutState`; `spring_energy`; no 11th slot mismatch.

- [ ] **Step 4: Record build note**

`python3 ~/super-state.py save --dir ... --model ... --phase plan --objective ... --decisions ... --files_changed ... --verification ... --blockers ... --next_move ...`; no secrets; no full transcript. Not executed in planning phase.

- [ ] **Step 5: Commit** `docs: verify living organism guide`.

---

## Self-Review

**1. Spec coverage:** Rust+WASM Ruffle/Rash; pure Rust core; `phi.rs`, `spring.rs`, `healer.rs`, `neural.rs`; `organism-wasm`; TS `organismBridge.ts`; 10-slot telemetry; `WasmOrganismBridge`; `tick_ptr`; `on_pointer_move`; `on_scroll`; `resize`; `lastPointerSpeed`; Ruffle/Rash mount; four layout states; `PHI`; `INV_PHI`; `focus_bias`; `calmness`; `elasticity`; `dwell_sec`; `pointer_speed_norm`; `reversals`; `zoom_depth`; `teaching_cue`; `heal_count`; `last_heal_code`; `phi_step1`; `primary_width`; `focal_x`; `focal_y`; `base_unit`; spiral; edge tension; halo; healing pulse; gesture cues; accessibility; privacy; no consciousness; no silent profiling; reduced motion; reset; no `unsafe`; no `unwrap`; `no_std`/`libm`; `thiserror`; no per-frame alloc core; no zero-GC claim; no AS3 claim; pinned versions; no Flash Player.

**2. Step scan:** no `TBD`; no `appropriate validation`; no unnamed function; no transcript; exact signatures; test names; commands actual. `cargo test` target names must match crate modules; no invented package scripts; inspect actual `package.json`. No huge code bodies.

**3. Type consistency:** `PhiLayoutState`, `HealingEvent`, `HealingReport`, `OrganismError`, `ElasticSpring`, `NeuralAdapter`, `OrganismGuide`, `WasmOrganismBridge`, `OrganismTelemetry`, `PhiLayoutState`, `RashRuffleOrganismController`, `OrganismStageElements`, `StageAdapter`. `lastHealCode` TS = `last_heal_code` Rust; `phiStep1`; `primaryWidth`; `baseUnit`; `teachingCue`; `healCount`; `layoutState`. `tick_ptr` 10 slots. `spring_energy` separate. `lastPointerSpeed`. `dt`. `max_speed=4500`; `dt=0.05`; substep `0.004`; `HealingEvent` codes `0..=5`. No `clearLayers`/`clearFullLayers`.

**4. Review Focus:** five listed; tests added in owning tasks; no empty claim. No reliance on silence.

**5. Proportion:** plan is implementation skeleton, not transcript; no full code dumps; user-pasted code not reproduced; verification explicit.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-12-03-rust-flash-living-organism.md`. Please review the plan. Does it capture what you want, and which execution approach should we use?

- **Subagent-driven** — fresh subagent per task + fresh reviewer + whole-branch review. Recommended because many interfaces across Rust core, WASM, TypeScript, Ruffle/Rash, accessibility, and privacy; mistakes compound. Costs more.
- **Native** — implement task-by-task in this session, one final fresh review. Cheaper/faster; plan carries design.
