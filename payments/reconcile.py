"""Reconciliation: match internal payment transactions to bank/PSP
settlement lines by external transaction id.

Produces matched records plus explicit exception queues (unmatched on
either side, amount/currency mismatches, duplicate external ids) — a
discrepancy is surfaced for investigation, never silently passed.
"""
from __future__ import annotations

from collections import Counter


def reconcile(transactions: list[dict], settlements: list[dict]) -> dict:
    txn_ids = [t["external_id"] for t in transactions]
    duplicates = sorted(i for i, n in Counter(txn_ids).items() if n > 1)
    dup_set = set(duplicates)
    settle_by_id = {}
    for s in settlements:
        settle_by_id.setdefault(s["external_id"], s)

    matched, unmatched_txns, mismatches = [], [], []
    seen_txn = set()
    for t in transactions:
        ext = t["external_id"]
        if ext in dup_set or ext in seen_txn:
            continue
        seen_txn.add(ext)
        s = settle_by_id.get(ext)
        if s is None:
            unmatched_txns.append(ext)
        elif (s["amount_minor"] != t["amount_minor"]
              or s["currency"] != t["currency"]):
            mismatches.append({"external_id": ext,
                               "transaction_amount": t["amount_minor"],
                               "settlement_amount": s["amount_minor"],
                               "transaction_currency": t["currency"],
                               "settlement_currency": s["currency"]})
        else:
            matched.append({"external_id": ext,
                            "amount_minor": t["amount_minor"],
                            "currency": t["currency"],
                            "seller_id": t.get("seller_id"),
                            "merchant_account_id": t.get("merchant_account_id")})
    matched_ids = {m["external_id"] for m in matched} | {m["external_id"] for m in mismatches}
    unmatched_settlements = sorted(
        ext for ext in settle_by_id
        if ext not in matched_ids and ext not in seen_txn and ext not in dup_set)
    return {
        "matched": matched,
        "amount_mismatches": mismatches,
        "unmatched_transactions": sorted(unmatched_txns + sorted(dup_set & set(txn_ids))),
        "unmatched_settlements": unmatched_settlements,
        "duplicate_external_ids": duplicates,
        "ok": not (mismatches or unmatched_txns or unmatched_settlements or duplicates),
    }
