//! Python bindings for `zero-wazan-kernel/`: generated from the signatures in `port.rs` by rust-anything.
//! Regenerate with `rust-anything refresh` after changing them.

use pyo3::prelude::*;
use serde_json::Value;

pub mod js;
pub mod port;
pub mod pyconv;
pub mod pynum;

#[allow(unused_imports)]
use pynum::Num;

fn error(message: String) -> PyErr {
    use pyo3::exceptions as e;
    let (kind, text) = message.split_once(": ").unwrap_or(("", message.as_str()));
    let text = text.to_string();
    match kind {
        "TypeError" => e::PyTypeError::new_err(text),
        "KeyError" => e::PyKeyError::new_err(text),
        "IndexError" => e::PyIndexError::new_err(text),
        "OverflowError" => e::PyOverflowError::new_err(text),
        "ZeroDivisionError" => e::PyZeroDivisionError::new_err(text),
        "AttributeError" => e::PyAttributeError::new_err(text),
        "RuntimeError" => e::PyRuntimeError::new_err(text),
        "NotImplementedError" => e::PyNotImplementedError::new_err(text),
        "LookupError" => e::PyLookupError::new_err(text),
        "ArithmeticError" => e::PyArithmeticError::new_err(text),
        "UnicodeError" => e::PyUnicodeError::new_err(text),
        "ValueError" => e::PyValueError::new_err(text),
        _ => e::PyValueError::new_err(message),
    }
}

fn open_vqram_readonly_inner(db_path: Bound<'_, PyAny>) -> Result<Value, String> {
    let db_path: Value = crate::pyconv::FromPy::from_py(&db_path)?;
    let out = port::open_vqram_readonly(db_path)?;
    Ok(out)
}

/// `open_vqram_readonly`.
#[pyfunction]
#[pyo3(name = "open_vqram_readonly", signature = (db_path))]
fn open_vqram_readonly(py: Python<'_>, db_path: Bound<'_, PyAny>) -> PyResult<Py<PyAny>> {
    open_vqram_readonly_inner(db_path)
        .map_err(error)
        .and_then(|v| crate::pyconv::ToPy::to_py(&v, py))
}

fn calculate_landed_quote_inner(
    price_mvr: Option<f64>,
    price_status: String,
    gst_rate: Option<f64>,
    duty_rate: Option<f64>,
    ferry_freight_mvr: Option<Bound<'_, PyAny>>,
) -> Result<Value, String> {
    let ferry_freight_mvr: Option<Num> = match &ferry_freight_mvr {
        None => None,
        Some(v) => Some(crate::pyconv::FromPy::from_py(v)?),
    };
    let out = port::calculate_landed_quote(
        price_mvr,
        price_status,
        gst_rate,
        duty_rate,
        ferry_freight_mvr,
    )?;
    Ok(out)
}

/// `calculate_landed_quote`.
#[pyfunction]
#[pyo3(name = "calculate_landed_quote", signature = (price_mvr, price_status, gst_rate=0.08, duty_rate=0.0, ferry_freight_mvr=None))]
fn calculate_landed_quote(
    py: Python<'_>,
    price_mvr: Option<f64>,
    price_status: String,
    gst_rate: Option<f64>,
    duty_rate: Option<f64>,
    ferry_freight_mvr: Option<Bound<'_, PyAny>>,
) -> PyResult<Py<PyAny>> {
    calculate_landed_quote_inner(
        price_mvr,
        price_status,
        gst_rate,
        duty_rate,
        ferry_freight_mvr,
    )
    .map_err(error)
    .and_then(|v| crate::pyconv::ToPy::to_py(&v, py))
}

fn query_aggregator_offers_inner(
    db_path: Bound<'_, PyAny>,
    search: String,
    limit: i64,
) -> Result<Value, String> {
    let db_path: Value = crate::pyconv::FromPy::from_py(&db_path)?;
    let out = port::query_aggregator_offers(db_path, search, limit)?;
    Ok(out)
}

/// `query_aggregator_offers`.
#[pyfunction]
#[pyo3(name = "query_aggregator_offers", signature = (db_path, search=String::from(""), limit=20))]
fn query_aggregator_offers(
    py: Python<'_>,
    db_path: Bound<'_, PyAny>,
    search: String,
    limit: i64,
) -> PyResult<Py<PyAny>> {
    query_aggregator_offers_inner(db_path, search, limit)
        .map_err(error)
        .and_then(|v| crate::pyconv::ToPy::to_py(&v, py))
}

#[pymodule]
#[pyo3(name = "_native")]
fn native_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(open_vqram_readonly, m)?)?;
    m.add_function(wrap_pyfunction!(calculate_landed_quote, m)?)?;
    m.add_function(wrap_pyfunction!(query_aggregator_offers, m)?)?;
    Ok(())
}
