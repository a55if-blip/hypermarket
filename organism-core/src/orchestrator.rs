//! Top-level organism orchestrator and layout state machine.

use crate::error::OrganismError;
use crate::healer::{HealingEvent, HealingReport, heal_organism};
use crate::neural::NeuralAdapter;
use crate::phi::{INV_PHI, PhiLayoutState, compute_phi_split, phi_step, sanitize_clamp};
use crate::spring::ElasticSpring;

/// 10-slot telemetry snapshot plus auxiliary state codes.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct OrganismTelemetry {
    pub focal_x: f64,
    pub focal_y: f64,
    pub primary_width: f64,
    pub base_unit: f64,
    pub phi_step1: f64,
    pub elasticity: f64,
    pub calmness: f64,
    pub teaching_cue: f64,
    pub heal_count: u32,
    pub last_heal_code: u8,
    pub spring_energy: f64,
    pub layout_state_code: u8,
}

/// Orchestrates golden-ratio layout, springs, healing, and bounded adaptation.
#[derive(Debug, Clone)]
pub struct OrganismGuide {
    viewport_w: f64,
    viewport_h: f64,
    focal_x_spring: ElasticSpring,
    focal_y_spring: ElasticSpring,
    neural: NeuralAdapter,
    healing: HealingReport,
    layout_state: PhiLayoutState,
    dwell_sec: f64,
    reversals: f64,
    last_scroll_dir: i8,
    zoom_depth: f64,
    focus_bias: f64,
    reduced_motion: bool,
    user_paused: bool,
    primary_width: f64,
    base_unit: f64,
}

impl OrganismGuide {
    /// Creates a new `OrganismGuide` for the given positive finite viewport dimensions.
    pub fn new(width: f64, height: f64) -> Result<Self, OrganismError> {
        let split = compute_phi_split(width, height, 0.0, PhiLayoutState::SpecimenStage)?;
        let fx = width * INV_PHI;
        let fy = height * (1.0 - INV_PHI);

        Ok(Self {
            viewport_w: width,
            viewport_h: height,
            focal_x_spring: ElasticSpring::new(fx, 140.0, 0.85),
            focal_y_spring: ElasticSpring::new(fy, 140.0, 0.85),
            neural: NeuralAdapter::new(),
            healing: HealingReport::default(),
            layout_state: PhiLayoutState::SpecimenStage,
            dwell_sec: 0.0,
            reversals: 0.0,
            last_scroll_dir: 0,
            zoom_depth: 0.0,
            focus_bias: 0.0,
            reduced_motion: false,
            user_paused: false,
            primary_width: split.primary.w,
            base_unit: split.base_unit,
        })
    }

    /// Updates viewport dimensions, clamping spring targets cleanly inside the new bounds.
    pub fn resize(&mut self, width: f64, height: f64) -> Result<(), OrganismError> {
        let split = compute_phi_split(width, height, self.focus_bias, self.layout_state)?;
        self.viewport_w = width;
        self.viewport_h = height;
        self.primary_width = split.primary.w;
        self.base_unit = split.base_unit;
        self.focal_x_spring.target =
            sanitize_clamp(self.focal_x_spring.target, 0.0, width, width * INV_PHI);
        self.focal_y_spring.target = sanitize_clamp(
            self.focal_y_spring.target,
            0.0,
            height,
            height * (1.0 - INV_PHI),
        );
        Ok(())
    }

    /// Updates spring focal target from pointer coordinates (non-finite ignored).
    pub fn on_pointer_move(&mut self, x: f64, y: f64) {
        if !x.is_finite() || !y.is_finite() {
            return;
        }
        self.focal_x_spring.target =
            sanitize_clamp(x, 0.0, self.viewport_w, self.viewport_w * INV_PHI);
        self.focal_y_spring.target =
            sanitize_clamp(y, 0.0, self.viewport_h, self.viewport_h * (1.0 - INV_PHI));
    }

    /// Tracks scroll direction reversals and bounded zoom depth.
    pub fn on_scroll(&mut self, delta_y: f64) {
        if !delta_y.is_finite() || delta_y == 0.0 {
            return;
        }
        let dir = if delta_y > 0.0 { 1 } else { -1 };
        if self.last_scroll_dir != 0 && self.last_scroll_dir != dir {
            self.reversals = (self.reversals + 1.0).min(20.0);
        }
        self.last_scroll_dir = dir;
        self.zoom_depth = sanitize_clamp(self.zoom_depth + delta_y * 0.001, 0.0, 1.0, 0.0);
    }

