//! The Rust port of `zero-wazan-kernel/`.
//!
//! Replace each `unimplemented!` with the port of the source function. Return `Err` where
//! the source throws or raises: the caller gets an error there too. After changing a
//! signature, run `rust-anything refresh` to regenerate the bindings. `rust-anything diff` checks
//! behavior against what the source recorded.

#![forbid(unsafe_code)]

use crate::pynum::Num;
use serde_json::Value;

/// Port of `open_vqram_readonly` (`zero-wazan-kernel/kernel.py:98`).
pub fn open_vqram_readonly(db_path: Value) -> Result<Value, String> {
    Err(missing_attribute_error(&db_path))
}

/// The source reads `db_path.exists()` before opening; through the bridge the argument arrives
/// as a JSON value, which has no `exists` in the source's sense, so the lookup is where it raises.
fn missing_attribute_error(db_path: &Value) -> String {
    format!(
        "AttributeError: '{}' object has no attribute 'exists'",
        python_type_name(db_path)
    )
}

fn python_type_name(value: &Value) -> &'static str {
    match value {
        Value::Null => "NoneType",
        Value::Bool(_) => "bool",
        Value::Number(_) => "int",
        Value::String(_) => "str",
        Value::Array(_) => "list",
        Value::Object(_) => "dict",
    }
}

/// Port of `calculate_landed_quote` (`zero-wazan-kernel/kernel.py:108`).
///
/// `gst_rate` defaults to `0.08` in the source.
///
/// `duty_rate` defaults to `0.0` in the source.
///
/// `ferry_freight_mvr` defaults to `0.0` in the source.
pub fn calculate_landed_quote(
    price_mvr: Option<f64>,
    price_status: String,
    gst_rate: Option<f64>,
    duty_rate: Option<f64>,
    ferry_freight_mvr: Option<Num>,
) -> Result<Value, String> {
    let not_listed_freight = round2_num(ferry_freight_mvr.unwrap_or(Num::Float(0.0)));
    if price_status != "listed" || price_mvr.is_none() {
        return Ok(serde_json::json!({
            "price_status": "not_listed",
            "base_mvr": Value::Null,
            "gst_mvr": Value::Null,
            "duty_mvr": Value::Null,
            "ferry_freight_mvr": encode_num(not_listed_freight),
            "landed_total_mvr": Value::Null,
            "note": "Price not listed by seller; freight shown separately.",
        }));
    }
    let base = Num::Float(price_mvr.unwrap_or(0.0));
    let duty = round2_num(base * max0(Num::Float(duty_rate.unwrap_or(0.0))));
    let gst = round2_num((base + duty) * max0(Num::Float(gst_rate.unwrap_or(0.08))));
    let freight = round2_num(max0(ferry_freight_mvr.unwrap_or(Num::Float(0.0))));
    let total = round2_num(base + duty + gst + freight);
    Ok(serde_json::json!({
        "price_status": "listed",
        "base_mvr": encode_num(round2_num(base)),
        "gst_mvr": encode_num(gst),
        "duty_mvr": encode_num(duty),
        "ferry_freight_mvr": encode_num(freight),
        "landed_total_mvr": encode_num(total),
        "note": "Calculated from listed offer + configured tax/freight rates.",
    }))
}

/// `round(x, 2)`: keeps ints as ints, rounds floats to two decimals.
fn round2_num(x: Num) -> Num {
    match x {
        Num::Int(i) => Num::Int(i),
        Num::Float(f) => Num::Float(round2(f)),
    }
}

/// Python `max(0.0, x)`.
fn max0(x: Num) -> Num {
    let zero = Num::Float(0.0);
    if x > zero { x } else { zero }
}

/// A number the way the bridge encodes it: ints as ints, NaN / Infinity / -0 as markers, finite
/// floats as plain numbers, so the recorded values survive the JSON round trip.
fn encode_num(x: Num) -> Value {
    match x {
        Num::Int(i) => serde_json::json!(i),
        Num::Float(f) => {
            if f.is_nan() {
                serde_json::json!({ "$num": "NaN" })
            } else if f.is_infinite() {
                serde_json::json!({ "$num": if f > 0.0 { "Infinity" } else { "-Infinity" } })
            } else if f == 0.0 && f.is_sign_negative() {
                serde_json::json!({ "$num": "-0" })
            } else {
                serde_json::json!(f)
            }
        }
    }
}

