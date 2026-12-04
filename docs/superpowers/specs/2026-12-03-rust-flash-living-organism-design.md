# Rust + Flash Living-Organism Design Guide

**Status:** approved design draft; implementation not started.

## Chosen approach

Pure Rust/WASM organism + pluggable skin engines. `organism-core` owns pure state, golden-ratio layout, springs, auto-healing, and on-device bounded adaptation. `organism-wasm` is a thin `wasm-bindgen` shell. `organism-stage` adapts Ruffle/Rash. `organism-guide` renders interactive specimens, diegetic teaching cues, user controls, and accessible text readouts.

Rust → `wasm32-unknown-unknown`; optional Ruffle for SWF; optional Rash for Flash-style SVG/timeline. Flash is not the app core. No Flash Player; no claim of 100% AS3; no external round trips; no silent profiling; no real consciousness; no `unsafe`; no production `unwrap`; no irreversible auto-changes.

## Constraints

- `PHI = 1.618033988749895`, `INV_PHI = 0.618033988749895`, `COMPLEMENT = 0.381966011250105`.
- Specimen Stage: 61.8:38.2. Deep Study: 71.8:28.2. Kinetic Explorer: 55:45. Wayfinder/Recovery: 61.8:38.2.
- Golden-ratio purity yields to readability, WCAG contrast, keyboard, screen reader, hit target, zoom, RTL, reduced motion, localization.
- Springs finite; semi-implicit Euler; stable substeps; clamp `dt`; sanitize NaN/Inf before `clamp`; no infinite animation; reduced-motion variant.
- Auto-heal sanitizes, clamps, resets, reports; no hiding errors; no silent failure.
- On-device bounded policy adapter; no raw keystrokes/content/identity/credentials; no sensitive-trait inference; user inspect/pause/reset/override; optional versioned persistence.
- No per-frame heap allocation in `organism-core`; no end-to-end zero-GC claim.
- `no_std` + `libm` vs `std`; `Result`; `thiserror`/`anyhow`; no `unsafe`; minimal `pub`.
- Ruffle/Rash pinned; isolated; no trusted SWF messages; no secrets; no external network by default; CSP/COOP/COEP/COEP checks; WebGL fallback.
- Current versions not assumed; search showed conflicting Ruffle versions; pin before implementation.

## User-added visual/teaching requirements

Four layout states; golden spiral waypoint thread; edge tension hairline; spring-energy halo; homeostatic pulse; gesture cues for hover, flick, reversals, zoom, edge drag; `focus_bias`, `calmness`, `elasticity`, `dwell_sec`, `pointer_speed_norm`, `reversals`, `zoom_depth`, `teaching_cue`, `heal_count`, `last_heal_code`, `phi_step1`, `primary_width`, `focal_x`, `focal_y`, `base_unit`.

TypeScript bridge `src/organismBridge.ts`; `WasmOrganismBridge`; `tick_ptr` 10-slot telemetry; `on_pointer_move`; `on_scroll`; `resize`; Ruffle/Rash stage; SVG/DOM diegetic cues. Accept supplied bridge in spirit, but correct unsafe/missing-data issues and don't claim unverified APIs.