    /// Advances organism physics, auto-healing, and bounded adaptation for one frame.
    pub fn tick(&mut self, dt_sec: f64, frame_ms: f64, pointer_speed_norm: f64) {
        let safe_dt = if dt_sec.is_finite() && dt_sec > 0.0 {
            dt_sec.clamp(0.0, 0.05)
        } else {
            0.0
        };
        let safe_speed = sanitize_clamp(pointer_speed_norm, 0.0, 1.0, 0.0);

        if safe_speed < 0.25 {
            self.dwell_sec = (self.dwell_sec + safe_dt).min(120.0);
        } else {
            self.dwell_sec = (self.dwell_sec - safe_dt * 2.0).max(0.0);
        }
        self.reversals = (self.reversals - safe_dt * 0.5).max(0.0);

        if !self.user_paused {
            self.neural.observe_and_adapt(
                self.dwell_sec,
                safe_speed,
                self.reversals,
                self.zoom_depth,
            );
        }

        let eff_elasticity = if self.reduced_motion {
            0.0
        } else {
            self.neural.elasticity()
        };
        let eff_calmness = self.neural.calmness();

        if self.reduced_motion {
            self.focal_x_spring.position = self.focal_x_spring.target;
            self.focal_x_spring.velocity = 0.0;
            self.focal_y_spring.position = self.focal_y_spring.target;
            self.focal_y_spring.velocity = 0.0;
        } else {
            self.focal_x_spring
                .apply_neural_tuning(eff_elasticity, eff_calmness);
            self.focal_y_spring
                .apply_neural_tuning(eff_elasticity, eff_calmness);
            self.focal_x_spring.step(safe_dt);
            self.focal_y_spring.step(safe_dt);
        }

        let ev_x = heal_organism(
            &mut self.focal_x_spring,
            (0.0, self.viewport_w),
            self.base_unit,
            frame_ms,
            16.67,
            &mut self.healing,
        );
        let ev_y = heal_organism(
            &mut self.focal_y_spring,
            (0.0, self.viewport_h),
            self.base_unit,
            frame_ms,
            16.67,
            &mut self.healing,
        );

        let recovery_triggered = matches!(
            ev_x,
            HealingEvent::BoundsSnapped
                | HealingEvent::FrameBudgetRecovered
                | HealingEvent::NonFiniteSanitized
        ) || matches!(
            ev_y,
            HealingEvent::BoundsSnapped
                | HealingEvent::FrameBudgetRecovered
                | HealingEvent::NonFiniteSanitized
        );

        self.layout_state = if recovery_triggered {
            PhiLayoutState::WayfinderRecovery
        } else if self.dwell_sec > 6.0 && safe_speed < 0.25 {
            PhiLayoutState::DeepStudy
        } else if safe_speed > 0.6 || self.reversals >= 3.0 {
            PhiLayoutState::KineticExplorer
        } else {
            PhiLayoutState::SpecimenStage
        };

        self.focus_bias = match self.layout_state {
            PhiLayoutState::DeepStudy => 0.02 * eff_calmness,
            PhiLayoutState::KineticExplorer => -0.02 * eff_elasticity,
            PhiLayoutState::SpecimenStage | PhiLayoutState::WayfinderRecovery => 0.0,
        };

        if let Ok(split) = compute_phi_split(
            self.viewport_w,
            self.viewport_h,
            self.focus_bias,
            self.layout_state,
        ) {
            self.primary_width = split.primary.w;
            self.base_unit = split.base_unit;
        }
    }

    /// Resets organism state, springs, and adapter, recording `HealingEvent::Reset`.
    pub fn reset(&mut self) {
        self.focal_x_spring.reset(self.viewport_w * INV_PHI);
        self.focal_y_spring.reset(self.viewport_h * (1.0 - INV_PHI));
        self.neural.reset();
        self.dwell_sec = 0.0;
        self.reversals = 0.0;
        self.last_scroll_dir = 0;
        self.zoom_depth = 0.0;
        self.focus_bias = 0.0;
        self.layout_state = PhiLayoutState::SpecimenStage;
        self.healing.heal_count = self.healing.heal_count.saturating_add(1);
        self.healing.last_event = HealingEvent::Reset;
        if let Ok(split) = compute_phi_split(
            self.viewport_w,
            self.viewport_h,
            0.0,
            PhiLayoutState::SpecimenStage,
        ) {
            self.primary_width = split.primary.w;
            self.base_unit = split.base_unit;
        }
    }

