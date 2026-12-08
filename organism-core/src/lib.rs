//! `organism-core`: pure Rust organism state, golden-ratio layout, springs,
//! auto-healing, and on-device bounded adaptation.
//!
//! No `unsafe`, no production `unwrap`, no per-frame heap allocation, no host I/O,
//! and no claim of real consciousness.

#![forbid(unsafe_code)]

pub mod error;
pub mod healer;
pub mod neural;
pub mod orchestrator;
pub mod partner;
pub mod phi;
pub mod spring;
