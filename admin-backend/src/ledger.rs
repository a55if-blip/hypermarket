//! Exact minor-unit ledger and reconciliation arithmetic.
//!
//! Monetary amounts are held as integer minor units (MVR laari / cents) — never
//! floats. All sums use checked arithmetic with `i128` intermediates so no value
//! can silently overflow or drift (amendment 2026-12-04: checked arithmetic, i128
//! intermediates).

use std::collections::{BTreeSet, HashMap};

/// Monetary amount in integer minor units.
pub type MinorUnits = i128;

/// Errors from the exact-arithmetic core.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LedgerError {
    /// An arithmetic operation overflowed; no silent wraparound is permitted.
    Overflow,
    /// Exact debit == credit equality failed (FR-005, A3); no tolerance band.
    DebitCreditMismatch {
        debits: MinorUnits,
        credits: MinorUnits,
    },
    /// A journal must post at least one leg.
    EmptyJournal,
    /// Leg amounts are positive minor units; the direction carries the sign.
    NonPositiveAmount,
    /// A6: client-liability money can never mix with operating money in one journal.
    AccountClassConflict,
    /// A6: one journal can never span the mal_dev and wazan legal entities.
    LegalEntityConflict,
    /// One journal must settle in a single currency.
    CurrencyConflict,
    /// A leg references an account that does not exist.
    UnknownAccount,
    /// A commission rate outside 0..=10000 basis points was requested.
    InvalidBasisPoints { bps: u32 },
}

impl std::fmt::Display for LedgerError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            LedgerError::Overflow => write!(f, "ledger arithmetic overflow"),
            LedgerError::DebitCreditMismatch { debits, credits } => {
                write!(f, "debit {debits} != credit {credits}")
            }
            LedgerError::EmptyJournal => write!(f, "journal has no legs"),
            LedgerError::NonPositiveAmount => write!(f, "leg amounts must be positive minor units"),
            LedgerError::AccountClassConflict => {
                write!(f, "A6: client_liability cannot mix with operating")
            }
            LedgerError::LegalEntityConflict => {
                write!(f, "A6: journal cannot span legal entities")
            }
            LedgerError::CurrencyConflict => write!(f, "journal spans multiple currencies"),
            LedgerError::UnknownAccount => write!(f, "journal references an unknown account"),
            LedgerError::InvalidBasisPoints { bps } => {
                write!(f, "commission rate {bps} bps is outside 0..=10000")
            }
        }
    }
}

impl std::error::Error for LedgerError {}

/// Sum an exact list of minor-unit amounts with checked arithmetic.
pub fn sum_checked(amounts: &[MinorUnits]) -> Result<MinorUnits, LedgerError> {
    let mut total: MinorUnits = 0;
    for &amount in amounts {
        total = total.checked_add(amount).ok_or(LedgerError::Overflow)?;
    }
    Ok(total)
}

/// Negate an amount for a reversal; must not overflow (A4: reversal mirrors original exactly).
pub fn negate(amount: MinorUnits) -> Result<MinorUnits, LedgerError> {
    amount.checked_neg().ok_or(LedgerError::Overflow)
}

/// Exact debit == credit equality for a posted journal (FR-005, A3); no tolerance band.
pub fn require_balanced(
    debits_total: MinorUnits,
    credits_total: MinorUnits,
) -> Result<(), LedgerError> {
    if debits_total != credits_total {
        return Err(LedgerError::DebitCreditMismatch {
            debits: debits_total,
            credits: credits_total,
        });
    }
    Ok(())
}

/// Round `num / den` to the nearest integer, ties to even (A4).
///
/// Pure integer arithmetic: no floats and no tolerance band. The sign is applied
/// after rounding, so `round_half_even_ratio(-num, den) == -round_half_even_ratio(num, den)`
/// holds identically and a reversal mirrors its original posting to the exact
/// minor unit. Ties are compared as `r` vs `d - r` (never `2 * r`) so no
/// intermediate overflows near `i128::MAX`.
///
/// Operands whose magnitude is not representable (`i128::MIN`) and a zero
/// denominator fail loudly with [`LedgerError::Overflow`]; no silent wrap.
pub fn round_half_even_ratio(num: i128, den: i128) -> Result<i128, LedgerError> {
    if den == 0 {
        return Err(LedgerError::Overflow);
    }
    let sign = if (num < 0) ^ (den < 0) { -1 } else { 1 };
    let n = num.checked_abs().ok_or(LedgerError::Overflow)?;
    let d = den.checked_abs().ok_or(LedgerError::Overflow)?;
    let q = n / d;
    let r = n % d;
    // r < d, so `d - r` cannot underflow; comparing avoids `2 * r` overflow.
    let complement = d - r;
    let rounded = if r > complement || (r == complement && (q & 1) == 1) {
        q.checked_add(1).ok_or(LedgerError::Overflow)?
    } else {
        q
    };
    rounded.checked_mul(sign).ok_or(LedgerError::Overflow)
}

