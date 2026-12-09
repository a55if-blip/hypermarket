"""Deterministic in-memory mock provider for tests/staging rehearsals.

Implements the PaymentProvider interface with the safety properties the
real adapters must honour: idempotency keys, HMAC-signed callbacks with
constant-time verification, duplicate-callback idempotency, and refunds
only against succeeded payments. The HMAC scheme here is the mock's own
test scheme — real BML/MIB callbacks are verified exactly as each bank
documents (signature scheme supplied at onboarding), never assumed.
"""
from __future__ import annotations

import hashlib
import hmac
import json

from provider import (CallbackEvent, CallbackVerificationError, PaymentError,
                      PaymentRequest, PaymentResult, RefundResult)

_STATUSES = ("succeeded", "failed")


def _canonical(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


class MockPaymentProvider:
    def __init__(self, name: str, secret: str):
        if not secret:
            raise PaymentError("a callback signing secret is required")
        self.name = name
        self._secret = secret.encode()
        self._by_key: dict[str, tuple[str, PaymentResult]] = {}
        self._intents: dict[str, dict] = {}
        self._processed: dict[tuple, CallbackEvent] = {}
        self._refunds: dict[str, RefundResult] = {}
        self._seq = 0

    # -- interface ---------------------------------------------------------
    def create_payment(self, request: PaymentRequest) -> PaymentResult:
        self._validate(request)
        fingerprint = _canonical(vars(request)).decode()
        existing = self._by_key.get(request.idempotency_key)
        if existing is not None:
            if existing[0] != fingerprint:
                raise PaymentError("idempotency key reused with a different payload")
            return existing[1]
        self._seq += 1
        result = PaymentResult(
            intent_id=f"{self.name}_intent_{self._seq}",
            external_id=f"{self.name}_ext_{self._seq}",
            status="pending", amount_minor=request.amount_minor,
            currency=request.currency, seller_id=request.seller_id,
            merchant_account_id=request.merchant_account_id)
        self._by_key[request.idempotency_key] = (fingerprint, result)
        self._intents[result.intent_id] = {
            "request": request, "status": "pending",
            "external_id": result.external_id}
        return result

    def get_payment_status(self, intent_id: str) -> str:
        intent = self._intents.get(intent_id)
        if intent is None:
            raise PaymentError(f"unknown intent {intent_id!r}")
        return intent["status"]

    def sign_callback(self, payload: dict) -> str:
        return hmac.new(self._secret, _canonical(payload), hashlib.sha256).hexdigest()

    def verify_callback(self, payload: dict, signature: str) -> CallbackEvent:
        expected = self.sign_callback(payload)
        if not signature or not hmac.compare_digest(signature, expected):
            raise CallbackVerificationError("callback signature mismatch")
        try:
            intent_id = payload["intent_id"]
            status = payload["status"]
            amount = payload["amount_minor"]
            currency = payload["currency"]
            external_id = payload["external_id"]
        except KeyError as exc:
            raise CallbackVerificationError(f"missing callback field {exc}") from exc
        intent = self._intents.get(intent_id)
        if intent is None or intent["external_id"] != external_id:
            raise CallbackVerificationError("unknown intent/external_id")
        if status not in _STATUSES:
            raise CallbackVerificationError(f"unsupported callback status {status!r}")
        req = intent["request"]
        if amount != req.amount_minor or currency != req.currency:
            raise CallbackVerificationError("callback amount/currency mismatch")
        key = (intent_id, status, amount, currency)
        if key in self._processed:  # duplicate delivery: same outcome, no re-apply
            return self._processed[key]
        if intent["status"] in ("succeeded", "failed", "cancelled"):
            raise CallbackVerificationError(
                f"conflicting terminal status: intent already {intent['status']}")
        intent["status"] = status
        event = CallbackEvent(intent_id, external_id, status, amount, currency)
        self._processed[key] = event
        return event

    def refund_payment(self, intent_id: str, *, amount_minor: int,
                       idempotency_key: str) -> RefundResult:
        existing = self._refunds.get(idempotency_key)
        if existing is not None:
            if existing.intent_id != intent_id or existing.amount_minor != amount_minor:
                raise PaymentError("refund idempotency key reused differently")
            return existing
        intent = self._intents.get(intent_id)
        if intent is None:
            raise PaymentError(f"unknown intent {intent_id!r}")
        if intent["status"] != "succeeded":
            raise PaymentError("only a succeeded payment can be refunded")
        refunded_so_far = intent.get("refunded_minor", 0)
        if amount_minor <= 0 or refunded_so_far + amount_minor > intent["request"].amount_minor:
            raise PaymentError("refund amount out of range (cumulative cap per intent)")
        intent["refunded_minor"] = refunded_so_far + amount_minor
        result = RefundResult(
            refund_id=f"{self.name}_refund_{len(self._refunds) + 1}",
            intent_id=intent_id, external_id=intent["external_id"],
            status="succeeded", amount_minor=amount_minor,
            currency=intent["request"].currency)
        self._refunds[idempotency_key] = result
        return result

    def get_settlement_report(self) -> list[dict]:
        lines = []
        for intent_id, intent in self._intents.items():
            if intent["status"] == "succeeded":
                req = intent["request"]
                lines.append({"external_id": intent["external_id"],
                              "intent_id": intent_id,
                              "amount_minor": req.amount_minor,
                              "currency": req.currency,
                              "seller_id": req.seller_id,
                              "merchant_account_id": req.merchant_account_id})
        return lines

    def reconcile(self, transactions: list[dict], settlements: list[dict]) -> dict:
        import reconcile as _recon
        return _recon.reconcile(transactions, settlements)

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def _validate(request: PaymentRequest) -> None:
        if request.amount_minor <= 0:
            raise PaymentError("amount_minor must be positive")
        if len(request.currency) != 3 or not request.currency.isalpha():
            raise PaymentError("currency must be a 3-letter code")
        for field in ("order_id", "seller_id", "merchant_account_id", "idempotency_key"):
            if not getattr(request, field):
                raise PaymentError(f"{field} is required")
