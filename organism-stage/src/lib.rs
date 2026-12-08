//! `organism-stage`: isolated adapter for optional pinned Ruffle (SWF) and
//! Rash (Flash-style SVG/timeline) stages.
//!
//! No Flash Player, no claim of 100% AS3, no trusted SWF messages, no secrets,
//! no external network by default, and no `unsafe` or production `unwrap`.

#![forbid(unsafe_code)]

pub mod rash;
pub mod ruffle;

use std::fmt;

/// Minimum accessible hit target size in CSS pixels (WCAG 2.2 / Apple HIG).
pub const MIN_HIT_TARGET_PX: f64 = 44.0;

/// Errors returned by stage adapters.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StageError {
    /// External network URLs (`http://`, `https://`, `//`) are blocked by default.
    ExternalNetworkBlocked,
    /// Untrusted or malformed asset URL (`javascript:`, `data:`, empty, or non-`.swf`).
    UntrustedUrl,
    /// Non-finite numeric transform or timeline cue.
    NonFiniteInput,
    /// Optional stage runtime unavailable; static fallback active.
    StageUnavailable,
}

impl fmt::Display for StageError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::ExternalNetworkBlocked => {
                f.write_str("external network stage URLs are blocked by default")
            }
            Self::UntrustedUrl => f.write_str("untrusted or invalid stage asset URL"),
            Self::NonFiniteInput => f.write_str("non-finite stage transform or cue input"),
            Self::StageUnavailable => f.write_str("stage runtime unavailable; fallback active"),
        }
    }
}

impl std::error::Error for StageError {}

/// Accessibility invariants enforced outside adaptive/neural tuning.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct AccessibilitySettings {
    pub min_hit_target_px: f64,
    pub high_contrast: bool,
    pub screen_reader_live: bool,
    pub reduced_motion: bool,
}

impl Default for AccessibilitySettings {
    fn default() -> Self {
        Self {
            min_hit_target_px: MIN_HIT_TARGET_PX,
            high_contrast: false,
            screen_reader_live: true,
            reduced_motion: false,
        }
    }
}

impl AccessibilitySettings {
    /// Returns a sanitized copy where `min_hit_target_px` is never below `44.0`.
    #[must_use]
    pub fn sanitized(self) -> Self {
        let target = if self.min_hit_target_px.is_finite() {
            self.min_hit_target_px.max(MIN_HIT_TARGET_PX)
        } else {
            MIN_HIT_TARGET_PX
        };
        Self {
            min_hit_target_px: target,
            ..self
        }
    }
}

/// Validates that a local SWF path is relative, non-empty, `.swf`, and makes no external requests.
pub fn validate_local_swf_url(url: &str) -> Result<(), StageError> {
    let trimmed = url.trim();
    if trimmed.is_empty() {
        return Err(StageError::UntrustedUrl);
    }
    let lower = trimmed.to_ascii_lowercase();
    if lower.starts_with("http://") || lower.starts_with("https://") || lower.starts_with("//") {
        return Err(StageError::ExternalNetworkBlocked);
    }
    if lower.starts_with("javascript:") || lower.starts_with("data:") || lower.contains("..") {
        return Err(StageError::UntrustedUrl);
    }
    if !lower.ends_with(".swf") {
        return Err(StageError::UntrustedUrl);
    }
    Ok(())
}

/// SWF/stage `postMessage` events are never trusted as privileged commands.
#[must_use]
pub const fn is_trusted_message(_origin: &str) -> bool {
    false
}

/// Common interface implemented by isolated stage adapters (`Ruffle` and `Rash`).
pub trait StageAdapter {
    fn load_swf(&mut self, url: &str) -> Result<(), StageError>;
    fn set_timeline_cue(&mut self, cue: f64) -> Result<(), StageError>;
    fn set_vector_transform(&mut self, x: f64, y: f64, scale: f64) -> Result<(), StageError>;
    fn reset_stage(&mut self);
    fn fallback(&mut self, reason: &str);
    fn apply_reduced_motion(&mut self, enabled: bool);
    fn apply_accessibility(&mut self, settings: AccessibilitySettings);
}
