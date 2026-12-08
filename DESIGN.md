---
name: ibay-com-mv-design-context
status: active
scope: project
overrides: ~/.agents/DESIGN.md
tokens:
  color.bg: "#ffffff"
  color.surface: "#f2f2f7"
  color.text: "#1d1d1f"
  color.text-2: "#3a3a3c"
  color.muted: "#5a5a60"
  color.line: "#d8d8de"
  color.line-soft: "#ececf1"
  color.accent: "#0071e3"
  color.accent-deep: "#0058b0"
  color.accent-soft: "#eaf3fe"
  color.positive: "#157347"
  color.positive-soft: "#e6f4ee"
  color.danger: "#bf3f32"
  font.ui: "-apple-system, BlinkMacSystemFont, 'SF Pro Display', 'SF Pro Text', Inter, 'Helvetica Neue', system-ui, sans-serif"
  font.mono: "ui-monospace, 'SF Mono', Menlo, monospace"
  radius.md: "18px"
  radius.sm: "12px"
  space.unit: "4px"
  space.gutter: "24px"
  space.phi-base: "12px"
  layout.wrap: "1180px"
  motion.spring.response: "0.4s"
  motion.spring.damping: "1.0"
  motion.deceleration: "0.998"
  motion.rubber-band: "0.55"
  motion.css.fast: "180ms"
  motion.css.normal: "350ms"
  motion.css.slow: "600ms"
  motion.css.stagger: "80ms"
---

# DESIGN.md — ibay-com-mv (project context)

Extends `~/.agents/DESIGN.md`; this project's tokens win where they overlap.
Sources of truth: `app/assets/styles.css`, `organism-guide/src/styles.css`,
`organism-core/src/spring.rs`.

## 1. Design canon (three layers)

1. **Clarity, deference, depth** (2013 HIG, rooted in the 1987 book): the
   content leads; chrome recedes; depth is used only when it explains state.
2. **Fluid-interface physics** (WWDC 2018): springs over durations, continuity
   from the live presentation value, velocity handoff, momentum projection,
   rubber-banding.
3. **Eight principles, June 2026 HIG** (Purpose, Agency, Responsibility,
   Familiarity, Flexibility, Simplicity, Craft, Delight) read as **trade-off
   axes** for this marketplace, never as a checklist. Weighting for e-commerce:
   **Primary Jakub (production polish) · Secondary Emil (restraint)**.

## 2. Color semantics

- Light marketplace surface is the default (`color-scheme: light`): white bg,
  `#f2f2f7` tinted sections, near-black ink, one blue accent for interactive
  and focus states.
- Green = positive/available, vermilion = danger/blocked; color never carries
  meaning alone (pair with text or an icon).
- The organism guide is `light dark`; it may follow the system scheme but keeps
  the same semantic roles.

## 3. Typography

- SF Pro via the system stack; body 16px/1.5.
- Display headings use tight tracking (`-0.04em`) and optical sizing: a
  **continuous 17–28pt variable transition** (WWDC20) rather than stepped cuts,
  with size-specific tracking.
- Dynamic Type: respect the user's size; all targets ≥44px
  (`--organism-min-target`).
- Code, model output and commands: monospace 13px.

## 4. Spacing, radii, elevation

- 4px base unit; 24px gutters; 1180px content wrap.
- Guide layout uses the φ base unit (12px) and φ step (~19.42px).
- Radii 18px (cards/sheets) and 12px (small surfaces); two shadow levels from
  `--sh` / `--sh-lg`; no shadows on text.

## 5. Motion

Springs first, durations only where a spring cannot run (pure CSS):

- Default spring: **response 0.4s, damping fraction 1.0** (critically damped).
  Bounce (`damping < 1`) only when the gesture carries momentum.
- Animate from the **live presentation value**; never restart from the logical
  origin. Velocity hands off across retargets (`ElasticSpring::retarget`).
- Momentum projection uses per-ms deceleration **0.998** (normal); overscroll
  compresses via **rubber-banding c=0.55**.
- CSS fallback tokens: `--fast .18s`, `--normal .35s`, `--slow .6s`,
  `--stagger .08s`, easing `cubic-bezier(.22,1,.36,1)`.
- Frequency gate: keyboard-initiated and 100s/day interactions get no motion.
- No idle animation; streaming content is the only continuous motion.
- Animate `transform`/`opacity`/`filter` only.

## 6. Accessibility signals (first-class)

`MotionPreferences { reduce_motion, reduce_transparency, increase_contrast }`
is an input to the Rust motion core: reduced motion snaps to the target with
zero velocity (cross-fade instead of travel); reduced transparency forces
opaque surfaces; increased contrast strengthens borders and text. Every
component ships these in the same change.

## 7. Liquid Glass policy

Regular/clear variants are for the **navigation layer only** (bars, sheets,
menus) — never for content cards. Legibility beats craft/delight when they
collide. A reported iOS 26.1 "Tinted" option stays **single-chain/unverified**
until a second source confirms it.

## 8. Component inventory

| Surface | Components | Motion owner |
|---|---|---|
| `app/` marketplace | header/nav, hero, live-hero, live-feed section, live layout panels, 3-layer sheets, drawer, modal, buttons (primary/ghost/block), footer | CSS tokens + live-feed ranking |
| `organism-guide/` | stage, primary/secondary panes, controls, atolls SVG layer, rash overlay, dashboard metrics, skip link | TS + wasm bridge |
| `organism-stage/` | `RuffleStageAdapter`, `RashStageAdapter`, `AccessibilitySettings`, local-SWF URL validation | Rust |
| `organism-wasm/` | `WasmOrganismBridge` (pointer/scroll/tick/spring energy/layout state/reduced motion/pause), `PartnerDashboardBridge` | Rust → JS |
| `organism-core/` | `spring`, `phi`, `neural`, `orchestrator`, `healer`, `partner` | Rust substrate |
| `live-commerce/` | room state, escrow bridge, SQLite store, SSE server | Python |

## 9. Open items

- Confirm the 26.1 "Tinted" claim with a second source before documenting it as fact.
- Finish per-component motion specs (Phase 3) and the HyperFrames reel (Phase 4).
- Audit pass (Phase 5) must include worst-case data (`break-ui`) and the
  reduced-motion/transparency/contrast gates.
