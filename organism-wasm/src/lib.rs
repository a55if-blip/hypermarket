//! `organism-wasm`: thin `wasm-bindgen` shell exposing `organism-core` to WebAssembly.
//!
//! No `unsafe`, no production `unwrap`, no trusted messages, no secrets,
//! and no external network by default.

#![forbid(unsafe_code)]

use organism_core::orchestrator::{OrganismGuide, OrganismTelemetry};
use organism_core::partner::{
    PartnerDashboardSummary, PartnerProperty, PartnerStatus, project_lon_lat,
    summarize_partner_dashboard,
};
use organism_core::spring::{DEFAULT_RESPONSE, MAX_SPEED};
use wasm_bindgen::prelude::*;

/// Number of `f64` telemetry slots exposed via `tick_ptr`.
pub const TELEMETRY_SLOTS: usize = 10;

/// Thin WASM bridge over `OrganismGuide`.
#[wasm_bindgen]
pub struct WasmOrganismBridge {
    guide: OrganismGuide,
    telemetry_buf: [f64; TELEMETRY_SLOTS],
    last_telemetry: OrganismTelemetry,
}

#[wasm_bindgen]
impl WasmOrganismBridge {
    /// Creates a new `WasmOrganismBridge` for the given positive finite viewport size.
    #[wasm_bindgen(constructor)]
    pub fn new(width: f64, height: f64) -> Result<Self, JsValue> {
        let guide =
            OrganismGuide::new(width, height).map_err(|err| JsValue::from_str(&err.to_string()))?;
        let last_telemetry = guide.telemetry();
        let mut bridge = Self {
            guide,
            telemetry_buf: [0.0; TELEMETRY_SLOTS],
            last_telemetry,
        };
        bridge.sync_telemetry_buf();
        Ok(bridge)
    }

    /// Updates viewport dimensions.
    pub fn resize(&mut self, width: f64, height: f64) -> Result<(), JsValue> {
        self.guide
            .resize(width, height)
            .map_err(|err| JsValue::from_str(&err.to_string()))?;
        self.last_telemetry = self.guide.telemetry();
        self.sync_telemetry_buf();
        Ok(())
    }

    /// Updates focal target from pointer coordinates.
    pub fn on_pointer_move(&mut self, x: f64, y: f64) {
        self.guide.on_pointer_move(x, y);
    }

    /// Tracks scroll direction reversals and bounded zoom depth.
    pub fn on_scroll(&mut self, delta_y: f64) {
        self.guide.on_scroll(delta_y);
    }

    /// Advances the organism one frame and returns the pointer (`usize`) to the
    /// 10-slot `[f64; 10]` telemetry buffer in linear memory.
    pub fn tick_ptr(&mut self, dt_sec: f64, frame_ms: f64, pointer_speed_px_s: f64) -> usize {
        let speed_norm = if pointer_speed_px_s.is_finite() && pointer_speed_px_s > 0.0 {
            (pointer_speed_px_s / MAX_SPEED).clamp(0.0, 1.0)
        } else {
            0.0
        };
        self.guide.tick(dt_sec, frame_ms, speed_norm);
        self.last_telemetry = self.guide.telemetry();
        self.sync_telemetry_buf();
        self.telemetry_buf.as_ptr() as usize
    }

    /// Returns total spring kinetic energy (`0.5 * (vx^2 + vy^2)`).
    #[must_use]
    pub fn spring_energy(&self) -> f64 {
        self.last_telemetry.spring_energy
    }

    /// Returns the most recent `HealingEvent` code (`0..=5`).
    #[must_use]
    pub fn last_heal_code(&self) -> u8 {
        self.last_telemetry.last_heal_code
    }

    /// Returns the current `PhiLayoutState` code (`0..=3`).
    #[must_use]
    pub fn layout_state_code(&self) -> u8 {
        self.last_telemetry.layout_state_code
    }

    /// Resets organism physics, bounded adapter, and layout state.
    pub fn reset(&mut self) {
        self.guide.reset();
        self.last_telemetry = self.guide.telemetry();
        self.sync_telemetry_buf();
    }

    /// Enables or disables reduced-motion mode.
    pub fn set_reduced_motion(&mut self, enabled: bool) {
        self.guide.set_reduced_motion(enabled);
    }

    /// Pauses or resumes on-device bounded adaptation.
    pub fn set_user_pause(&mut self, paused: bool) {
        self.guide.set_user_pause(paused);
    }

    /// Clears the local bounded adaptation profile (no sensitive data stored).
    pub fn clear_profile(&mut self) {
        self.reset();
    }
}

/// Projects a momentum coast for a position/velocity (px, px/s) at a
/// per-millisecond deceleration rate (0.998 normal). Mirrors `organism-core`.
#[wasm_bindgen]
#[must_use]
pub fn momentum_projection(position: f64, velocity: f64, deceleration_rate: f64) -> f64 {
    organism_core::spring::project_momentum(position, velocity, deceleration_rate)
}

/// Applies Apple-style rubber-band resistance to an overscroll offset.
#[wasm_bindgen]
#[must_use]
pub fn rubber_band_offset(offset: f64, dimension: f64, constant: f64) -> f64 {
    organism_core::spring::rubber_band(offset, dimension, constant)
}

/// Default spring response in seconds (critically damped platform default).
#[wasm_bindgen]
#[must_use]
pub fn default_spring_response() -> f64 {
    DEFAULT_RESPONSE
}

