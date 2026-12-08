//! Homeostatic auto-healing for `organism-core` state and frame budgets.

use crate::phi::sanitize_clamp;
use crate::spring::{
    ElasticSpring, MAX_DAMPING_RATIO, MAX_SPEED, MAX_STIFFNESS, MIN_DAMPING_RATIO, MIN_STIFFNESS,
};

/// Numeric healing event codes (`0..=5`) exposed to WASM/JS telemetry.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
#[repr(u8)]
pub enum HealingEvent {
    #[default]
    None = 0,
    NonFiniteSanitized = 1,
    KineticEnergyClamped = 2,
    BoundsSnapped = 3,
    FrameBudgetRecovered = 4,
    Reset = 5,
}

impl HealingEvent {
    /// Returns the numeric code (`0..=5`).
    #[must_use]
    pub const fn code(self) -> u8 {
        self as u8
    }
}

/// Cumulative healing report tracked across organism ticks.
#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct HealingReport {
    pub heal_count: u32,
    pub last_event: HealingEvent,
    pub last_frame_ms: f64,
}

/// Inspects and repairs `spring` against `bounds`, `base_unit`, and frame-time budgets.
/// Never panics on non-finite or unordered bounds; records every intervention in `report`.
pub fn heal_organism(
    spring: &mut ElasticSpring,
    bounds: (f64, f64),
    base_unit: f64,
    frame_ms: f64,
    target_frame_ms: f64,
    report: &mut HealingReport,
) -> HealingEvent {
    let raw_lo = if bounds.0.is_finite() { bounds.0 } else { 0.0 };
    let raw_hi = if bounds.1.is_finite() {
        bounds.1
    } else {
        1000.0
    };
    let (lo, hi) = if raw_lo <= raw_hi {
        (raw_lo, raw_hi)
    } else {
        (raw_hi, raw_lo)
    };
    let safe_center = 0.5 * (lo + hi);
    let _safe_base = sanitize_clamp(base_unit, 6.0, 24.0, 12.0);
    let safe_target_ms = sanitize_clamp(target_frame_ms, 1.0, 100.0, 16.67);

    if !spring.is_finite()
        || !frame_ms.is_finite()
        || !bounds.0.is_finite()
        || !bounds.1.is_finite()
    {
        spring.position = sanitize_clamp(spring.position, lo, hi, safe_center);
        spring.target = sanitize_clamp(spring.target, lo, hi, safe_center);
        spring.velocity = if spring.velocity.is_finite() {
            sanitize_clamp(spring.velocity, -MAX_SPEED, MAX_SPEED, 0.0)
        } else {
            0.0
        };
        spring.stiffness = sanitize_clamp(spring.stiffness, MIN_STIFFNESS, MAX_STIFFNESS, 140.0);
        spring.damping = sanitize_clamp(spring.damping, MIN_DAMPING_RATIO, MAX_DAMPING_RATIO, 0.85);
        spring.max_speed = sanitize_clamp(spring.max_speed, 1.0, MAX_SPEED, MAX_SPEED);

        report.heal_count = report.heal_count.saturating_add(1);
        report.last_event = HealingEvent::NonFiniteSanitized;
        report.last_frame_ms = if frame_ms.is_finite() {
            frame_ms.max(0.0)
        } else {
            safe_target_ms
        };
        return HealingEvent::NonFiniteSanitized;
    }

    report.last_frame_ms = frame_ms.max(0.0);

    let speed_cap = sanitize_clamp(spring.max_speed, 1.0, MAX_SPEED, MAX_SPEED);
    let max_ke = 0.5 * speed_cap * speed_cap;
    if spring.velocity.abs() > speed_cap || spring.kinetic_energy() > max_ke {
        spring.velocity = sanitize_clamp(spring.velocity, -speed_cap, speed_cap, 0.0);
        report.heal_count = report.heal_count.saturating_add(1);
        report.last_event = HealingEvent::KineticEnergyClamped;
        return HealingEvent::KineticEnergyClamped;
    }

    if spring.position < lo || spring.position > hi || spring.target < lo || spring.target > hi {
        spring.position = sanitize_clamp(spring.position, lo, hi, safe_center);
        spring.target = sanitize_clamp(spring.target, lo, hi, safe_center);
        spring.velocity *= 0.5;
        report.heal_count = report.heal_count.saturating_add(1);
        report.last_event = HealingEvent::BoundsSnapped;
        return HealingEvent::BoundsSnapped;
    }

    if frame_ms > safe_target_ms * 1.5 {
        spring.velocity *= 0.5;
        spring.damping = sanitize_clamp(
            spring.damping + 0.05,
            MIN_DAMPING_RATIO,
            MAX_DAMPING_RATIO,
            0.95,
        );
        report.heal_count = report.heal_count.saturating_add(1);
        report.last_event = HealingEvent::FrameBudgetRecovered;
        return HealingEvent::FrameBudgetRecovered;
    }

    HealingEvent::None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn default_healing_report_compiles_and_starts_at_none() {
        let report = HealingReport::default();
        assert_eq!(report.heal_count, 0);
        assert_eq!(report.last_event, HealingEvent::None);
        assert_eq!(HealingEvent::None.code(), 0);
        assert_eq!(HealingEvent::Reset.code(), 5);
    }

    #[test]
    fn heals_non_finite_spring_and_unordered_bounds() {
        let mut spring = ElasticSpring::new(50.0, 120.0, 0.8);
        spring.position = f64::NAN;
        spring.velocity = f64::INFINITY;
        let mut report = HealingReport::default();

        let ev = heal_organism(&mut spring, (500.0, 100.0), 12.0, 16.0, 16.67, &mut report);
        assert_eq!(ev, HealingEvent::NonFiniteSanitized);
        assert!(spring.is_finite());
        assert!((100.0..=500.0).contains(&spring.position));
        assert_eq!(report.heal_count, 1);
    }

    #[test]
    fn clamps_kinetic_energy_snaps_bounds_and_recovers_frame_budget() {
        let mut report = HealingReport::default();
        let mut spring = ElasticSpring::new(200.0, 120.0, 0.8);

        spring.velocity = 9000.0;
        assert_eq!(
            heal_organism(&mut spring, (0.0, 1000.0), 12.0, 16.0, 16.67, &mut report),
            HealingEvent::KineticEnergyClamped
        );
        assert_eq!(spring.velocity, MAX_SPEED);

        spring.velocity = 100.0;
        spring.position = 1500.0;
        assert_eq!(
            heal_organism(&mut spring, (0.0, 1000.0), 12.0, 16.0, 16.67, &mut report),
            HealingEvent::BoundsSnapped
        );
        assert_eq!(spring.position, 1000.0);

        assert_eq!(
            heal_organism(&mut spring, (0.0, 1000.0), 12.0, 40.0, 16.67, &mut report),
            HealingEvent::FrameBudgetRecovered
        );
        assert_eq!(report.heal_count, 3);
        assert_eq!(report.last_event, HealingEvent::FrameBudgetRecovered);
    }
}
