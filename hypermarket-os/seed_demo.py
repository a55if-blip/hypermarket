"""Seed one demo transporter (clearance officer) so the dashboard exists on first run.
Idempotent by business_name. Replace with the real officer's profile/price book before go-live."""
import json
import os

from e2e_order import E2E

DEMO_PROFILE = {
    "business_name": "Demo Clearance & Transport (replace with real officer)",
    "contact_phone": "+960 7000000", "base_island": "MALE",
    "zones": ["MLE", "AA", "ADH", "K", "V", "S"], "goods_classes": ["general", "perishable", "fragile"],
    "languages": ["dv", "en"], "packaging_specialities": ["reefer", "crating"],
    "vehicle_types": ["landing craft", "dhoni", "pickup"],
    "clearance_fee_mvr": 1200, "mfda_presentable": True, "customs_presentable": True,
}
DEMO_BOOK = [
    {"goods_class": "general", "per_kg_mvr": 4, "per_cbm_mvr": 1200, "min_fee_mvr": 900},
    {"goods_class": "perishable", "per_kg_mvr": 6, "per_cbm_mvr": 1800, "min_fee_mvr": 1500},
    {"goods_class": "fragile", "per_kg_mvr": 5, "per_cbm_mvr": 1500, "min_fee_mvr": 1100},
]


def seed(e2e: E2E) -> str:
    for row in e2e.db.execute("SELECT id, profile_json FROM transporters"):
        if json.loads(row[1]).get("business_name") == DEMO_PROFILE["business_name"]:
            return row[0]
    return e2e.create_transporter(DEMO_PROFILE, DEMO_BOOK)


if __name__ == "__main__":
    db = os.path.join(os.path.dirname(os.path.abspath(__file__)), "e2e.db")
    tid = seed(E2E(db_path=db))
    print(f"demo transporter: {tid}")
    print(f"dashboard: GET /transporters/{tid}/dashboard?format=html (or fields=business_name,zones,price_book)")
