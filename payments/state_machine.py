"""Order-to-payment state machine (pure, immutable) + merchant guard.

Rules that matter for regulated payments:
- An order is never marked paid on a browser redirect or client-side
  assertion — PAYMENT_SUCCEEDED is only reachable from PENDING_PAYMENT
  (i.e. after an authenticated provider callback has been applied).
- Terminal states accept no further transitions.
- One order settles to exactly one seller's merchant account unless a
  bank/PSP-approved aggregation arrangement is explicitly in force
  (see docs/payments/funds-flow.md).
"""
from __future__ import annotations

from enum import Enum


class StateTransitionError(ValueError):
    pass


class State(Enum):
    CREATED = "created"
    PENDING_PAYMENT = "pending_payment"
    PAID = "paid"
    PAYMENT_FAILED = "payment_failed"
    SELLER_ACCEPTED = "seller_accepted"
    FULFILLING = "fulfilling"
    DELIVERED = "delivered"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    REFUND_REQUESTED = "refund_requested"
    PARTIALLY_REFUNDED = "partially_refunded"
    REFUNDED = "refunded"
    DISPUTED = "disputed"


class Event(Enum):
    SUBMIT_FOR_PAYMENT = "submit_for_payment"
    PAYMENT_SUCCEEDED = "payment_succeeded"
    PAYMENT_FAILED = "payment_failed"
    SELLER_ACCEPTED = "seller_accepted"
    FULFILMENT_STARTED = "fulfilment_started"
    DELIVERED = "delivered"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    REFUND_REQUESTED = "refund_requested"
    REFUND_SUCCEEDED = "refund_succeeded"
    REFUND_PARTIAL = "refund_partial"
    DISPUTE_OPENED = "dispute_opened"


TRANSITIONS: dict[State, dict[Event, State]] = {
    State.CREATED: {
        Event.SUBMIT_FOR_PAYMENT: State.PENDING_PAYMENT,
        Event.CANCELLED: State.CANCELLED,
    },
    State.PENDING_PAYMENT: {
        Event.PAYMENT_SUCCEEDED: State.PAID,
        Event.PAYMENT_FAILED: State.PAYMENT_FAILED,
        Event.CANCELLED: State.CANCELLED,
    },
    State.PAYMENT_FAILED: {
        Event.SUBMIT_FOR_PAYMENT: State.PENDING_PAYMENT,  # buyer retries
        Event.CANCELLED: State.CANCELLED,
    },
    State.PAID: {
        Event.SELLER_ACCEPTED: State.SELLER_ACCEPTED,
        Event.REFUND_REQUESTED: State.REFUND_REQUESTED,
        Event.DISPUTE_OPENED: State.DISPUTED,
        Event.CANCELLED: State.CANCELLED,
    },
    State.SELLER_ACCEPTED: {
        Event.FULFILMENT_STARTED: State.FULFILLING,
        Event.REFUND_REQUESTED: State.REFUND_REQUESTED,
        Event.DISPUTE_OPENED: State.DISPUTED,
    },
    State.FULFILLING: {
        Event.DELIVERED: State.DELIVERED,
        Event.DISPUTE_OPENED: State.DISPUTED,
    },
    State.DELIVERED: {
        Event.COMPLETED: State.COMPLETED,
        Event.DISPUTE_OPENED: State.DISPUTED,
    },
    State.REFUND_REQUESTED: {
        Event.REFUND_SUCCEEDED: State.REFUNDED,
        Event.REFUND_PARTIAL: State.PARTIALLY_REFUNDED,
    },
    State.PARTIALLY_REFUNDED: {
        Event.REFUND_SUCCEEDED: State.REFUNDED,
        Event.DISPUTE_OPENED: State.DISPUTED,
    },
    State.DISPUTED: {
        Event.REFUND_SUCCEEDED: State.REFUNDED,
        Event.COMPLETED: State.COMPLETED,  # dispute resolved for seller
    },
    State.COMPLETED: {},
    State.CANCELLED: {},
    State.REFUNDED: {},
}

TERMINAL = frozenset(s for s, t in TRANSITIONS.items() if not t)


def transition(state: State, event: Event) -> State:
    nxt = TRANSITIONS.get(state, {}).get(event)
    if nxt is None:
        raise StateTransitionError(
            f"illegal transition {state.value} --{event.value}--> (denied)")
    return nxt


def assert_single_merchant_order(seller_ids, merchant_by_seller: dict,
                                 *, approved_aggregation: bool = False,
                                 aggregator_account: str | None = None) -> str:
    """Return the single merchant account for an order, or raise.

    Multi-seller settlement through one merchant account is only allowed
    under an explicit bank/PSP-approved aggregation arrangement — the
    default (seller-direct) model settles each seller to their own
    approved merchant account.
    """
    sellers = set(seller_ids)
    if not sellers:
        raise StateTransitionError("order has no seller")
    missing = [s for s in sellers if not merchant_by_seller.get(s)]
    if missing:
        raise StateTransitionError(f"seller(s) without merchant account: {missing}")
    if len(sellers) > 1 and not approved_aggregation:
        raise StateTransitionError(
            "multi-seller order requires a bank/PSP-approved aggregation "
            "arrangement; seller-direct settlement is one seller per order")
    if len(sellers) == 1:
        return merchant_by_seller[next(iter(sellers))]
    if not aggregator_account or not aggregator_account.strip():
        raise StateTransitionError(
            "approved aggregation requires one explicit aggregator merchant account")
    return aggregator_account
