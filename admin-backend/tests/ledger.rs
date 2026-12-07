use std::collections::HashMap;

use admin_backend::ledger::{self, LedgerError, ReconOutcome};

#[test]
fn sum_checked_sums_exact_minor_unit_amounts() {
    let total = ledger::sum_checked(&[100, 250, 49]).expect("sum must not overflow");
    assert_eq!(total, 399);
}

#[test]
fn sum_checked_uses_checked_arithmetic_and_reports_overflow() {
    // i128 intermediates: adding 1 to i128::MAX must fail loudly, never wrap.
    assert_eq!(
        ledger::sum_checked(&[i128::MAX, 1]),
        Err(LedgerError::Overflow)
    );
}

#[test]
fn negate_mirrors_amount_for_exact_reversal() {
    assert_eq!(ledger::negate(125).expect("negate must not overflow"), -125);
    assert_eq!(ledger::negate(-125).expect("negate must not overflow"), 125);
    assert_eq!(ledger::negate(0).expect("negate must not overflow"), 0);
    // i128::MIN has no valid negation without overflow.
    assert_eq!(ledger::negate(i128::MIN), Err(LedgerError::Overflow));
}

#[test]
fn require_balanced_accepts_exact_debit_credit_match() {
    assert!(ledger::require_balanced(100, 100).is_ok());
}

#[test]
fn require_balanced_rejects_any_mismatch_without_tolerance() {
    assert_eq!(
        ledger::require_balanced(100, 101),
        Err(LedgerError::DebitCreditMismatch {
            debits: 100,
            credits: 101
        })
    );
}

#[test]
fn reconcile_currency_reconciles_when_liabilities_match_balance_and_no_surplus() {
    let outcome = ledger::reconcile_currency("MVR", 100, 100, 0);
    assert_eq!(
        outcome,
        ReconOutcome::Reconciled {
            currency: "MVR".to_string(),
            identified_surplus_minor: 0,
        }
    );
}

#[test]
fn reconcile_currency_flags_shortfall_as_critical_alert() {
    // liabilities (150) > custodian balance (100) → under-collateralised → critical alert.
    let outcome = ledger::reconcile_currency("MVR", 150, 100, 0);
    assert_eq!(
        outcome,
        ReconOutcome::ShortfallCriticalAlert {
            currency: "MVR".to_string(),
            liabilities_minor: 150,
            custodian_balance_minor: 100,
        }
    );
}

#[test]
fn reconcile_currency_permits_explained_surplus_only() {
    // surplus = balance - liabilities = 20, identified surplus = 20 → explained → reconciled.
    let outcome = ledger::reconcile_currency("MVR", 80, 100, 20);
    assert_eq!(
        outcome,
        ReconOutcome::Reconciled {
            currency: "MVR".to_string(),
            identified_surplus_minor: 20,
        }
    );
}

#[test]
fn reconcile_currency_flags_unexplained_surplus_for_classification() {
    // surplus = 20, identified surplus = 0 → unexplained → exception requiring classification.
    let outcome = ledger::reconcile_currency("MVR", 80, 100, 0);
    assert_eq!(
        outcome,
        ReconOutcome::UnexplainedSurplus {
            currency: "MVR".to_string(),
            surplus_minor: 20,
            identified_surplus_minor: 0,
        }
    );
}

#[test]
fn reconcile_by_currency_reports_outcome_per_currency() {
    let mut liabilities = HashMap::new();
    liabilities.insert("MVR".to_string(), 100);

    let mut balances = HashMap::new();
    balances.insert("MVR".to_string(), 100);

    let mut identified = HashMap::new();
    identified.insert("MVR".to_string(), 0);

    let outcomes = ledger::reconcile_by_currency(&liabilities, &balances, &identified);
    assert_eq!(outcomes.len(), 1);
    assert_eq!(
        outcomes[0].1,
        ReconOutcome::Reconciled {
            currency: "MVR".to_string(),
            identified_surplus_minor: 0,
        }
    );
}

#[test]
fn round_half_even_rounds_ties_to_even() {
    // Exact halves round to the even neighbour, not away from zero.
    assert_eq!(ledger::round_half_even_ratio(1, 2), Ok(0)); // 0.5 -> 0
    assert_eq!(ledger::round_half_even_ratio(3, 2), Ok(2)); // 1.5 -> 2
    assert_eq!(ledger::round_half_even_ratio(5, 2), Ok(2)); // 2.5 -> 2
    assert_eq!(ledger::round_half_even_ratio(7, 2), Ok(4)); // 3.5 -> 4
    assert_eq!(ledger::round_half_even_ratio(-1, 2), Ok(0)); // -0.5 -> 0
    assert_eq!(ledger::round_half_even_ratio(-5, 2), Ok(-2)); // -2.5 -> -2
    assert_eq!(ledger::round_half_even_ratio(-7, 2), Ok(-4)); // -3.5 -> -4
    // Non-ties round to nearest.
    assert_eq!(ledger::round_half_even_ratio(10, 3), Ok(3)); // 3.33 -> 3
    assert_eq!(ledger::round_half_even_ratio(11, 3), Ok(4)); // 3.67 -> 4
    assert_eq!(ledger::round_half_even_ratio(100, 100), Ok(1));
    assert_eq!(ledger::round_half_even_ratio(-10, 3), Ok(-3));
    // Denominator sign participates in the result sign.
    assert_eq!(ledger::round_half_even_ratio(7, -2), Ok(-4));
}

