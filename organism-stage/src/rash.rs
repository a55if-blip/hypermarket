//! Isolated Rash (SVG/timeline) stage adapter with reduced-motion and fallback.

use crate::{AccessibilitySettings, StageAdapter, StageError};

/// Pinned Rash SVG/timeline target identifier.
pub const PINNED_RASH_TAG: &str = "rash-svg-timeline-pinned";

/// State-machine adapter for SVG/DOM vector timeline cues.
#[derive(Debug, Clone, PartialEq)]
pub struct RashStageAdapter {
    pub pinned_version: &'static str,
    pub fallback_active: bool,
    pub fallback_reason: String,
    pub timeline_cue: f64,
    pub transform: (f64, f64, f64),
    pub accessibility: AccessibilitySettings,
}

impl Default for RashStageAdapter {
    fn default() -> Self {
        Self::new()
    }
}

impl RashStageAdapter {
    #[must_use]
    pub fn new() -> Self {
        Self {
            pinned_version: PINNED_RASH_TAG,
            fallback_active: false,
            fallback_reason: String::new(),
            timeline_cue: 0.0,
            transform: (0.0, 0.0, 1.0),
            accessibility: AccessibilitySettings::default(),
        }
    }
}

impl StageAdapter for RashStageAdapter {
    fn load_swf(&mut self, _url: &str) -> Result<(), StageError> {
        // Rash renders SVG/timeline specimens rather than SWF bytecode.
        self.fallback("Rash does not execute SWF; SVG fallback active");
        Err(StageError::StageUnavailable)
    }

    fn set_timeline_cue(&mut self, cue: f64) -> Result<(), StageError> {
        if !cue.is_finite() {
            return Err(StageError::NonFiniteInput);
        }
        self.timeline_cue = if self.accessibility.reduced_motion {
            0.0
        } else {
            cue.clamp(0.0, 1.0)
        };
        Ok(())
    }

    fn set_vector_transform(&mut self, x: f64, y: f64, scale: f64) -> Result<(), StageError> {
        if !x.is_finite() || !y.is_finite() || !scale.is_finite() {
            return Err(StageError::NonFiniteInput);
        }
        self.transform = (x, y, scale.clamp(0.25, 4.0));
        Ok(())
    }

    fn reset_stage(&mut self) {
        self.timeline_cue = 0.0;
        self.transform = (0.0, 0.0, 1.0);
        self.fallback_active = false;
        self.fallback_reason.clear();
    }

    fn fallback(&mut self, reason: &str) {
        self.fallback_active = true;
        self.fallback_reason = reason.to_owned();
    }

    fn apply_reduced_motion(&mut self, enabled: bool) {
        self.accessibility.reduced_motion = enabled;
        if enabled {
            self.timeline_cue = 0.0;
        }
    }

    fn apply_accessibility(&mut self, settings: AccessibilitySettings) {
        self.accessibility = settings.sanitized();
        if self.accessibility.reduced_motion {
            self.timeline_cue = 0.0;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rash_rejects_non_finite_transforms_and_respects_reduced_motion() {
        let mut rash = RashStageAdapter::new();
        assert_eq!(
            rash.set_vector_transform(f64::NAN, 0.0, 1.0),
            Err(StageError::NonFiniteInput)
        );
        assert!(rash.set_vector_transform(10.0, 20.0, 100.0).is_ok());
        assert_eq!(rash.transform.2, 4.0);

        rash.apply_reduced_motion(true);
        assert!(rash.set_timeline_cue(0.9).is_ok());
        assert_eq!(rash.timeline_cue, 0.0);
    }
}
