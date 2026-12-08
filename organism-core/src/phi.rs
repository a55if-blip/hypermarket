//! Golden-ratio geometry, layout states, and spiral waypoints.

use crate::error::OrganismError;

/// Golden ratio constant.
pub const PHI: f64 = std::f64::consts::GOLDEN_RATIO;
/// Inverse golden ratio (`1 / PHI`).
pub const INV_PHI: f64 = 0.618033988749895;
/// Complement of inverse golden ratio (`1 - INV_PHI`).
pub const COMPLEMENT: f64 = 0.381966011250105;

/// Axis-aligned rectangle in CSS/logical pixels.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Rect {
    pub x: f64,
    pub y: f64,
    pub w: f64,
    pub h: f64,
}

impl Rect {
    /// Returns true if all fields are finite and dimensions are non-negative.
    #[must_use]
    pub fn is_valid(&self) -> bool {
        self.x.is_finite()
            && self.y.is_finite()
            && self.w.is_finite()
            && self.h.is_finite()
            && self.w > 0.0
            && self.h > 0.0
    }
}

/// Primary/secondary split rectangles plus responsive base unit.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PhiSplit {
    pub primary: Rect,
    pub secondary: Rect,
    pub base_unit: f64,
}

/// The four organism layout states.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum PhiLayoutState {
    /// 61.8 : 38.2 balanced specimen presentation.
    #[default]
    SpecimenStage,
    /// 71.8 : 28.2 focused reading/study mode.
    DeepStudy,
    /// 55.0 : 45.0 active kinetic exploration.
    KineticExplorer,
    /// 61.8 : 38.2 exact `INV_PHI` recovery state.
    WayfinderRecovery,
}

impl PhiLayoutState {
    /// Numeric code for thin WASM/JS telemetry bridges.
    #[must_use]
    pub const fn code(self) -> u8 {
        match self {
            Self::SpecimenStage => 0,
            Self::DeepStudy => 1,
            Self::KineticExplorer => 2,
            Self::WayfinderRecovery => 3,
        }
    }

    /// Base primary split ratio for the layout state.
    #[must_use]
    pub const fn base_ratio(self) -> f64 {
        match self {
            Self::SpecimenStage | Self::WayfinderRecovery => INV_PHI,
            Self::DeepStudy => 0.718,
            Self::KineticExplorer => 0.55,
        }
    }
}

/// Sanitizes a floating-point value, replacing non-finite values with `fallback`,
/// and then safely clamps to `[min, max]` (where `min <= max`).
#[must_use]
pub(crate) fn sanitize_clamp(value: f64, min: f64, max: f64, fallback: f64) -> f64 {
    let lo = if min <= max { min } else { max };
    let hi = if min <= max { max } else { min };
    let v = if value.is_finite() {
        value
    } else if fallback.is_finite() {
        fallback
    } else {
        lo
    };
    v.clamp(lo, hi)
}

/// Computes the primary/secondary split rectangles and responsive `base_unit`.
pub fn compute_phi_split(
    viewport_w: f64,
    viewport_h: f64,
    focus_bias: f64,
    layout_state: PhiLayoutState,
) -> Result<PhiSplit, OrganismError> {
    if !viewport_w.is_finite() || !viewport_h.is_finite() || !focus_bias.is_finite() {
        return Err(OrganismError::NonFiniteInput);
    }
    if viewport_w <= 0.0 || viewport_h <= 0.0 {
        return Err(OrganismError::InvalidViewport);
    }

    let ratio = match layout_state {
        PhiLayoutState::WayfinderRecovery => INV_PHI,
        _ => {
            let bias = sanitize_clamp(focus_bias, -0.05, 0.05, 0.0);
            sanitize_clamp(layout_state.base_ratio() + bias, 0.45, 0.80, INV_PHI)
        }
    };

    let primary_w = viewport_w * ratio;
    let secondary_w = (viewport_w - primary_w).max(0.0);

    let min_dim = viewport_w.min(viewport_h);
    let base_unit = sanitize_clamp(min_dim / 64.0, 6.0, 24.0, 12.0);

    Ok(PhiSplit {
        primary: Rect {
            x: 0.0,
            y: 0.0,
            w: primary_w,
            h: viewport_h,
        },
        secondary: Rect {
            x: primary_w,
            y: 0.0,
            w: secondary_w,
            h: viewport_h,
        },
        base_unit,
    })
}

/// Computes a modular golden-ratio scale step `base_unit * PHI^exponent`.
/// Clamps `exponent` to `-4..=6` and sanitizes non-finite/non-positive `base_unit`.
#[must_use]
pub fn phi_step(base_unit: f64, exponent: i8) -> f64 {
    let safe_base = sanitize_clamp(base_unit, 6.0, 24.0, 12.0);
    let clamped_exp = exponent.clamp(-4, 6);
    safe_base * PHI.powi(i32::from(clamped_exp))
}