    pub fn set_reduced_motion(&mut self, enabled: bool) {
        self.reduced_motion = enabled;
    }

    pub fn set_user_pause(&mut self, paused: bool) {
        self.user_paused = paused;
    }

    #[must_use]
    pub const fn layout_state(&self) -> PhiLayoutState {
        self.layout_state
    }

    #[must_use]
    pub const fn focus_bias(&self) -> f64 {
        self.focus_bias
    }

    /// Returns a copyable telemetry snapshot for WASM/UI consumption.
    #[must_use]
    pub fn telemetry(&self) -> OrganismTelemetry {
        let elasticity = if self.reduced_motion {
            0.0
        } else {
            self.neural.elasticity()
        };
        OrganismTelemetry {
            focal_x: self.focal_x_spring.position,
            focal_y: self.focal_y_spring.position,
            primary_width: self.primary_width,
            base_unit: self.base_unit,
            phi_step1: phi_step(self.base_unit, 1),
            elasticity,
            calmness: self.neural.calmness(),
            teaching_cue: self.neural.teaching_cue(),
            heal_count: self.healing.heal_count,
            last_heal_code: self.healing.last_event.code(),
            spring_energy: self.focal_x_spring.kinetic_energy()
                + self.focal_y_spring.kinetic_energy(),
            layout_state_code: self.layout_state.code(),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn orchestrator_transitions_through_all_four_layout_states() {
        let mut guide = OrganismGuide::new(1000.0, 800.0).expect("valid viewport");
        assert_eq!(guide.layout_state(), PhiLayoutState::SpecimenStage);

        // High speed -> KineticExplorer
        guide.tick(0.016, 16.0, 0.9);
        assert_eq!(guide.layout_state(), PhiLayoutState::KineticExplorer);

        // Long dwell + low speed -> DeepStudy
        for _ in 0..160 {
            guide.tick(0.05, 16.0, 0.05);
        }
        assert_eq!(guide.layout_state(), PhiLayoutState::DeepStudy);

        // Frame overrun -> WayfinderRecovery
        guide.tick(0.016, 45.0, 0.1);
        assert_eq!(guide.layout_state(), PhiLayoutState::WayfinderRecovery);
    }

    #[test]
    fn reduced_motion_user_pause_and_reset_work_safely() {
        let mut guide = OrganismGuide::new(1200.0, 900.0).expect("valid viewport");
        guide.set_user_pause(true);
        let initial_calm = guide.telemetry().calmness;
        guide.tick(0.05, 16.0, 0.0);
        assert_eq!(guide.telemetry().calmness, initial_calm);

        guide.set_reduced_motion(true);
        guide.on_pointer_move(300.0, 400.0);
        guide.tick(0.016, 16.0, 0.2);
        let t = guide.telemetry();
        assert_eq!(t.elasticity, 0.0);
        assert_eq!(t.focal_x, 300.0);
        assert_eq!(t.focal_y, 400.0);

        guide.reset();
        let after = guide.telemetry();
        assert_eq!(after.last_heal_code, HealingEvent::Reset.code());
        assert!(after.heal_count >= 1);
    }

    #[test]
    fn non_finite_inputs_never_produce_nan_telemetry() {
        let mut guide = OrganismGuide::new(1000.0, 800.0).expect("valid viewport");
        guide.on_pointer_move(f64::NAN, f64::INFINITY);
        guide.on_scroll(f64::NAN);
        guide.tick(f64::NAN, f64::INFINITY, f64::NAN);
        let t = guide.telemetry();
        assert!(t.focal_x.is_finite());
        assert!(t.focal_y.is_finite());
        assert!(t.primary_width.is_finite());
        assert!(t.base_unit.is_finite());
        assert!(t.phi_step1.is_finite());
        assert!(t.spring_energy.is_finite());
    }
}
