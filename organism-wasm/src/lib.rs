//! `organism-wasm`: thin shell exposing `organism-core` to WebAssembly.
//!
//! Scaffold only: no bindings implemented yet. No `unsafe`, no production
//! `unwrap`, no trusted messages, no secrets, no external network by default.

#![forbid(unsafe_code)]
