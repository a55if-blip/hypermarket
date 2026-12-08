# Spatial Integration Plan: `atolls.geojson` + `organism-*` (4-Level LOD)

**Status:** Draft plan (ready after `organism-core` Tasks 2–6 test verification)
**Source Data:** `logistics-network/data/atolls.geojson` (5 verified polygons: `AA` Alifu Alifu `MV008`, `ADh` Alifu Dhaalu `MV020`, `Greater_Male` Male `MV021`, `K` Kaafu `MV009`, `V` Vaavu `MV010`; OCHA COD-AB v02 / OneMap attribution). `Maldives-Atoll-Map.pdf` is absent and not used.

## Architecture & Constraints

- **No invented geography:** Only render/project the 5 atolls present in `atolls.geojson` (or explicitly label other atolls as unmapped until verified GeoJSON is added).
- **Pure core separation:** Keep `organism-core` free of GeoJSON parsing or host I/O. Add only pure, finite bounding-box projection helpers (`lon/lat -> Rect`) if needed, or project in `organism-guide` TypeScript and drive focal targets via `WasmOrganismBridge.on_pointer_move`.
- **4-Level Progressive Spatial View:**
  1. **Level 1 (Macro Atoll Envelope):** Normalized bounding box of the 5 `atolls.geojson` polygons inside `PhiSplit.primary`.
  2. **Level 2 (Atoll Selection & Hover):** Individual clickable/keyboard-focusable atoll polygons (`AA`, `ADh`, `Greater_Male`, `K`, `V`) with >= 44 CSS px hit targets and `aria-label` names/pcodes.
  3. **Level 3 (Logistics & Ferry Overlay):** Optional overlay of `logistics-network/data/routes.geojson` and `stops.json` tied to `organism-guide` calmness/elasticity CSS custom properties.
  4. **Level 4 (Focal Waypoint & Telemetry):** `OrganismTelemetry` (`focal_x`, `focal_y`, `phi_step1`, `teaching_cue`, `last_heal_code`) rendered as an `aria-hidden` SVG halo paired with an `aria-live` accessible text readout.
- **Accessibility & Motion:** Reduced-motion snaps focal/camera transitions immediately; keyboard navigation cycles through the 5 atolls independently of pointer gestures.

## Next Implementation Steps

1. Verify `organism-core` (Tasks 2–6) with `cargo test -p organism-core`, `cargo clippy -p organism-core -- -D warnings`, and `cargo fmt --check`.
2. Implement Task 7 (`organism-wasm::WasmOrganismBridge`) and Task 8 (`organism-guide/src/organismBridge.ts`).
3. Add a pure `atollsLayer.ts` loader/projector in `organism-guide` reading `logistics-network/data/atolls.geojson` with attribution preserved and accessible keyboard/screen-reader parity.
