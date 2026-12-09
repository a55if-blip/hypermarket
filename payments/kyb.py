"""Seller KYB (know-your-business) workflow states and trade gating.

A seller may trade only when approved with a linked, bank-approved
merchant account and complete evidence. This module stores no identity
documents and makes no eKYC compliance claim — document handling,
sanctions/PEP screening, and ongoing monitoring are allocated between
the marketplace, the bank, and any licensed PSP in
docs/payments/kyb-and-compliance.md.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

REQUIRED_EVIDENCE = (
    "business_registration",
    "beneficial_owners",
    "bank_account_verification",
    "merchant_account_approval",
)

STATUS_DRAFT = "draft"
STATUS_SUBMITTED = "submitted"
STATUS_APPROVED = "approved"
STATUS_REJECTED = "rejected"
STATUS_SUSPENDED = "suspended"


class KYBError(ValueError):
    pass


@dataclass(frozen=True)
class SellerKYB:
    seller_id: str
    legal_name: str
    status: str = STATUS_DRAFT
    evidence: frozenset = field(default_factory=frozenset)
    merchant_account_id: str | None = None
    suspension_reason: str | None = None
    decided_by: str | None = None

    def can_trade(self) -> bool:
        return (self.status == STATUS_APPROVED
                and bool(self.merchant_account_id)
                and set(REQUIRED_EVIDENCE) <= set(self.evidence))


def submit(seller: SellerKYB) -> SellerKYB:
    if seller.status != STATUS_DRAFT:
        raise KYBError(f"cannot submit from {seller.status!r}")
    return replace(seller, status=STATUS_SUBMITTED)


def provide_evidence(seller: SellerKYB, item: str) -> SellerKYB:
    if item not in REQUIRED_EVIDENCE:
        raise KYBError(f"unknown evidence item {item!r}")
    if seller.status not in (STATUS_DRAFT, STATUS_SUBMITTED):
        raise KYBError(f"cannot add evidence in status {seller.status!r}")
    return replace(seller, evidence=frozenset(set(seller.evidence) | {item}))


def next_required(seller: SellerKYB) -> str | None:
    for item in REQUIRED_EVIDENCE:
        if item not in seller.evidence:
            return item
    return None


def approve(seller: SellerKYB, *, actor: str, merchant_account_id: str) -> SellerKYB:
    if seller.status != STATUS_SUBMITTED:
        raise KYBError(
            f"cannot approve from status {seller.status!r}; seller must be submitted")
    if not actor or not actor.strip():
        raise KYBError("a named approver is required")
    if not merchant_account_id:
        raise KYBError("approval requires a bank-approved merchant account")
    missing = next_required(seller)
    if missing:
        raise KYBError(f"cannot approve: evidence missing ({missing})")
    return replace(seller, status=STATUS_APPROVED,
                   merchant_account_id=merchant_account_id,
                   decided_by=actor.strip(), suspension_reason=None)


def reject(seller: SellerKYB, *, actor: str, reason: str) -> SellerKYB:
    if not actor or not actor.strip():
        raise KYBError("a named actor is required")
    return replace(seller, status=STATUS_REJECTED, decided_by=actor.strip(),
                   suspension_reason=reason.strip() or "rejected")


def suspend(seller: SellerKYB, *, reason: str) -> SellerKYB:
    if seller.status != STATUS_APPROVED:
        raise KYBError("only an approved seller can be suspended")
    return replace(seller, status=STATUS_SUSPENDED,
                   suspension_reason=reason.strip() or "suspended")
