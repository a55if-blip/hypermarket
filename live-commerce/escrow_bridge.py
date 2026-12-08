"""Bridge a live purchase intent into the escrow obligation contract.

Pure mapping first: a pinned price becomes an obligation request carrying the
exact amount; an unlisted price (None) becomes a quote request and never an
invented zero. `submit` is the thin network edge, with the transport injected so
tests stay offline.
"""
from __future__ import annotations

import json
import urllib.request

ACTION_CREATE_OBLIGATION = "create_obligation"
ACTION_QUOTE_REQUEST = "quote_request"

OBLIGATIONS_PATH = "/api/escrow/obligations"


def obligation_from_intent(intent: dict, *, package_id: str, currency: str) -> dict:
    """Map a purchase intent to an obligation request or a quote request."""
    listing_id = intent.get("listing_id")
    if not listing_id or not str(listing_id).strip():
        raise ValueError("intent.listing_id is required")
    qty = intent.get("qty")
    if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
        raise ValueError("intent.qty must be a positive integer")
    unit = intent.get("unit_price_minor")
    amount = intent.get("amount_minor")
    if unit is None or amount is None:
        return {
            "action": ACTION_QUOTE_REQUEST,
            "listing_id": listing_id,
            "qty": qty,
            "reason": "price_not_listed",
        }
    if not isinstance(unit, int) or isinstance(unit, bool) or unit <= 0:
        raise ValueError("intent.unit_price_minor must be a positive integer")
    if amount != unit * qty:
        raise ValueError("intent.amount_minor must equal unit price x qty")
    if not package_id or not package_id.strip():
        raise ValueError("package_id is required to open an obligation")
    if not currency or not currency.strip():
        raise ValueError("currency is required to open an obligation")
    return {
        "action": ACTION_CREATE_OBLIGATION,
        "request": {
            "package_id": package_id.strip(),
            "amount_minor": amount,
            "currency": currency.strip(),
        },
    }


def submit(obligation: dict, post, idempotency_key: str | None = None) -> dict:
    """Submit an obligation through an injected `post(path, payload, idempotency_key=)`."""
    if obligation.get("action") != ACTION_CREATE_OBLIGATION:
        raise ValueError("quote requests are not submitted as obligations")
    if idempotency_key:
        return post(OBLIGATIONS_PATH, obligation["request"],
                    idempotency_key=idempotency_key)
    return post(OBLIGATIONS_PATH, obligation["request"])


def http_post(base_url: str, api_key: str, timeout: float = 10.0):
    """Return a `post(path, payload)` transport backed by urllib (stdlib)."""

    def post(path: str, payload: dict, idempotency_key: str | None = None) -> dict:
        headers = {"content-type": "application/json", "x-api-key": api_key}
        if idempotency_key:
            headers["idempotency-key"] = idempotency_key
        request = urllib.request.Request(
            base_url.rstrip("/") + path,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    return post
