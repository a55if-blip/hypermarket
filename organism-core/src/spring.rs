//! Semi-implicit Euler elastic spring-damper with finite-input guarantees.

use crate::phi::sanitize_clamp;

/// Maximum allowed spring velocity in logical px/s.
pub const MAX_SPEED: f64 = 4500.0;
/// Minimum spring stiffness.
pub const MIN_STIFFNESS: f64 = 60.0;
/// Maximum spring stiffness.
pub const MAX_STIFFNESS: f64 = 260.0;
/// Minimum damping ratio.
pub const MIN_DAMPING_RATIO: f64 = 0.45;
/// Maximum damping ratio.
pub const MAX_DAMPING_RATIO: f64 = 1.15;
/// Maximum frame delta time accepted per `step` call (seconds).
pub const MAX_DT: f64 = 0.05;
/// Maximum integration substep size (seconds).
pub const MAX_SUBSTEP: f64 = 0.004;
/// Maximum number of substeps per `step` call.
pub const MAX_SUBSTEPS: usize = 16;
/// Default settle response in seconds (Apple-style spring, critically damped).
pub const DEFAULT_RESPONSE: f64 = 0.4;
/// Default damping fraction: 1.0 is critically damped (no bounce).
pub const DEFAULT_DAMPING_FRACTION: f64 = 1.0;
/// Per-millisecond deceleration rate for momentum projection (normal scroll).
pub const DEFAULT_DECELERATION_RATE: f64 = 0.998;
/// Apple's rubber-band resistance constant.
pub const RUBBER_BAND_CONSTANT: f64 = 0.55;

/// User accessibility preferences that motion must honour as first-class signals.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct MotionPreferences {
    pub reduce_motion: bool,
    pub reduce_transparency: bool,
    pub increase_contrast: bool,
}

/// Bounded 1D elastic spring-damper.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ElasticSpring {
    pub position: f64,
    pub velocity: f64,
    pub target: f64,
    pub stiffness: f64,
    pub damping: f64,
    pub max_speed: f64,
}

impl ElasticSpring {
    /// Creates a new spring at `initial` with clamped `stiffness` and `damping`.
    #[must_use]
    pub fn new(initial: f64, stiffness: f64, damping: f64) -> Self {
        let pos = if initial.is_finite() { initial } else { 0.0 };
        Self {
            position: pos,
            velocity: 0.0,
            target: pos,
            stiffness: sanitize_clamp(stiffness, MIN_STIFFNESS, MAX_STIFFNESS, 140.0),
            damping: sanitize_clamp(damping, MIN_DAMPING_RATIO, MAX_DAMPING_RATIO, 0.85),
            max_speed: MAX_SPEED,
        }
    }

    /// Builds a spring from Apple-style `response` (seconds) and `damping_fraction`
    /// (1.0 = critically damped, no bounce; < 1.0 only when momentum justifies it).
    ///
    /// `stiffness = (2π / response)^2`, clamped to this crate's safe envelope, so a
    /// very fast response saturates at `MAX_STIFFNESS` instead of going unstable.
    #[must_use]
    pub fn from_response(initial: f64, response: f64, damping_fraction: f64) -> Self {
        let response = sanitize_clamp(response, 0.05, 10.0, DEFAULT_RESPONSE);
        let omega = std::f64::consts::TAU / response;
        let stiffness = omega * omega;
        let mut spring = Self::new(initial, stiffness, damping_fraction);
        // Re-derive the effective response after clamping for callers that care.
        spring.stiffness = sanitize_clamp(stiffness, MIN_STIFFNESS, MAX_STIFFNESS, 140.0);
        spring
    }

    /// The platform default: critically damped, ~0.4 s response.
    #[must_use]
    pub fn apple_default(initial: f64) -> Self {
        Self::from_response(initial, DEFAULT_RESPONSE, DEFAULT_DAMPING_FRACTION)
    }