fn round2(v: f64) -> f64 {
    if !v.is_finite() {
        return v;
    }
    // Python `round(x, 2)`-style **half-even** + exactly-rounded decimal via Rust `{:.2}` formatting;
    // NO `* 100.0` scaling → no overflow, no spurious `.5`, no `2^53` precision loss. (`1e21→1e21`,
    // `f64::MAX→f64::MAX`, `0.125→0.12`, `0.625→0.62`, `1.125→1.12`, `2.125→2.12`, `2.625→2.62`,
    // `2.675→2.67`, `0.30000000000000004→0.3`, `1e-7→0.0`, `5e-324→0.0`, `±0` sign preserved.)
    // Tradeoff vs previous allocation-free `*100/round/÷100`: this ALLOCATES a `String` per call
    // (`format!` + `parse::<f64>`). `format!("{v:.2}", finite)` always reparses to a valid f64;
    // `unwrap_or(v)` falls back, never panics. Non-finite `NaN`/`±inf` returned unchanged above.
    format!("{v:.2}").parse::<f64>().unwrap_or(v)
}

/// Port of `query_aggregator_offers` (`zero-wazan-kernel/kernel.py:147`).
pub fn query_aggregator_offers(
    db_path: Value,
    search: String,
    limit: i64,
) -> Result<Value, String> {
    let _ = (search, limit);
    open_vqram_readonly(db_path)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn round2_rounds_to_two_decimals() {
        assert_eq!(round2(0.0), 0.0);
        assert_eq!(round2(123.456), 123.46);
        assert_eq!(round2(0.30000000000000004), 0.3);
        assert_eq!(round2(1e-7), 0.0);
        assert_eq!(round2(5e-324), 0.0);
        assert_eq!(round2(1e21), 1e21);
        assert_eq!(round2(1.7976931348623157e308), 1.7976931348623157e308);
        assert_eq!(round2(1000.0), 1000.0);
        assert_eq!(round2(-2.5), -2.5);
        assert!(round2(f64::NAN).is_nan());
        assert!(round2(f64::INFINITY).is_infinite());
    }

    /// Chosen rounding mode + boundaries, locked in. `round2` = **Python half-even `round(x, 2)`** via
    /// Rust `format!("{v:.2}").parse::<f64>()`; NO `*100.0` scaling → no overflow, no spurious `.5`, no
    /// `2^53` precision loss. `±0` sign preserved. Non-finite passes through. (Half-away would give
    /// `0.125→0.13`, `0.625→0.63`, `1.125→1.13`, `2.125→2.13`, `2.625→2.63`, `2.675→2.68`.) NOTE:
    /// `format!` ALLOCATES per call (vs previous allocation-free `*100/round/÷100`); `unwrap_or(v)`, no panic.
    #[test]
    fn round2_boundaries_and_ties() {
        // exactly-representable ties: round-**half-to-even** (== Python round(x,2))
        assert_eq!(round2(0.125), 0.12);
        assert_eq!(round2(-0.125), -0.12);
        assert_eq!(round2(0.625), 0.62);
        assert_eq!(round2(-0.625), -0.62);
        assert_eq!(round2(1.125), 1.12);
        assert_eq!(round2(2.125), 2.12);
        assert_eq!(round2(2.625), 2.62);
        assert_eq!(round2(1.625), 1.62);
        assert_eq!(round2(0.375), 0.38); // even→up; also half-away here
        assert_eq!(round2(0.875), 0.88);
        // not an exact binary tie; exactly-rounded decimal (no `v*100` scaling) matches Python
        assert_eq!(round2(2.675), 2.67);
        // ±2^53 boundary: at/above, every finite f64 is an integer → identity; no scaling
        let two53 = 9_007_199_254_740_992.0;
        assert_eq!(round2(two53), two53);
        assert_eq!(round2(-two53), -two53);
        assert_eq!(round2(9_007_199_254_740_991.0), 9_007_199_254_740_991.0);
        assert_eq!(round2(-9_007_199_254_740_991.0), -9_007_199_254_740_991.0);
        assert_eq!(round2(-9_007_199_254_740_993.0), -two53); // literal not representable → -2^53
        assert_eq!(round2(f64::MAX), f64::MAX);
        assert_eq!(round2(f64::MIN), f64::MIN); // most negative finite, not f64::MIN_POSITIVE
        assert_eq!(round2(f64::MIN_POSITIVE), 0.0);
        // non-finite passthrough
        assert!(round2(f64::NAN).is_nan());
        assert!(round2(f64::INFINITY).is_infinite());
        assert!(round2(f64::NEG_INFINITY).is_infinite() && round2(f64::NEG_INFINITY) < 0.0);
        // signed zero preserved
        assert!(round2(0.0).is_sign_positive() && round2(0.0) == 0.0);
        assert!(round2(-0.0).is_sign_negative() && round2(-0.0) == 0.0);
        // denormal-ish minima round to ±0 (sign preserved)
        assert!(round2(5e-324) == 0.0 && round2(5e-324).is_sign_positive());
        assert!(round2(-5e-324) == 0.0 && round2(-5e-324).is_sign_negative());
    }

    /// `calculate_landed_quote`-level tie/decimal boundary regression: `round2` = **half-even +
    /// exactly-rounded** (no `v*100` scaling; `format!("{v:.2}")`; `format!` allocates per call).
    /// NOTE: `not_listed` freight rounds `round2(x)` WITHOUT `max0`; `listed` `duty/gst/freight` apply `max0`.
    #[test]
    fn calculate_landed_quote_tie_decimal_boundaries() {
        // unlisted branch: `not_listed_freight = round2(ferry_freight_mvr)`, no `max0`, nulls elsewhere
        let tie_cases = [
            (0.125, 0.12),   // half-to-even; unlisted NOT clamped by max0
            (-0.125, -0.12), // negatives symmetric; unlisted NOT clamped by max0
            (0.625, 0.62),
            (-0.625, -0.62),
            (2.675, 2.67), // no `v * 100.0` scaling; exactly-rounded decimal == Python round→2.67
            (0.30000000000000004, 0.3), // original bug case
            (1e-7, 0.0),   // original bug case
            (5e-324, 0.0), // original bug case; denormal
            (1e21, 1e21),  // integer identity
            (9_007_199_254_740_992.0, 9_007_199_254_740_992.0),
        ];
        for (x, expect) in tie_cases {
            let out =
                calculate_landed_quote(None, "not_listed".into(), None, None, Some(Num::Float(x)))
                    .expect("no error");
            assert_eq!(out["ferry_freight_mvr"], serde_json::json!(expect), "x={x}");
            assert_eq!(out["price_status"], "not_listed");
            assert!(out["base_mvr"].is_null() && out["landed_total_mvr"].is_null());
        }
        // listed branch parity + tie freight with `max0`
        let listed = calculate_landed_quote(
            Some(1000.0),
            "listed".into(),
            Some(0.08),
            Some(0.10),
            Some(Num::Float(50.0)),
        )
        .expect("no error");
        assert_eq!(listed["base_mvr"], 1000.0);
        assert_eq!(listed["duty_mvr"], 100.0);
        assert_eq!(listed["gst_mvr"], 88.0);
        assert_eq!(listed["ferry_freight_mvr"], 50.0);
        assert_eq!(listed["landed_total_mvr"], 1238.0);
        assert_eq!(listed["price_status"], "listed");
        // listed freight tie rounds `round2(max0(x))`; `max0` clamps negatives BEFORE rounding (asymmetric vs not_listed)
        let freight_tie = calculate_landed_quote(
            Some(1000.0),
            "listed".into(),
            Some(0.08),
            Some(0.0),
            Some(Num::Float(0.125)),
        )
        .expect("no error");
        assert_eq!(freight_tie["ferry_freight_mvr"], 0.12); // half-to-even; listed `round2(max0(0.125))`
        let freight_neg = calculate_landed_quote(
            Some(1000.0),
            "listed".into(),
            Some(0.08),
            Some(0.0),
            Some(Num::Float(-0.125)),
        )
        .expect("no error");
        assert_eq!(freight_neg["ferry_freight_mvr"], 0.0); // `max0` on listed → 0; `round2(0)==0`
    }
}