#[test]
fn round_half_even_reversal_mirrors_exactly() {
    // A4: round(-x) == -round(x) for every input, so reversals post to the cent.
    for num in [-9i128, -7, -5, -3, -1, 0, 1, 3, 5, 7, 9] {
        for den in [1i128, 2, 3, 4, 7, -2, -3] {
            assert_eq!(
                ledger::round_half_even_ratio(-num, den),
                ledger::round_half_even_ratio(num, den).map(|v| -v),
                "asymmetry at num={num} den={den}"
            );
        }
    }
}

#[test]
fn round_half_even_handles_the_full_i128_domain() {
    // Zero denominator is undefined, never a silent value.
    assert_eq!(
        ledger::round_half_even_ratio(1, 0),
        Err(LedgerError::Overflow)
    );
    // i128::MIN has no absolute value.
    assert_eq!(
        ledger::round_half_even_ratio(i128::MIN, 1),
        Err(LedgerError::Overflow)
    );
    assert_eq!(
        ledger::round_half_even_ratio(1, i128::MIN),
        Err(LedgerError::Overflow)
    );
    // r just above half of d: rounds up without overflowing r * 2.
    assert_eq!(ledger::round_half_even_ratio(i128::MAX - 1, i128::MAX), Ok(1));
    assert_eq!(ledger::round_half_even_ratio(i128::MAX, i128::MAX), Ok(1));
    assert_eq!(ledger::round_half_even_ratio(i128::MAX - 2, i128::MAX), Ok(1));
    // Exactly half of i128::MAX... not representable, but r == d - r is checked:
    assert_eq!(ledger::round_half_even_ratio(0, i128::MAX), Ok(0));
}

#[test]
fn to_sqlite_i64_roundtrips_in_range_and_rejects_out_of_range() {
    assert_eq!(ledger::to_sqlite_i64(0), Ok(0));
    assert_eq!(ledger::to_sqlite_i64(12_345), Ok(12_345));
    assert_eq!(ledger::to_sqlite_i64(-12_345), Ok(-12_345));
    assert_eq!(ledger::to_sqlite_i64(i64::MAX as i128), Ok(i64::MAX));
    assert_eq!(ledger::to_sqlite_i64(i64::MIN as i128), Ok(i64::MIN));
    // Never silently truncates at the persistence boundary.
    assert_eq!(
        ledger::to_sqlite_i64(i64::MAX as i128 + 1),
        Err(LedgerError::Overflow)
    );
    assert_eq!(
        ledger::to_sqlite_i64(i64::MIN as i128 - 1),
        Err(LedgerError::Overflow)
    );
    assert_eq!(
        ledger::to_sqlite_i64(i128::MAX),
        Err(LedgerError::Overflow)
    );
    assert_eq!(
        ledger::to_sqlite_i64(i128::MIN),
        Err(LedgerError::Overflow)
    );
}

#[test]
fn split_commission_conserves_the_gross_exactly() {
    for gross in [1i128, 99, 100, 550, 100_000, 12_345_678] {
        for bps in [0u32, 1, 500, 2_500, 9_999, 10_000] {
            let split = ledger::split_commission(gross, bps).expect("valid split");
            assert_eq!(split.fee + split.net, gross, "gross={gross} bps={bps}");
            assert!(split.fee >= 0 && split.net >= 0);
        }
    }
}

#[test]
fn split_commission_uses_a4_ties_to_even() {
    // 5% of 10 = 0.5 -> ties to even -> 0; 5% of 30 = 1.5 -> 2.
    assert_eq!(ledger::split_commission(10, 500), Ok(ledger::CommissionSplit { fee: 0, net: 10 }));
    assert_eq!(ledger::split_commission(30, 500), Ok(ledger::CommissionSplit { fee: 2, net: 28 }));
    // 5% of 100_000 = 5000 exactly.
    assert_eq!(
        ledger::split_commission(100_000, 500),
        Ok(ledger::CommissionSplit { fee: 5_000, net: 95_000 })
    );
}

#[test]
fn split_commission_rejects_invalid_inputs() {
    assert_eq!(
        ledger::split_commission(0, 500),
        Err(LedgerError::NonPositiveAmount)
    );
    assert_eq!(
        ledger::split_commission(-1, 500),
        Err(LedgerError::NonPositiveAmount)
    );
    assert_eq!(
        ledger::split_commission(100, 10_001),
        Err(LedgerError::InvalidBasisPoints { bps: 10_001 })
    );
    // i128::MAX * 500 overflows before rounding: loud, never wrapped.
    assert_eq!(
        ledger::split_commission(i128::MAX, 500),
        Err(LedgerError::Overflow)
    );
}

#[test]
fn split_commission_at_full_rate_leaves_nothing_to_the_seller() {
    assert_eq!(
        ledger::split_commission(777, 10_000),
        Ok(ledger::CommissionSplit { fee: 777, net: 0 })
    );
}
