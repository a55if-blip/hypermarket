"""Common payment-provider interface (bank/PSP adapters implement this).

Deliberately provider-neutral. Real BML/MIB/PSP adapters are implemented
only against documentation and test environments supplied by those
institutions — no bank API is invented or scraped here. Funds flow is
seller-direct (see docs/payments/funds-flow.md): each order names exactly
one seller and that seller's approved merchant account.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


class PaymentError(ValueError):
    pass


class CallbackVerificationError(PaymentError):
    pass


@dataclass(frozen=True)
class PaymentRequest:
    order_id: str
    seller_id: str
    merchant_account_id: str
    amount_minor: int
    currency: str
    idempotency_key: str


@dataclass(frozen=True)
class PaymentResult:
    intent_id: str
    external_id: str
    status: str  # pending | succeeded | failed
    amount_minor: int
    currency: str
    seller_id: str
    merchant_account_id: str


@dataclass(frozen=True)
class CallbackEvent:
    intent_id: str
    external_id: str
    status: str
    amount_minor: int
    currency: str


@dataclass(frozen=True)
class RefundResult:
    refund_id: str
    intent_id: str
    external_id: str
    status: str
    amount_minor: int
    currency: str


@runtime_checkable
class PaymentProvider(Protocol):
    name: str

    def create_payment(self, request: PaymentRequest) -> PaymentResult: ...
    def get_payment_status(self, intent_id: str) -> str: ...
    def verify_callback(self, payload: dict, signature: str) -> CallbackEvent: ...
    def refund_payment(self, intent_id: str, *, amount_minor: int,
                       idempotency_key: str) -> RefundResult: ...
    def get_settlement_report(self) -> list[dict]: ...
    def reconcile(self, transactions: list[dict], settlements: list[dict]) -> dict: ...