/// Evaluates a bounded golden-spiral waypoint inside `bounds` for parameter `t` in `[0, 1]`.
pub fn golden_spiral_point(bounds: Rect, t: f64) -> Result<(f64, f64), OrganismError> {
    if !bounds.x.is_finite()
        || !bounds.y.is_finite()
        || !bounds.w.is_finite()
        || !bounds.h.is_finite()
        || !t.is_finite()
    {
        return Err(OrganismError::NonFiniteInput);
    }
    if bounds.w <= 0.0 || bounds.h <= 0.0 {
        return Err(OrganismError::InvalidBounds);
    }

    let u = sanitize_clamp(t, 0.0, 1.0, 0.5);
    let cx = bounds.x + bounds.w * INV_PHI;
    let cy = bounds.y + bounds.h * COMPLEMENT;

    // Logarithmic spiral inward toward the golden focal point as u -> 1.0.
    let theta = u * 2.0 * std::f64::consts::PI * 1.5;
    let radius_scale = (1.0 - u) * 0.45;
    let rx = bounds.w * radius_scale * theta.cos();
    let ry = bounds.h * radius_scale * theta.sin();

    let px = sanitize_clamp(cx + rx, bounds.x, bounds.x + bounds.w, cx);
    let py = sanitize_clamp(cy + ry, bounds.y, bounds.y + bounds.h, cy);
    Ok((px, py))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn constants_match_golden_ratio() {
        assert!((PHI * PHI - PHI - 1.0).abs() < 1e-12);
        assert!((INV_PHI - 0.618033988749895).abs() < 1e-12);
        assert!((INV_PHI + COMPLEMENT - 1.0).abs() < 1e-12);
    }

    #[test]
    fn compute_phi_split_ratios_for_all_states() {
        let s = compute_phi_split(1000.0, 800.0, 0.0, PhiLayoutState::SpecimenStage);
        assert!(s.is_ok());
        if let Ok(split) = s {
            assert!((split.primary.w - 618.033988749895).abs() < 1e-6);
            assert!((split.primary.w + split.secondary.w - 1000.0).abs() < 1e-9);
            assert!((6.0..=24.0).contains(&split.base_unit));
        }

        let d = compute_phi_split(1000.0, 800.0, 0.0, PhiLayoutState::DeepStudy);
        if let Ok(split) = d {
            assert!((split.primary.w - 718.0).abs() < 1e-6);
        }

        let k = compute_phi_split(1000.0, 800.0, 0.0, PhiLayoutState::KineticExplorer);
        if let Ok(split) = k {
            assert!((split.primary.w - 550.0).abs() < 1e-6);
        }

        // WayfinderRecovery ignores focus_bias and uses exact INV_PHI.
        let w = compute_phi_split(1000.0, 800.0, 0.04, PhiLayoutState::WayfinderRecovery);
        if let Ok(split) = w {
            assert!((split.primary.w - 1000.0 * INV_PHI).abs() < 1e-9);
        }
    }

    #[test]
    fn compute_phi_split_rejects_non_finite_and_invalid_viewports() {
        assert_eq!(
            compute_phi_split(f64::NAN, 800.0, 0.0, PhiLayoutState::SpecimenStage),
            Err(OrganismError::NonFiniteInput)
        );
        assert_eq!(
            compute_phi_split(1000.0, f64::INFINITY, 0.0, PhiLayoutState::SpecimenStage),
            Err(OrganismError::NonFiniteInput)
        );
        assert_eq!(
            compute_phi_split(1000.0, 800.0, f64::NAN, PhiLayoutState::SpecimenStage),
            Err(OrganismError::NonFiniteInput)
        );
        assert_eq!(
            compute_phi_split(0.0, 800.0, 0.0, PhiLayoutState::SpecimenStage),
            Err(OrganismError::InvalidViewport)
        );
        assert_eq!(
            compute_phi_split(-10.0, 800.0, 0.0, PhiLayoutState::SpecimenStage),
            Err(OrganismError::InvalidViewport)
        );
    }

    #[test]
    fn tiny_viewport_clamps_base_unit_safely() {
        let tiny = compute_phi_split(1.0, 1.0, 0.0, PhiLayoutState::SpecimenStage);
        assert!(tiny.is_ok());
        if let Ok(split) = tiny {
            assert_eq!(split.base_unit, 6.0);
        }
    }

    #[test]
    fn phi_step_clamps_exponent_and_sanitizes_base() {
        let s1 = phi_step(12.0, 1);
        assert!((s1 - 12.0 * PHI).abs() < 1e-9);
        let max_clamped = phi_step(12.0, 100);
        assert!((max_clamped - 12.0 * PHI.powi(6)).abs() < 1e-9);
        let min_clamped = phi_step(12.0, -100);
        assert!((min_clamped - 12.0 * PHI.powi(-4)).abs() < 1e-9);
        assert!(phi_step(f64::NAN, 1).is_finite());
    }

    #[test]
    fn golden_spiral_point_stays_in_bounds_and_rejects_bad_input() {
        let bounds = Rect {
            x: 10.0,
            y: 20.0,
            w: 400.0,
            h: 300.0,
        };
        for i in 0..=10 {
            let t = f64::from(i) / 10.0;
            let pt = golden_spiral_point(bounds, t);
            assert!(pt.is_ok());
            if let Ok((x, y)) = pt {
                assert!(x.is_finite() && y.is_finite());
                assert!((10.0..=410.0).contains(&x));
                assert!((20.0..=320.0).contains(&y));
            }
        }

        assert_eq!(
            golden_spiral_point(bounds, f64::NAN),
            Err(OrganismError::NonFiniteInput)
        );
        assert_eq!(
            golden_spiral_point(
                Rect {
                    x: 0.0,
                    y: 0.0,
                    w: 0.0,
                    h: 100.0
                },
                0.5
            ),
            Err(OrganismError::InvalidBounds)
        );
    }
}
