"""Tests for the live purchase-intent -> escrow obligation bridge.
Run: python3 test_escrow_bridge.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import escrow_bridge as bridge


def _intent(unit=1500, qty=3):
    return {"listing_id": "listing_1", "qty": qty, "unit_price_minor": unit,
            "amount_minor": None if unit is None else unit * qty}


def test_priced_intent_maps_to_exact_obligation_request():
    out = bridge.obligation_from_intent(_intent(), package_id="pkg_1", currency="MVR")
    assert out == {"action": "create_obligation",
                   "request": {"package_id": "pkg_1", "amount_minor": 4500,
                               "currency": "MVR"}}


def test_unlisted_price_becomes_quote_request_not_zero():
    out = bridge.obligation_from_intent(_intent(unit=None), package_id="pkg_1", currency="MVR")
    assert out["action"] == "quote_request"
    assert out["reason"] == "price_not_listed"
    assert "request" not in out
    assert out["qty"] == 3


def test_amount_must_equal_unit_price_times_qty():
    bad = _intent()
    bad["amount_minor"] = 1
    try:
        bridge.obligation_from_intent(bad, package_id="pkg_1", currency="MVR")
    except ValueError as err:
        assert "unit price" in str(err)
    else:
        raise AssertionError("a mismatched amount must be rejected")


def test_obligation_requires_package_and_currency():
    for kwargs in ({"package_id": "", "currency": "MVR"},
                   {"package_id": "pkg_1", "currency": " "}):
        try:
            bridge.obligation_from_intent(_intent(), **kwargs)
        except ValueError:
            pass
        else:
            raise AssertionError(f"expected rejection for {kwargs}")


def test_qty_must_be_a_positive_integer():
    for qty in (0, -1, 1.5, True):
        intent = _intent(qty=qty)
        intent["amount_minor"] = 1500
        try:
            bridge.obligation_from_intent(intent, package_id="pkg_1", currency="MVR")
        except ValueError:
            pass
        else:
            raise AssertionError(f"expected rejection for qty={qty!r}")


def test_submit_posts_exact_path_and_payload():
    calls = []

    def fake_post(path, payload, idempotency_key=None):
        calls.append((path, payload))
        return {"ok": True}

    obligation = bridge.obligation_from_intent(_intent(), package_id="pkg_1", currency="MVR")
    assert bridge.submit(obligation, fake_post) == {"ok": True}
    assert calls == [("/api/escrow/obligations",
                      {"package_id": "pkg_1", "amount_minor": 4500, "currency": "MVR"})]


def test_submit_forwards_idempotency_key():
    seen = {}

    def fake_post(path, payload, idempotency_key=None):
        seen.update(path=path, payload=payload, key=idempotency_key)
        return {"ok": True}

    obligation = bridge.obligation_from_intent(_intent(), package_id="pkg_1", currency="MVR")
    assert bridge.submit(obligation, fake_post, idempotency_key="room_1:4") == {"ok": True}
    assert seen["key"] == "room_1:4"
    assert seen["path"] == "/api/escrow/obligations"
    assert seen["payload"]["amount_minor"] == 4500


def test_submit_refuses_quote_requests():
    quote = bridge.obligation_from_intent(_intent(unit=None), package_id="pkg_1", currency="MVR")
    try:
        bridge.submit(quote, lambda path, payload: {})
    except ValueError as err:
        assert "quote" in str(err)
    else:
        raise AssertionError("a quote request must not be submitted as an obligation")


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