impl WasmOrganismBridge {
    /// Returns a read-only slice view of the 10-slot telemetry buffer for native tests.
    #[must_use]
    pub fn telemetry_slice(&self) -> &[f64; TELEMETRY_SLOTS] {
        &self.telemetry_buf
    }

    fn sync_telemetry_buf(&mut self) {
        let t = self.last_telemetry;
        self.telemetry_buf[0] = t.focal_x;
        self.telemetry_buf[1] = t.focal_y;
        self.telemetry_buf[2] = t.primary_width;
        self.telemetry_buf[3] = t.base_unit;
        self.telemetry_buf[4] = t.phi_step1;
        self.telemetry_buf[5] = t.elasticity;
        self.telemetry_buf[6] = t.calmness;
        self.telemetry_buf[7] = t.teaching_cue;
        self.telemetry_buf[8] = f64::from(t.heal_count);
        self.telemetry_buf[9] = f64::from(t.last_heal_code);
    }
}

/// Rust-backed partner property registry and dashboard aggregator exposed to WASM.
#[wasm_bindgen]
pub struct PartnerDashboardBridge {
    properties: Vec<PartnerProperty>,
    selected_atoll: String,
    summary: PartnerDashboardSummary,
}

impl Default for PartnerDashboardBridge {
    fn default() -> Self {
        Self::new()
    }
}

#[wasm_bindgen]
impl PartnerDashboardBridge {
    /// Creates an empty partner dashboard registry.
    #[wasm_bindgen(constructor)]
    #[must_use]
    pub fn new() -> Self {
        Self {
            properties: Vec::new(),
            selected_atoll: String::new(),
            summary: PartnerDashboardSummary::default(),
        }
    }

    /// Clears all partner properties and resets selection.
    pub fn clear(&mut self) {
        self.properties.clear();
        self.selected_atoll.clear();
        self.summary = PartnerDashboardSummary::default();
    }

    /// Registers a partner property/island node (`avg_listed_mvr` may be `NaN` when unlisted).
    #[allow(clippy::too_many_arguments)]
    pub fn add_property(
        &mut self,
        id: u32,
        atoll_code: &str,
        lat: f64,
        lon: f64,
        listed_offers: u32,
        unlisted_offers: u32,
        avg_listed_mvr: f64,
        status_code: u8,
    ) -> Result<(), JsValue> {
        let avg = if avg_listed_mvr.is_finite() {
            Some(avg_listed_mvr)
        } else {
            None
        };
        let prop = PartnerProperty::new(
            id,
            atoll_code,
            lat,
            lon,
            listed_offers,
            unlisted_offers,
            avg,
            PartnerStatus::from_code(status_code),
        )
        .map_err(|err| JsValue::from_str(&err.to_string()))?;
        self.properties.push(prop);
        self.summary = summarize_partner_dashboard(&self.properties, &self.selected_atoll);
        Ok(())
    }

    /// Selects an atoll code filter (`""` for all atolls) and recomputes dashboard metrics.
    pub fn select_atoll(&mut self, atoll_code: &str) {
        self.selected_atoll = atoll_code.trim().to_owned();
        self.summary = summarize_partner_dashboard(&self.properties, &self.selected_atoll);
    }

    /// Projects `(lon, lat)` to SVG X coordinate via `organism-core::partner::project_lon_lat`.
    #[allow(clippy::too_many_arguments)]
    pub fn project_x(
        &self,
        lon: f64,
        lat: f64,
        min_lon: f64,
        max_lon: f64,
        min_lat: f64,
        max_lat: f64,
        width: f64,
        height: f64,
        padding: f64,
    ) -> Result<f64, JsValue> {
        project_lon_lat(
            lon, lat, min_lon, max_lon, min_lat, max_lat, width, height, padding,
        )
        .map(|(x, _)| x)
        .map_err(|err| JsValue::from_str(&err.to_string()))
    }

    /// Projects `(lon, lat)` to SVG Y coordinate via `organism-core::partner::project_lon_lat`.
    #[allow(clippy::too_many_arguments)]
    pub fn project_y(
        &self,
        lon: f64,
        lat: f64,
        min_lon: f64,
        max_lon: f64,
        min_lat: f64,
        max_lat: f64,
        width: f64,
        height: f64,
        padding: f64,
    ) -> Result<f64, JsValue> {
        project_lon_lat(
            lon, lat, min_lon, max_lon, min_lat, max_lat, width, height, padding,
        )
        .map(|(_, y)| y)
        .map_err(|err| JsValue::from_str(&err.to_string()))
    }

    #[must_use]
    pub fn total_properties(&self) -> u32 {
        self.summary.total_properties
    }

    #[must_use]
    pub fn active_properties(&self) -> u32 {
        self.summary.active_properties
    }

    #[must_use]
    pub fn selected_atoll_properties(&self) -> u32 {
        self.summary.selected_atoll_properties
    }

    #[must_use]
    pub fn total_listed_offers(&self) -> u32 {
        self.summary.total_listed_offers
    }

    #[must_use]
    pub fn total_unlisted_offers(&self) -> u32 {
        self.summary.total_unlisted_offers
    }

    /// Returns mean listed MVR, or `f64::NAN` when no listed offers exist (never fabricates 0).
    #[must_use]
    pub fn mean_listed_mvr(&self) -> f64 {
        self.summary.mean_listed_mvr.unwrap_or(f64::NAN)
    }
}
