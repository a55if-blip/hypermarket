# Organism Motion Redesign Plan (Rust UI/UX)

Date: 2026-12-07 · Repo: ibay-com-mv · Status: Phase 1 complete

## Design language

- **Canon in three layers**: clarity/deference/depth (2013, rooted in the 1987
  HIG book) → fluid-interface physics (WWDC 2018) → the eight principles
  restated June 2026 (Purpose, Agency, Responsibility, Familiarity,
  Flexibility, Simplicity, Craft, Delight) read as **trade-off axes**, not a
  checklist.
- **Physics**: springs over durations; default damping 1.0 / response ~0.4 s;
  bounce only with momentum; animate from the live presentation value; velocity
  handoff; momentum projection d≈0.998; rubber-banding.
- **Accessibility is a first-class signal**: reduced motion, reduced
  transparency, increased contrast are inputs (`MotionPreferences`), never an
  afterthought.
- **Liquid Glass**: regular/clear variants, navigation layer only. The
  demo→backlash→beta-tuning arc is documented; a reported 26.1 "Tinted" option
  stays flagged **single-chain/unverified** until a second source confirms it.
- **Typography**: optical sizes with a continuous 17–28pt variable transition
  (WWDC20), size-specific tracking, Dynamic Type.

## Surface inventory

| Crate / app | UI role | Motion owner |
|---|---|---|
| `organism-core` | spring, phi, neural, orchestrator, healer | `spring.rs` (substrate) |
| `organism-stage` | Flash-based stage (`ruffle`, `rash`) | stage transitions |
| `organism-wasm` | wasm bridge to the guide | event handoff |
| `organism-guide` | HTML/TS guide + wasm pkg | page + component motion |
| `app/` | static Mal.Div marketplace UI | live feed, cards, modals |

## Phases

1. **P1 (done)**: motion substrate in `organism-core/src/spring.rs` —
   `from_response`/`apple_default`, `retarget` (presentation value + velocity),
   `momentum_projection`, `rubber_band`, `step_with_preferences`. 26 unit + 6
   integration tests pass; clippy clean.
2. **P2 (done)**: component inventory per crate + project `DESIGN.md` tokens
   (spacing, type, color, motion), extending `~/.agents/DESIGN.md`.
3. **P3 (in progress)**: per-component redesign in small slices,
   `design-motion-principles` Create mode (e-commerce weighting: Primary
   Jakub · Secondary Emil), with `break-ui` worst-case data checks.
   - Slice 1 (done): `.organism-control` cluster in `organism-guide` — pill
     surfaces, `aria-pressed` state, instant focus ring, press-only transform,
     reduced-motion/transparency/contrast gates, light/dark via `light-dark()`.
     Verified: CSS contract check + 35/35 node tests.
   - Slice 2 (done): atoll SVG + partner nodes in `organism-guide` — hover/selected
     fills, keyboard `:focus-visible` rings, opacity-only node motion, high-contrast
     and reduced-motion gates. Verified: CSS contract check.
   - Slice 3 (done): marketplace live-feed cards in `app/` — 1px hover lift with
     existing easing tokens, `:focus-within` accent ring, whisper close focus ring,
     reduced-motion and high-contrast gates. Verified: CSS contract check.
   - Slice 4 (done): sheets/drawer/modal in `app/` — fixed a real focus-trap
     listener leak (trap now binds once per panel), worst-case text resilience
     (`overflow-wrap:anywhere`, `min-width:0`, ellipsis), and a high-contrast
     scrim/panel gate. Enter motion stays transform/opacity; close stays instant
     (exits are not animated) by design. Verified: `node --check` + CSS contract.

   - Slice 5 (done): hero/live-panel typography in `app/` — `font-optical-sizing:auto`
     for the continuous 17–28pt transition, `text-wrap:balance` on headings,
     `text-wrap:pretty` on prose, live-panel titles with tight tracking and
     wrapping, formula `pre-wrap`, tabular numerals in readouts, and a
     high-contrast text gate. Verified: CSS contract check.

## break-ui log (slice 4)

Worst-case inputs reasoned through: an unbreakable 120-char seller name, emoji
and RTL titles, an empty price, and a missing image. Fixes: wrapping + min-width
on the drawer/modal grid children, title ellipsis, sheet caption wrapping.
Visual rendering was not verified (no browser tool in this session), so this is
static resilience, not a rendered screenshot proof.
4. **P4 (done)**: motion reel in `app/motion-reel/` (HyperFrames HTML→video,
   1920×1080, 30 fps, 10 s) covering the control cluster, atoll selection,
   live card and drawer. `check`: 0 errors, 5 advisory structural warnings.
   Rendered `out.mp4` (10.0 s, 570 KB) verified with ffprobe. Note:
   `remotion-to-hyperframes` had nothing to convert (no Remotion source in the
   repo), so the reel was authored natively with HyperFrames.
5. **P5 (done)**: audit with `design-motion-principles` Audit mode +
   accessibility gate. Verdict: 1 Critical (no drawer/modal exit motion),
   3 Important (non-interruptible keyframe enters, >300 ms card entrance,
   partial reduced-transparency coverage), 4 Opportunities. Dead
   `live-pulse` keyframes removed. HTML report mode available on request;
   rendered inline because this is a headless CLI session.
   - P5 fixes (done): drawer/modal exit motion, state-class transitions,
     300 ms card entrance with stagger cap, reduced-transparency rules, solid
     card tag, wrapping card titles, simplified mono stack. Verified in the
     HyperFrames harness (`app/motion-audit/`): 0 errors.
   - Opportunity landed: wasm now exposes `momentum_projection`,
     `rubber_band_offset` and `default_spring_response`; atoll selection
     transitions opacity only.

## Slice rule

One component or one substrate change per turn, tests first, evidence in the
report. No bulk rewrite of every component in one pass.