    /// Maps normalized `elasticity` and `calmness` in `[0, 1]` to bounded spring parameters.
    pub fn apply_neural_tuning(&mut self, elasticity: f64, calmness: f64) {
        let e = sanitize_clamp(elasticity, 0.0, 1.0, 0.5);
        let c = sanitize_clamp(calmness, 0.0, 1.0, 0.5);
        self.stiffness = MIN_STIFFNESS + e * (MAX_STIFFNESS - MIN_STIFFNESS);
        self.damping = MIN_DAMPING_RATIO + c * (MAX_DAMPING_RATIO - MIN_DAMPING_RATIO);
    }

    /// Advances the spring by `dt` seconds using semi-implicit Euler substeps.
    /// Non-finite or non-positive `dt` is a safe no-op.
    pub fn step(&mut self, dt: f64) {
        if !dt.is_finite() || dt <= 0.0 || !self.is_finite() {
            return;
        }
        let dt_clamped = dt.clamp(0.0, MAX_DT);
        let raw_steps = (dt_clamped / MAX_SUBSTEP).ceil();
        let steps = if raw_steps.is_finite() && raw_steps >= 1.0 {
            (raw_steps as usize).clamp(1, MAX_SUBSTEPS)
        } else {
            1
        };
        let h = dt_clamped / (steps as f64);
        let omega = self.stiffness.sqrt();
        let speed_cap = sanitize_clamp(self.max_speed, 1.0, MAX_SPEED, MAX_SPEED);

        for _ in 0..steps {
            let accel = -self.stiffness * (self.position - self.target)
                - 2.0 * self.damping * omega * self.velocity;
            self.velocity = sanitize_clamp(self.velocity + accel * h, -speed_cap, speed_cap, 0.0);
            self.position += self.velocity * h;
        }
    }

    /// Sets a new target while keeping the live presentation position and velocity
    /// (animate from where the user actually sees it, with velocity handoff).
    pub fn retarget(&mut self, target: f64) {
        if target.is_finite() {
            self.target = target;
        }
    }

    /// Accessibility-aware step: reduced motion snaps to the target with no
    /// spatial animation (callers should cross-fade instead); otherwise physics.
    pub fn step_with_preferences(&mut self, dt: f64, prefs: MotionPreferences) {
        if prefs.reduce_motion {
            if self.target.is_finite() {
                self.position = self.target;
            }
            self.velocity = 0.0;
            return;
        }
        self.step(dt);
    }

    /// Where the spring would coast to under momentum, for a per-millisecond
    /// deceleration rate (0.998 normal, 0.99 fast). Invalid rates return the
    /// current position.
    #[must_use]
    pub fn momentum_projection(&self, deceleration_rate: f64) -> f64 {
        project_momentum(self.position, self.velocity, deceleration_rate)
    }

    /// Applies an instantaneous bounded velocity impulse. Non-finite inputs are ignored.
    pub fn impulse(&mut self, delta_v: f64) {
        if !delta_v.is_finite() || !self.velocity.is_finite() {
            return;
        }
        let speed_cap = sanitize_clamp(self.max_speed, 1.0, MAX_SPEED, MAX_SPEED);
        self.velocity = sanitize_clamp(self.velocity + delta_v, -speed_cap, speed_cap, 0.0);
    }

    /// Returns `0.5 * velocity^2`.
    #[must_use]
    pub fn kinetic_energy(&self) -> f64 {
        0.5 * self.velocity * self.velocity
    }

    /// Resets position and target to `value` (or `0.0` if non-finite) with zero velocity.
    pub fn reset(&mut self, value: f64) {
        let safe = if value.is_finite() { value } else { 0.0 };
        self.position = safe;
        self.target = safe;
        self.velocity = 0.0;
    }

    /// Returns true if all spring fields are finite.
    #[must_use]
    pub fn is_finite(&self) -> bool {
        self.position.is_finite()
            && self.velocity.is_finite()
            && self.target.is_finite()
            && self.stiffness.is_finite()
            && self.damping.is_finite()
            && self.max_speed.is_finite()
    }
}