/// Platform commission and the seller's remainder of a gross amount.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CommissionSplit {
    /// Platform fee in minor units.
    pub fee: MinorUnits,
    /// Seller remainder in minor units; `fee + net == gross` exactly.
    pub net: MinorUnits,
}

/// Highest valid commission rate (100%).
pub const MAX_COMMISSION_BPS: u32 = 10_000;

/// Split `gross` minor units into a platform fee at `bps` basis points and the
/// seller remainder, using the A4 rounding rule (ties to even) so the split is
/// deterministic and a reversal mirrors it exactly. `fee + net == gross` always.
pub fn split_commission(gross: MinorUnits, bps: u32) -> Result<CommissionSplit, LedgerError> {
    if gross <= 0 {
        return Err(LedgerError::NonPositiveAmount);
    }
    if bps > MAX_COMMISSION_BPS {
        return Err(LedgerError::InvalidBasisPoints { bps });
    }
    let scaled = gross
        .checked_mul(i128::from(bps))
        .ok_or(LedgerError::Overflow)?;
    let fee = round_half_even_ratio(scaled, i128::from(MAX_COMMISSION_BPS))?
        .clamp(0, gross);
    let net = gross.checked_sub(fee).ok_or(LedgerError::Overflow)?;
    Ok(CommissionSplit { fee, net })
}

/// Checked narrowing of a minor-unit amount to SQLite's 64-bit INTEGER storage.
///
/// Keeps `MinorUnits` (`i128`) as the arithmetic domain while guaranteeing the
/// persistence boundary never silently truncates: any value outside `i64` is a
/// loud overflow error.
pub fn to_sqlite_i64(value: MinorUnits) -> Result<i64, LedgerError> {
    i64::try_from(value).map_err(|_| LedgerError::Overflow)
}

/// Outcome of the refined per-currency safeguarding invariant (FR-005b).
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ReconOutcome {
    /// Reconciled: liabilities ≤ custodian balance and surplus (if any) fully identified.
    Reconciled {
        currency: String,
        identified_surplus_minor: MinorUnits,
    },
    /// liabilities > custodian balance → under-collateralisation → critical alert.
    ShortfallCriticalAlert {
        currency: String,
        liabilities_minor: MinorUnits,
        custodian_balance_minor: MinorUnits,
    },
    /// surplus ≠ identified surplus → unexplained surplus → exception requiring classification; not silently absorbed.
    UnexplainedSurplus {
        currency: String,
        surplus_minor: MinorUnits,
        identified_surplus_minor: MinorUnits,
    },
}

/// Apply the refined per-currency safeguarding invariant (FR-005b, amended).
pub fn reconcile_currency(
    currency: &str,
    liabilities_minor: MinorUnits,
    custodian_balance_minor: MinorUnits,
    identified_surplus_minor: MinorUnits,
) -> ReconOutcome {
    if liabilities_minor > custodian_balance_minor {
        return ReconOutcome::ShortfallCriticalAlert {
            currency: currency.to_string(),
            liabilities_minor,
            custodian_balance_minor,
        };
    }
    let surplus_minor = custodian_balance_minor - liabilities_minor;
    if surplus_minor != identified_surplus_minor {
        return ReconOutcome::UnexplainedSurplus {
            currency: currency.to_string(),
            surplus_minor,
            identified_surplus_minor,
        };
    }
    ReconOutcome::Reconciled {
        currency: currency.to_string(),
        identified_surplus_minor,
    }
}

/// Reconcile every currency seen across the liability, balance, and surplus maps.
pub fn reconcile_by_currency(
    liabilities_by_currency: &HashMap<String, MinorUnits>,
    custodian_balances_by_currency: &HashMap<String, MinorUnits>,
    identified_surplus_by_currency: &HashMap<String, MinorUnits>,
) -> Vec<(String, ReconOutcome)> {
    let mut currencies: BTreeSet<String> = BTreeSet::new();
    currencies.extend(liabilities_by_currency.keys().cloned());
    currencies.extend(custodian_balances_by_currency.keys().cloned());
    currencies.extend(identified_surplus_by_currency.keys().cloned());
    currencies
        .into_iter()
        .map(|currency| {
            let liabilities_minor = liabilities_by_currency.get(&currency).copied().unwrap_or(0);
            let custodian_balance_minor = custodian_balances_by_currency
                .get(&currency)
                .copied()
                .unwrap_or(0);
            let identified_surplus_minor = identified_surplus_by_currency
                .get(&currency)
                .copied()
                .unwrap_or(0);
            (
                currency.clone(),
                reconcile_currency(
                    &currency,
                    liabilities_minor,
                    custodian_balance_minor,
                    identified_surplus_minor,
                ),
            )
        })
        .collect()
}

/* ---------- journal validation (Phase 2, Layer 2: pure, WASM-portable) ---------- */

/// Legal entity that owns an account (FR-001, A10).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub enum LegalEntity {
    MalDev,
    Wazan,
}

impl LegalEntity {
    pub fn as_str(self) -> &'static str {
        match self {
            LegalEntity::MalDev => "mal_dev",
            LegalEntity::Wazan => "wazan",
        }
    }

    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "mal_dev" => Some(LegalEntity::MalDev),
            "wazan" => Some(LegalEntity::Wazan),
            _ => None,
        }
    }
}

