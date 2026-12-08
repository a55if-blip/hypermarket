//! On-device bounded co-adaptation (`NeuralAdapter`).
//!
//! Fixed-size weights (`[[f64; 4]; 3]`) and biases (`[f64; 3]`), zero heap
//! allocation, bounded LMS with weight decay, and no external profiling.

use crate::phi::sanitize_clamp;

const DEFAULT_WEIGHTS: [[f64; 4]; 3] = [
    [-0.20, 0.75, 0.55, 0.15],  // elasticity: speed + reversals
    [0.65, -0.60, -0.40, 0.20], // calmness: dwell - speed - reversals
    [0.10, 0.45, 0.85, 0.25],   // teaching_cue: reversals + speed
];

const DEFAULT_BIAS: [f64; 3] = [0.0, 0.15, -0.35];
const DEFAULT_LEARNING_RATE: f64 = 0.04;

/// Bounded on-device 4-input -> 3-output linear-sigmoid adapter.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct NeuralAdapter {
    weights: [[f64; 4]; 3],
    bias: [f64; 3],
    learning_rate: f64,
    elasticity: f64,
    calmness: f64,
    teaching_cue: f64,
}

impl Default for NeuralAdapter {
    fn default() -> Self {
        Self::new()
    }
}

impl NeuralAdapter {
    /// Creates a new adapter with deterministic seeded weights.
    #[must_use]
    pub const fn new() -> Self {
        Self {
            weights: DEFAULT_WEIGHTS,
            bias: DEFAULT_BIAS,
            learning_rate: DEFAULT_LEARNING_RATE,
            elasticity: 0.5,
            calmness: 0.5,
            teaching_cue: 0.2,
        }
    }

    /// Restores seeded weights, biases, and neutral outputs.
    pub fn reset(&mut self) {
        self.weights = DEFAULT_WEIGHTS;
        self.bias = DEFAULT_BIAS;
        self.learning_rate = DEFAULT_LEARNING_RATE;
        self.elasticity = 0.5;
        self.calmness = 0.5;
        self.teaching_cue = 0.2;
    }

    /// Sets learning rate clamped to `[0.001, 0.15]`.
    pub fn set_learning_rate(&mut self, lr: f64) {
        self.learning_rate = sanitize_clamp(lr, 0.001, 0.15, DEFAULT_LEARNING_RATE);
    }

    /// Observes sanitized interaction signals and updates bounded outputs/weights.
    pub fn observe_and_adapt(
        &mut self,
        dwell_sec: f64,
        pointer_speed_norm: f64,
        reversals: f64,
        zoom_depth: f64,
    ) {
        let x = [
            sanitize_clamp(dwell_sec / 12.0, 0.0, 1.0, 0.0),
            sanitize_clamp(pointer_speed_norm, 0.0, 1.0, 0.0),
            sanitize_clamp(reversals / 6.0, 0.0, 1.0, 0.0),
            sanitize_clamp(zoom_depth, 0.0, 1.0, 0.0),
        ];

        let mut raw_out = [0.0; 3];
        for (i, out) in raw_out.iter_mut().enumerate() {
            let mut z = self.bias[i];
            for (w, xi) in self.weights[i].iter().zip(x.iter()) {
                z += w * xi;
            }
            let z_safe = sanitize_clamp(z, -12.0, 12.0, 0.0);
            *out = sanitize_clamp(1.0 / (1.0 + (-z_safe).exp()), 0.0, 1.0, 0.5);
        }

        // Homeostatic targets to guide bounded LMS without unbounded drift.
        let target_elasticity = sanitize_clamp(0.25 + 0.55 * x[1] + 0.25 * x[2], 0.05, 0.95, 0.5);
        let target_calmness = sanitize_clamp(0.35 + 0.55 * x[0] - 0.45 * x[1], 0.05, 0.95, 0.5);
        let target_teaching = sanitize_clamp(0.10 + 0.60 * x[2] + 0.30 * x[1], 0.05, 0.95, 0.2);
        let targets = [target_elasticity, target_calmness, target_teaching];

        let lr = sanitize_clamp(self.learning_rate, 0.001, 0.15, DEFAULT_LEARNING_RATE);
        let decay = 0.002;
        for i in 0..3 {
            let err = targets[i] - raw_out[i];
            self.bias[i] = sanitize_clamp(
                self.bias[i] * (1.0 - decay) + lr * err,
                -1.5,
                1.5,
                DEFAULT_BIAS[i],
            );
            for j in 0..4 {
                self.weights[i][j] = sanitize_clamp(
                    self.weights[i][j] * (1.0 - decay) + lr * err * x[j],
                    -2.5,
                    2.5,
                    DEFAULT_WEIGHTS[i][j],
                );
            }
        }

        // Smooth outputs toward new bounded activations.
        self.elasticity = sanitize_clamp(0.7 * self.elasticity + 0.3 * raw_out[0], 0.0, 1.0, 0.5);
        self.calmness = sanitize_clamp(0.7 * self.calmness + 0.3 * raw_out[1], 0.0, 1.0, 0.5);
        self.teaching_cue =
            sanitize_clamp(0.7 * self.teaching_cue + 0.3 * raw_out[2], 0.0, 1.0, 0.2);
    }

    #[must_use]
    pub const fn weights(&self) -> &[[f64; 4]; 3] {
        &self.weights
    }

    #[must_use]
    pub const fn bias(&self) -> &[f64; 3] {
        &self.bias
    }

    #[must_use]
    pub const fn elasticity(&self) -> f64 {
        self.elasticity
    }

    #[must_use]
    pub const fn calmness(&self) -> f64 {
        self.calmness
    }

    #[must_use]
    pub const fn teaching_cue(&self) -> f64 {
        self.teaching_cue
    }

    #[must_use]
    pub const fn learning_rate(&self) -> f64 {
        self.learning_rate
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn outputs_stay_bounded_under_non_finite_and_extreme_inputs() {
        let mut adapter = NeuralAdapter::new();
        adapter.observe_and_adapt(f64::NAN, f64::INFINITY, f64::NEG_INFINITY, f64::NAN);
        assert!((0.0..=1.0).contains(&adapter.elasticity()));
        assert!((0.0..=1.0).contains(&adapter.calmness()));
        assert!((0.0..=1.0).contains(&adapter.teaching_cue()));

        for _ in 0..200 {
            adapter.observe_and_adapt(100.0, 10.0, 50.0, 5.0);
        }
        for row in adapter.weights() {
            for &w in row {
                assert!(w.is_finite() && (-2.5..=2.5).contains(&w));
            }
        }
        for &b in adapter.bias() {
            assert!(b.is_finite() && (-1.5..=1.5).contains(&b));
        }
    }

    #[test]
    fn reset_restores_seeded_state() {
        let mut adapter = NeuralAdapter::new();
        adapter.set_learning_rate(0.15);
        adapter.observe_and_adapt(10.0, 0.9, 5.0, 0.5);
        adapter.reset();
        assert_eq!(adapter, NeuralAdapter::new());
    }
}
