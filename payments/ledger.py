"""Double-entry journal construction/validation for marketplace money.

This module mirrors the invariants of the authoritative Rust ledger in
admin-backend (balanced journals, half-even commission splits, and the
A6 rule that client-liability money never mixes with operating money in
one journal) for the Python orchestration layer. It is an accounting
record only — it is NOT a wallet, holds no customer funds, and settles
nothing: in the seller-direct model, buyer funds move bank→seller and
Hypermarket books only its invoiced commission (see
docs/payments/funds-flow.md).
"""
from __future__ import annotations

from dataclasses import dataclass


class LedgerError(ValueError):
    pass


@dataclass(frozen=True)
class JournalLeg:
    journal_id: str
    account: str
    direction: str  # debit | credit
    amount_minor: int
    currency: str
    created_at: str


_KNOWN_ACCOUNT_PREFIXES = (
    "client_liability", "operating", "commission_", "provider_",
    "seller_", "bank_", "custodian", "clearing", "receivable",
    "revenue", "payable", "cash_", "equity_", "expense_",
)


def _account_class(account: str) -> str | None:
    """Case-insensitive class; None for unknown accounts (fail closed)."""
    lowered = account.lower()
    if lowered.startswith("client_liability"):
        return "client_liability"
    if lowered.startswith("operating"):
        return "operating"
    if lowered.startswith(_KNOWN_ACCOUNT_PREFIXES):
        return "other"
    return None


def validate_balanced(legs: list[JournalLeg]) -> None:
    if not legs:
        raise LedgerError("empty journal")
    journals = {l.journal_id for l in legs}
    if len(journals) != 1:
        raise LedgerError(f"legs span multiple journals: {sorted(journals)}")
    currencies = {l.currency for l in legs}
    if len(currencies) != 1:
        raise LedgerError(f"journal mixes currencies: {sorted(currencies)}")
    debits = credits = 0
    for leg in legs:
        if leg.amount_minor <= 0:
            raise LedgerError("leg amount_minor must be positive")
        if leg.direction == "debit":
            debits += leg.amount_minor
        elif leg.direction == "credit":
            credits += leg.amount_minor
        else:
            raise LedgerError(f"bad direction {leg.direction!r}")
    if debits != credits or debits == 0:
        raise LedgerError(f"unbalanced journal: debits={debits} credits={credits}")
    classes = set()
    for leg in legs:
        cls = _account_class(leg.account)
        if cls is None:
            raise LedgerError(f"unknown account {leg.account!r} (fail closed)")
        classes.add(cls)
    if {"client_liability", "operating"} <= classes:
        raise LedgerError("A6: client_liability cannot mix with operating")


def commission_minor(gross_minor: int, commission_bps: int) -> int:
    """Half-even rounding of gross * bps / 10000 (matches ledger.rs)."""
    if gross_minor < 0 or commission_bps < 0 or commission_bps > 10000:
        raise LedgerError("gross must be >= 0 and commission_bps within 0..=10000")
    q, r = divmod(gross_minor * commission_bps, 10000)
    twice = r * 2
    if twice > 10000 or (twice == 10000 and q % 2 == 1):
        q += 1
    return q


def build_commission_journal(*, journal_id: str, gross_minor: int,
                             commission_bps: int, receivable_account: str,
                             revenue_account: str, currency: str = "MVR",
                             created_at: str) -> list[JournalLeg]:
    """Book Hypermarket's commission (invoiced to the seller separately).

    Seller proceeds are never Hypermarket funds: this journal touches
    only commission receivable/revenue accounts.
    """
    amount = commission_minor(gross_minor, commission_bps)
    if amount <= 0:
        return []
    legs = [
        JournalLeg(journal_id, receivable_account, "debit", amount, currency, created_at),
        JournalLeg(journal_id, revenue_account, "credit", amount, currency, created_at),
    ]
    validate_balanced(legs)
    return legs