/// Account class: the segregation boundary is `client_liability` vs `operating` (A6).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub enum AccountClass {
    ClientLiability,
    Custodian,
    Operating,
    Clearing,
}

impl AccountClass {
    pub fn as_str(self) -> &'static str {
        match self {
            AccountClass::ClientLiability => "client_liability",
            AccountClass::Custodian => "custodian",
            AccountClass::Operating => "operating",
            AccountClass::Clearing => "clearing",
        }
    }

    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "client_liability" => Some(AccountClass::ClientLiability),
            "custodian" => Some(AccountClass::Custodian),
            "operating" => Some(AccountClass::Operating),
            "clearing" => Some(AccountClass::Clearing),
            _ => None,
        }
    }
}

/// Which side of the journal a leg posts to.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LegDirection {
    Debit,
    Credit,
}

impl LegDirection {
    pub fn as_str(self) -> &'static str {
        match self {
            LegDirection::Debit => "debit",
            LegDirection::Credit => "credit",
        }
    }

    pub fn opposite(self) -> Self {
        match self {
            LegDirection::Debit => LegDirection::Credit,
            LegDirection::Credit => LegDirection::Debit,
        }
    }
}

/// One intended posting, expressed in exact minor units.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct JournalLeg {
    pub account_id: String,
    pub direction: LegDirection,
    pub amount_minor: MinorUnits,
}

/// The account facts the pure validator needs.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AccountSnapshot {
    pub legal_entity: LegalEntity,
    pub class: AccountClass,
    pub currency: String,
}

/// Exact per-journal totals after validation.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct JournalTotals {
    pub debits: MinorUnits,
    pub credits: MinorUnits,
}

/// Pure journal validator: exact conservation (A3), A6 segregation, single
/// entity, single currency, positive legs, and i64 persistence bounds.
/// Performs no I/O and allocates only the sets it compares.
pub fn validate_journal(
    legs: &[JournalLeg],
    accounts: &HashMap<String, AccountSnapshot>,
) -> Result<JournalTotals, LedgerError> {
    if legs.is_empty() {
        return Err(LedgerError::EmptyJournal);
    }
    let mut classes: BTreeSet<AccountClass> = BTreeSet::new();
    let mut entities: BTreeSet<LegalEntity> = BTreeSet::new();
    let mut currencies: BTreeSet<&str> = BTreeSet::new();
    let mut debits: MinorUnits = 0;
    let mut credits: MinorUnits = 0;
    for leg in legs {
        if leg.amount_minor <= 0 {
            return Err(LedgerError::NonPositiveAmount);
        }
        to_sqlite_i64(leg.amount_minor)?;
        let account = accounts
            .get(&leg.account_id)
            .ok_or(LedgerError::UnknownAccount)?;
        classes.insert(account.class);
        entities.insert(account.legal_entity);
        currencies.insert(account.currency.as_str());
        match leg.direction {
            LegDirection::Debit => {
                debits = debits.checked_add(leg.amount_minor).ok_or(LedgerError::Overflow)?
            }
            LegDirection::Credit => {
                credits = credits
                    .checked_add(leg.amount_minor)
                    .ok_or(LedgerError::Overflow)?
            }
        }
    }
    if classes.contains(&AccountClass::ClientLiability) && classes.contains(&AccountClass::Operating) {
        return Err(LedgerError::AccountClassConflict);
    }
    if entities.len() > 1 {
        return Err(LedgerError::LegalEntityConflict);
    }
    if currencies.len() > 1 {
        return Err(LedgerError::CurrencyConflict);
    }
    require_balanced(debits, credits)?;
    Ok(JournalTotals { debits, credits })
}

/* ---------- 4-bit phase dispatch (3-6-9 lifecycle) ---------- */

/// Harvest: collect the intended legs.
pub const MASK_INTENT_HARVEST: u8 = 0x3;
/// Conserve: verify debit == credit in i128 and the i64 persistence bound.
pub const MASK_ACTION_CONSERVE: u8 = 0x6;
/// Dissolve: commit and return to vacuum.
pub const MASK_VOID_DISSOLVE: u8 = 0x9;

/// Advance the stateless 4-bit journal lifecycle:
/// `0x3 -> 0x6 (conserve) -> 0x9 (dissolve) -> 0x0 (vacuum)`.
pub fn dispatch_journal_phase(
    mask: u8,
    debits: MinorUnits,
    credits: MinorUnits,
) -> Result<u8, LedgerError> {
    match mask & 0xF {
        MASK_INTENT_HARVEST => Ok(MASK_ACTION_CONSERVE),
        MASK_ACTION_CONSERVE => {
            require_balanced(debits, credits)?;
            let _ = to_sqlite_i64(debits)?;
            Ok(MASK_VOID_DISSOLVE)
        }
        MASK_VOID_DISSOLVE => Ok(0x0),
        _ => Err(LedgerError::Overflow),
    }
}