/// Projects where a coasting position ends under a per-millisecond deceleration
/// rate (0.998 normal, 0.99 fast). Invalid or non-finite inputs return the
/// finite `position` (or `0.0`) unchanged.
#[must_use]
pub fn project_momentum(position: f64, velocity: f64, deceleration_rate: f64) -> f64 {
    if !position.is_finite() {
        return 0.0;
    }
    if !velocity.is_finite()
        || !deceleration_rate.is_finite()
        || !(0.9..=0.9999).contains(&deceleration_rate)
    {
        return position;
    }
    let decay = -1000.0 * deceleration_rate.ln();
    if !decay.is_finite() || decay <= 0.0 {
        return position;
    }
    let projected = position + velocity / decay;
    if projected.is_finite() { projected } else { position }
}

/// Apple's rubber-band resistance: overscroll `offset` past a `dimension`-sized
/// bound compresses asymptotically instead of moving 1:1. Sign is preserved and
/// an invalid dimension yields zero travel.
#[must_use]
pub fn rubber_band(offset: f64, dimension: f64, constant: f64) -> f64 {
    if !offset.is_finite() || !dimension.is_finite() || dimension <= 0.0 {
        return 0.0;
    }
    let c = sanitize_clamp(constant, 0.0, 1.0, RUBBER_BAND_CONSTANT);
    let sign = if offset < 0.0 { -1.0 } else { 1.0 };
    let x = offset.abs();
    sign * (1.0 - 1.0 / (x * c / dimension + 1.0)) * dimension
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn spring_converges_to_target_with_semi_implicit_euler() {
        let mut s = ElasticSpring::new(0.0, 180.0, 0.9);
        s.target = 100.0;
        for _ in 0..120 {
            s.step(1.0 / 60.0);
        }
        assert!(s.is_finite());
        assert!((s.position - 100.0).abs() < 0.5);
        assert!(s.velocity.abs() < 1.0);
    }

    #[test]
    fn non_finite_and_zero_dt_are_safe_noops() {
        let mut s = ElasticSpring::new(42.0, 120.0, 0.8);
        s.target = 100.0;
        let before = s;
        s.step(0.0);
        assert_eq!(s, before);
        s.step(-0.1);
        assert_eq!(s, before);
        s.step(f64::NAN);
        assert_eq!(s, before);
        s.step(f64::INFINITY);
        assert_eq!(s, before);
    }

    #[test]
    fn huge_dt_is_clamped_and_stays_finite() {
        let mut s = ElasticSpring::new(0.0, 260.0, 0.45);
        s.target = 500.0;
        s.step(1000.0);
        assert!(s.is_finite());
        assert!(s.velocity.abs() <= MAX_SPEED);
    }

    #[test]
    fn neural_tuning_and_impulse_sanitize_inputs() {
        let mut s = ElasticSpring::new(0.0, 100.0, 0.7);
        s.apply_neural_tuning(f64::NAN, f64::INFINITY);
        assert!(s.is_finite());
        assert!((MIN_STIFFNESS..=MAX_STIFFNESS).contains(&s.stiffness));
        assert!((MIN_DAMPING_RATIO..=MAX_DAMPING_RATIO).contains(&s.damping));

        s.impulse(f64::NAN);
        assert_eq!(s.velocity, 0.0);
        s.impulse(999_999.0);
        assert_eq!(s.velocity, MAX_SPEED);
        assert!((s.kinetic_energy() - 0.5 * MAX_SPEED * MAX_SPEED).abs() < 1e-6);

        s.reset(f64::NAN);
        assert_eq!(s.position, 0.0);
        assert_eq!(s.target, 0.0);
        assert_eq!(s.velocity, 0.0);
    }

    #[test]
    fn response_based_spring_matches_physics_and_converges() {
        let mut s = ElasticSpring::from_response(0.0, DEFAULT_RESPONSE, DEFAULT_DAMPING_FRACTION);
        let expected = (std::f64::consts::TAU / DEFAULT_RESPONSE).powi(2);
        assert!((s.stiffness - expected).abs() < 1e-9);
        assert_eq!(s.damping, DEFAULT_DAMPING_FRACTION);
        s.retarget(100.0);
        for _ in 0..120 {
            s.step(1.0 / 60.0);
        }
        assert!((s.position - 100.0).abs() < 0.5, "position {}", s.position);
    }

    #[test]
    fn very_fast_response_saturates_at_safe_stiffness() {
        let s = ElasticSpring::from_response(0.0, 0.01, 1.0);
        assert_eq!(s.stiffness, MAX_STIFFNESS);
    }

    #[test]
    fn retarget_keeps_presentation_value_and_velocity() {
        let mut s = ElasticSpring::new(0.0, 180.0, 0.9);
        s.target = 100.0;
        for _ in 0..10 {
            s.step(1.0 / 60.0);
        }
        let (position, velocity) = (s.position, s.velocity);
        s.retarget(500.0);
        assert_eq!((s.position, s.velocity), (position, velocity));
        s.retarget(f64::NAN);
        assert_eq!(s.target, 500.0);
    }

    #[test]
    fn reduced_motion_snaps_while_default_still_moves() {
        let prefs = MotionPreferences {
            reduce_motion: true,
            ..MotionPreferences::default()
        };
        let mut s = ElasticSpring::apple_default(0.0);
        s.retarget(100.0);
        s.step_with_preferences(1.0 / 60.0, prefs);
        assert_eq!((s.position, s.velocity), (100.0, 0.0));

        let mut s = ElasticSpring::apple_default(0.0);
        s.retarget(100.0);
        s.step_with_preferences(1.0 / 60.0, MotionPreferences::default());
        assert!(s.position > 0.0 && s.position < 100.0);
    }

    #[test]
    fn momentum_projection_coasts_and_rejects_bad_rates() {
        let mut s = ElasticSpring::new(0.0, 180.0, 0.9);
        s.impulse(1000.0);
        let expected = 1000.0 / (-1000.0 * DEFAULT_DECELERATION_RATE.ln());
        let projected = s.momentum_projection(DEFAULT_DECELERATION_RATE);
        assert!((projected - expected).abs() < 1e-9);
        for bad in [f64::NAN, 0.0, 1.0, -0.998] {
            assert_eq!(s.momentum_projection(bad), s.position, "rate {bad}");
        }
    }

    #[test]
    fn project_momentum_is_pure_symmetric_and_finite() {
        let forward = project_momentum(100.0, 1000.0, DEFAULT_DECELERATION_RATE);
        let backward = project_momentum(100.0, -1000.0, DEFAULT_DECELERATION_RATE);
        assert!((forward - 100.0).abs() > 0.0);
        assert!(((forward - 100.0) + (backward - 100.0)).abs() < 1e-9);
        assert_eq!(project_momentum(f64::NAN, 10.0, 0.998), 0.0);
        assert_eq!(project_momentum(5.0, f64::NAN, 0.998), 5.0);
        assert_eq!(project_momentum(5.0, 10.0, 1.5), 5.0);
    }

    #[test]
    fn rubber_band_is_resistive_symmetric_and_bounded() {
        assert_eq!(rubber_band(0.0, 100.0, RUBBER_BAND_CONSTANT), 0.0);
        let small = rubber_band(10.0, 100.0, RUBBER_BAND_CONSTANT);
        assert!(small > 0.0 && small < 10.0, "small {small}");
        assert_eq!(rubber_band(-10.0, 100.0, RUBBER_BAND_CONSTANT), -small);
        assert!(rubber_band(1_000_000.0, 100.0, RUBBER_BAND_CONSTANT) < 100.0);
        assert_eq!(rubber_band(10.0, 0.0, RUBBER_BAND_CONSTANT), 0.0);
        assert_eq!(rubber_band(f64::NAN, 100.0, RUBBER_BAND_CONSTANT), 0.0);
    }
}
