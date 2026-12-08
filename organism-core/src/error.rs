//! Error types for `organism-core`.

use std::fmt;

/// Errors returned by `organism-core` pure math and state operations.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OrganismError {
    /// A numeric input was NaN or infinite.
    NonFiniteInput,
    /// Viewport dimensions were non-positive or otherwise invalid.
    InvalidViewport,
    /// Bounding rectangle dimensions were non-positive or unordered.
    InvalidBounds,
}

impl fmt::Display for OrganismError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::NonFiniteInput => f.write_str("non-finite numeric input"),
            Self::InvalidViewport => f.write_str("viewport dimensions must be finite and positive"),
            Self::InvalidBounds => {
                f.write_str("bounds must be finite with positive width and height")
            }
        }
    }
}

impl std::error::Error for OrganismError {}
