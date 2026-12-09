"""Tests for the regulated-payments foundation (mock providers only).

Covers: provider interface conformance, idempotent payment creation,
HMAC-signed callback verification, duplicate-callback safety, failed
payments, order state-machine legality, single-seller/merchant guard,
balanced double-entry commission journals (+ A6-style account-class
guard), reconciliation matching, and seller-KYB trade gating.

No real bank is contacted and no API is invented: MockPaymentProvider is
a test double behind the same interface a future bank adapter implements.

Run: python3 test_payments.py
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import kyb  # noqa: E402
import ledger  # noqa: E402
import mock_provider  # noqa: E402
import reconcile as recon  # noqa: E402
import state_machine as sm  # noqa: E402

SECRET = "test-only-secret-value"


def _provider():
    return mock_provider.MockPaymentProvider("mock_bml_test", secret=SECRET)


def _req(**kw):
    base = dict(order_id="ord_1", seller_id="seller_1",
                merchant_account_id="mch_bml_1", amount_minor=650000,
                currency="MVR", idempotency_key="idem_1")
    base.update(kw)
    return mock_provider.PaymentRequest(**base)


def test_mock_provider_satisfies_interface_and_idempotent_create():
    p = _provider()
    r1 = p.create_payment(_req())
    r2 = p.create_payment(_req())  # same key + same payload
    assert r1.intent_id == r2.intent_id and r1.external_id == r2.external_id
    assert r1.status == "pending"
    try:
        p.create_payment(_req(amount_minor=1))  # same key, different payload
    except mock_provider.PaymentError:
        pass
    else:
        raise AssertionError("idempotency-key reuse with different payload must fail")


def test_signed_callback_verifies_and_duplicate_is_idempotent():
    p = _provider()
    intent = p.create_payment(_req())
    payload = {"intent_id": intent.intent_id, "external_id": intent.external_id,
               "status": "succeeded", "amount_minor": 650000, "currency": "MVR"}
    sig = p.sign_callback(payload)
    event = p.verify_callback(payload, sig)
    assert event.status == "succeeded"
    again = p.verify_callback(payload, sig)  # duplicate delivery
    assert again == event
    assert p.get_payment_status(intent.intent_id) == "succeeded"
    try:
        p.verify_callback(payload, "deadbeef" * 8)
    except mock_provider.CallbackVerificationError:
        pass
    else:
        raise AssertionError("bad signature must be rejected")
    tampered = dict(payload, amount_minor=1)
    try:
        p.verify_callback(tampered, sig)
    except mock_provider.CallbackVerificationError:
        pass
    else:
        raise AssertionError("tampered payload must be rejected")


def test_failed_payment_and_refund_flow():
    p = _provider()
    intent = p.create_payment(_req(idempotency_key="idem_fail"))
    payload = {"intent_id": intent.intent_id, "external_id": intent.external_id,
               "status": "failed", "amount_minor": 650000, "currency": "MVR"}
    p.verify_callback(payload, p.sign_callback(payload))
    assert p.get_payment_status(intent.intent_id) == "failed"
    ok = p.create_payment(_req(idempotency_key="idem_ok"))
    ok_payload = {"intent_id": ok.intent_id, "external_id": ok.external_id,
                  "status": "succeeded", "amount_minor": 650000, "currency": "MVR"}
    p.verify_callback(ok_payload, p.sign_callback(ok_payload))
    refund = p.refund_payment(ok.intent_id, amount_minor=650000,
                              idempotency_key="refund_1")
    assert refund.status == "succeeded" and refund.amount_minor == 650000
    try:
        p.refund_payment(intent.intent_id, amount_minor=1, idempotency_key="refund_2")
    except mock_provider.PaymentError:
        pass
    else:
        raise AssertionError("cannot refund a failed payment")


def test_order_state_machine_legality():
    s = sm.State.CREATED
    s = sm.transition(s, sm.Event.SUBMIT_FOR_PAYMENT)
    assert s is sm.State.PENDING_PAYMENT
    s = sm.transition(s, sm.Event.PAYMENT_SUCCEEDED)
    assert s is sm.State.PAID
    s = sm.transition(s, sm.Event.SELLER_ACCEPTED)
    s = sm.transition(s, sm.Event.FULFILMENT_STARTED)
    s = sm.transition(s, sm.Event.DELIVERED)
    s = sm.transition(s, sm.Event.COMPLETED)
    assert s is sm.State.COMPLETED
    for bad in (sm.Event.DELIVERED, sm.Event.PAYMENT_SUCCEEDED):
        try:
            sm.transition(sm.State.COMPLETED, bad)
        except sm.StateTransitionError:
            pass
        else:
            raise AssertionError(f"illegal transition from COMPLETED via {bad}")
    # Failed payment must never be markable paid afterwards.
    try:
        sm.transition(sm.State.PAYMENT_FAILED, sm.Event.PAYMENT_SUCCEEDED)
    except sm.StateTransitionError:
        pass
    else:
        raise AssertionError("failed payment cannot jump to paid")


def test_single_seller_merchant_guard():
    # Seller-direct model: one order = one seller = that seller's merchant
    # account. Multi-seller aggregation requires an explicitly approved
    # arrangement flag (bank/PSP), never the default.
    sm.assert_single_merchant_order({"seller_1"}, {"seller_1": "mch_1"})
    try:
        sm.assert_single_merchant_order(
            {"seller_1", "seller_2"}, {"seller_1": "mch_1", "seller_2": "mch_2"})
    except sm.StateTransitionError:
        pass
    else:
        raise AssertionError("multi-seller order without approved aggregation must fail")
    sm.assert_single_merchant_order(
        {"seller_1", "seller_2"}, {"seller_1": "mch_1", "seller_2": "mch_2"},
        approved_aggregation=True, aggregator_account="agg_mch")  # bank/PSP-approved only


def test_commission_journal_balanced_and_class_guarded():
    legs = ledger.build_commission_journal(
        journal_id="j1", gross_minor=650000, commission_bps=500,
        receivable_account="commission_receivable",
        revenue_account="commission_revenue", created_at="2026-12-09T00:00:00Z")
    ledger.validate_balanced(legs)
    total_debit = sum(l.amount_minor for l in legs if l.direction == "debit")
    total_credit = sum(l.amount_minor for l in legs if l.direction == "credit")
    assert total_debit == total_credit == 32500  # 5% of 650000
    # A6-style guard: client-liability money never mixes with operating.
    mixed = [
        ledger.JournalLeg("j2", "client_liability_cash", "debit", 100, "MVR", "t"),
        ledger.JournalLeg("j2", "operating_revenue", "credit", 100, "MVR", "t"),
    ]
    try:
        ledger.validate_balanced(mixed)
    except ledger.LedgerError:
        pass
    else:
        raise AssertionError("mixed client-liability/operating journal must fail")


def test_reconciliation_matching_and_exceptions():
    txns = [
        {"external_id": "ext_1", "amount_minor": 1000, "currency": "MVR"},
        {"external_id": "ext_2", "amount_minor": 2000, "currency": "MVR"},
        {"external_id": "ext_2", "amount_minor": 2000, "currency": "MVR"},
    ]
    settlements = [
        {"external_id": "ext_1", "amount_minor": 1000, "currency": "MVR"},
        {"external_id": "ext_9", "amount_minor": 9000, "currency": "MVR"},
    ]
    report = recon.reconcile(txns, settlements)
    assert [m["external_id"] for m in report["matched"]] == ["ext_1"]
    assert report["unmatched_settlements"] == ["ext_9"]
    assert report["unmatched_transactions"] == ["ext_2"]
    assert report["duplicate_external_ids"] == ["ext_2"]


def test_seller_kyb_gates_trading():
    seller = kyb.SellerKYB(seller_id="s1", legal_name="Shop One")
    assert not seller.can_trade()
    seller = kyb.submit(seller)
    assert kyb.next_required(seller) == "business_registration"
    seller = kyb.provide_evidence(seller, "business_registration")
    seller = kyb.provide_evidence(seller, "beneficial_owners")
    seller = kyb.provide_evidence(seller, "bank_account_verification")
    seller = kyb.provide_evidence(seller, "merchant_account_approval")
    seller = kyb.approve(seller, actor="ops_lead", merchant_account_id="mch_1")
    assert seller.can_trade()
    seller = kyb.suspend(seller, reason="bank account closed")
    assert not seller.can_trade()


def test_simulated_end_to_end_order_to_reconciliation():
    """Full simulated lifecycle (mock provider, seller-direct):
    KYB-approved seller -> order -> signed callback paid -> seller
    accepts/fulfils -> commission journal -> settlement reconciles."""
    seller = kyb.SellerKYB(seller_id="seller_1", legal_name="Shop One")
    for item in kyb.REQUIRED_EVIDENCE:
        seller = kyb.provide_evidence(seller, item)
    seller = kyb.approve(kyb.submit(seller), actor="ops_lead",
                         merchant_account_id="mch_bml_1")
    assert seller.can_trade()

    state = sm.State.CREATED
    state = sm.transition(state, sm.Event.SUBMIT_FOR_PAYMENT)
    merchant = sm.assert_single_merchant_order(
        [seller.seller_id], {seller.seller_id: seller.merchant_account_id})
    assert merchant == "mch_bml_1"

    p = _provider()
    intent = p.create_payment(_req(merchant_account_id=merchant))
    payload = {"intent_id": intent.intent_id, "external_id": intent.external_id,
               "status": "succeeded", "amount_minor": 650000, "currency": "MVR"}
    event = p.verify_callback(payload, p.sign_callback(payload))
    # Duplicate callback delivery changes nothing.
    assert p.verify_callback(payload, p.sign_callback(payload)) == event

    state = sm.transition(state, sm.Event.PAYMENT_SUCCEEDED)
    state = sm.transition(state, sm.Event.SELLER_ACCEPTED)
    state = sm.transition(state, sm.Event.FULFILMENT_STARTED)
    state = sm.transition(state, sm.Event.DELIVERED)
    state = sm.transition(state, sm.Event.COMPLETED)
    assert state is sm.State.COMPLETED

    legs = ledger.build_commission_journal(
        journal_id="j_e2e", gross_minor=650000, commission_bps=500,
        receivable_account="commission_receivable",
        revenue_account="commission_revenue", created_at="2026-12-09T00:00:00Z")
    ledger.validate_balanced(legs)

    settlement = p.get_settlement_report()
    report = recon.reconcile(
        [{"external_id": intent.external_id, "amount_minor": 650000,
          "currency": "MVR", "seller_id": "seller_1",
          "merchant_account_id": "mch_bml_1"}],
        settlement)
    assert report["ok"], report


def _succeeded_intent(p, key="idem_r"):
    intent = p.create_payment(_req(idempotency_key=key))
    payload = {"intent_id": intent.intent_id, "external_id": intent.external_id,
               "status": "succeeded", "amount_minor": 650000, "currency": "MVR"}
    p.verify_callback(payload, p.sign_callback(payload))
    return intent


def test_refund_cumulative_cap_per_intent():
    # HIGH (review slice 2): distinct idempotency keys must not each
    # refund up to 100% — cumulative refunds may not exceed the payment.
    p = _provider()
    intent = _succeeded_intent(p)
    p.refund_payment(intent.intent_id, amount_minor=390000, idempotency_key="r1")
    try:
        p.refund_payment(intent.intent_id, amount_minor=390000, idempotency_key="r2")
    except mock_provider.PaymentError:
        pass
    else:
        raise AssertionError("cumulative refund exceeding payment must fail")
    ok = p.refund_payment(intent.intent_id, amount_minor=260000, idempotency_key="r3")
    assert ok.amount_minor == 260000  # exactly the remainder is allowed


def test_terminal_callback_cannot_flip():
    p = _provider()
    intent = _succeeded_intent(p, key="idem_flip")
    flip = {"intent_id": intent.intent_id, "external_id": intent.external_id,
            "status": "failed", "amount_minor": 650000, "currency": "MVR"}
    try:
        p.verify_callback(flip, p.sign_callback(flip))
    except mock_provider.CallbackVerificationError:
        pass
    else:
        raise AssertionError("succeeded -> failed signed callback must be rejected")
    assert p.get_payment_status(intent.intent_id) == "succeeded"


def test_kyb_approve_requires_submitted_status():
    seller = kyb.SellerKYB(seller_id="s2", legal_name="Shop Two")
    for item in kyb.REQUIRED_EVIDENCE:
        seller = kyb.provide_evidence(seller, item)
    try:  # still draft — never submitted
        kyb.approve(seller, actor="ops", merchant_account_id="m1")
    except kyb.KYBError:
        pass
    else:
        raise AssertionError("draft seller must not be approvable")
    seller = kyb.approve(kyb.submit(seller), actor="ops", merchant_account_id="m1")
    seller = kyb.suspend(seller, reason="bank account closed")
    try:  # suspended must not resurrect via approve
        kyb.approve(seller, actor="ops", merchant_account_id="m1")
    except kyb.KYBError:
        pass
    else:
        raise AssertionError("suspended seller must not be approvable")


def test_commission_bps_capped_at_10000():
    try:
        ledger.build_commission_journal(
            journal_id="j1", gross_minor=1000, commission_bps=20000,
            receivable_account="commission_receivable",
            revenue_account="commission_revenue", created_at="t")
    except ledger.LedgerError:
        pass
    else:
        raise AssertionError("bps > 10000 must fail (commission > gross)")


def test_journal_rejects_unknown_accounts_fail_closed():
    legs = [
        ledger.JournalLeg("j9", "client_liability_cash", "debit", 100, "MVR", "t"),
        ledger.JournalLeg("j9", "Operating_Revenue", "credit", 100, "MVR", "t"),
    ]
    try:
        ledger.validate_balanced(legs)
    except ledger.LedgerError:
        pass
    else:
        raise AssertionError("case-variant operating account must be classified and rejected (A6)")
    legs[1] = ledger.JournalLeg("j9", "mystery_account", "credit", 100, "MVR", "t")
    try:
        ledger.validate_balanced(legs)
    except ledger.LedgerError:
        pass
    else:
        raise AssertionError("unknown account must fail closed")


def test_approved_aggregation_requires_explicit_account():
    try:
        sm.assert_single_merchant_order(
            {"s1", "s2"}, {"s1": "m1", "s2": "m2"}, approved_aggregation=True)
    except sm.StateTransitionError:
        pass
    else:
        raise AssertionError("approved aggregation without explicit account must fail")
    got = sm.assert_single_merchant_order(
        {"s1", "s2"}, {"s1": "m1", "s2": "m2"},
        approved_aggregation=True, aggregator_account="agg_mch")
    assert got == "agg_mch"
    try:  # whitespace-only account is not an account (slice-2 re-review LOW)
        sm.assert_single_merchant_order(
            {"s1", "s2"}, {"s1": "m1", "s2": "m2"},
            approved_aggregation=True, aggregator_account="   ")
    except sm.StateTransitionError:
        pass
    else:
        raise AssertionError("whitespace-only aggregator account must fail")


if __name__ == "__main__":
    import traceback
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except Exception as exc:
                fails += 1
                print(f"FAIL {name}: {type(exc).__name__}: {exc}")
                traceback.print_exc()
    sys.exit(1 if fails else 0)
