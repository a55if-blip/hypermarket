//! Isolated optional Ruffle stage adapter with static fallback.

use crate::{
    AccessibilitySettings, StageAdapter, StageError, is_trusted_message, validate_local_swf_url,
};

/// Pinned Ruffle target identifier (optional; never auto-fetched from network).
pub const PINNED_RUFFLE_TAG: &str = "ruffle-web-pinned-optional";

/// State-machine adapter for an optional pinned Ruffle player.
#[derive(Debug, Clone, PartialEq)]
pub struct RuffleStageAdapter {
    pub pinned_version: &'static str,
    pub runtime_available: bool,
    pub fallback_active: bool,
    pub fallback_reason: String,
    pub loaded_url: Option<String>,
    pub timeline_cue: f64,
    pub transform: (f64, f64, f64),
    pub accessibility: AccessibilitySettings,
}

impl Default for RuffleStageAdapter {
    fn default() -> Self {
        Self::new(false)
    }
}

impl RuffleStageAdapter {
    /// Creates a new adapter. When `runtime_available` is false, falls back to static UI.
    #[must_use]
    pub fn new(runtime_available: bool) -> Self {
        Self {
            pinned_version: PINNED_RUFFLE_TAG,
            runtime_available,
            fallback_active: !runtime_available,
            fallback_reason: if runtime_available {
                String::new()
            } else {
                String::from("Ruffle runtime not mounted; static accessible UI active")
            },
            loaded_url: None,
            timeline_cue: 0.0,
            transform: (0.0, 0.0, 1.0),
            accessibility: AccessibilitySettings::default(),
        }
    }

    /// Rejects any `postMessage` payload from untrusted SWF content.
    #[must_use]
    pub fn accept_post_message(&self, origin: &str) -> bool {
        is_trusted_message(origin)
    }
}

impl StageAdapter for RuffleStageAdapter {
    fn load_swf(&mut self, url: &str) -> Result<(), StageError> {
        validate_local_swf_url(url)?;
        if !self.runtime_available {
            self.fallback("Ruffle runtime unavailable");
            return Err(StageError::StageUnavailable);
        }
        self.loaded_url = Some(url.trim().to_owned());
        self.fallback_active = false;
        self.fallback_reason.clear();
        Ok(())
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
        let safe_scale = scale.clamp(0.25, 4.0);
        self.transform = (x, y, safe_scale);
        Ok(())
    }

    fn reset_stage(&mut self) {
        self.timeline_cue = 0.0;
        self.transform = (0.0, 0.0, 1.0);
        self.loaded_url = None;
    }

    fn fallback(&mut self, reason: &str) {
        self.fallback_active = true;
        self.fallback_reason = reason.to_owned();
        self.loaded_url = None;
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
    use crate::MIN_HIT_TARGET_PX;

    #[test]
    fn blocks_external_network_and_untrusted_swf_urls() {
        let mut adapter = RuffleStageAdapter::new(true);
        assert_eq!(
            adapter.load_swf("https://evil.example/a.swf"),
            Err(StageError::ExternalNetworkBlocked)
        );
        assert_eq!(
            adapter.load_swf("javascript:alert(1)"),
            Err(StageError::UntrustedUrl)
        );
        assert_eq!(
            adapter.load_swf("../secret.swf"),
            Err(StageError::UntrustedUrl)
        );
        assert!(!adapter.accept_post_message("https://localhost"));
        assert!(adapter.load_swf("assets/specimen.swf").is_ok());
    }

    #[test]
    fn unavailable_runtime_triggers_static_fallback_and_enforces_a11y() {
        let mut adapter = RuffleStageAdapter::new(false);
        assert!(adapter.fallback_active);
        assert_eq!(
            adapter.load_swf("assets/specimen.swf"),
            Err(StageError::StageUnavailable)
        );

        adapter.apply_accessibility(AccessibilitySettings {
            min_hit_target_px: 12.0,
            high_contrast: true,
            screen_reader_live: true,
            reduced_motion: true,
        });
        assert_eq!(adapter.accessibility.min_hit_target_px, MIN_HIT_TARGET_PX);
        assert!(adapter.set_timeline_cue(0.8).is_ok());
        assert_eq!(adapter.timeline_cue, 0.0);
    }
}
