"""Run: python3 test_e2e.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from e2e_order import E2E, E2EError, FIELD_REGISTRY, GOODS_KNOWLEDGE  # noqa: E402
from engine import HyperOS  # noqa: E402

PROFILE = {"business_name": "Test Clearance & Transport", "contact_phone": "+960 7000000",
           "zones": ["MLE", "AA", "S"], "goods_classes": ["perishable", "general", "fragile"],
           "languages": ["dv", "en"], "packaging_specialities": ["reefer", "crating"],
           "vehicle_types": ["landing craft", "pickup"], "clearance_fee_mvr": 1200,
           "mfda_presentable": True, "customs_presentable": True}
BOOK = [{"goods_class": "perishable", "per_kg_mvr": 6, "per_cbm_mvr": 1800, "min_fee_mvr": 1500},
        {"goods_class": "general", "per_kg_mvr": 4, "per_cbm_mvr": 1200, "min_fee_mvr": 900},
        {"goods_class": "fragile", "per_kg_mvr": 5, "per_cbm_mvr": 1500, "min_fee_mvr": 1100}]


def make_e2e(hyper=None):
    e = E2E(hyper=hyper)
    tid = e.create_transporter(PROFILE, BOOK)
    return e, tid


def make_order(e, tid):
    return e.create_order("Buyer Amina", "buyer@example.mv", "RASDHOO", transporter_id=tid, dest_atoll="AA",
                          items=[{"description": "Frozen fish cartons", "qty": 2, "unit_price_mvr": 20000,
                                  "goods_class": "perishable", "weight_kg": 40, "dims_cm": [60, 40, 40],
                                  "handling": {"reefer": True, "is_import": True, "gst_counterparty": True}}])


def test_dashboard_builder_fields_arrays_and_validation():
    e, tid = make_e2e()
    spec = e.build_dashboard(tid)
    sections = {s["section"]: s["fields"] for s in spec["sections"]}
    assert "Prices" in sections and "Coverage" in sections
    price_field = [f for f in sections["Prices"] if f["key"] == "price_book"][0]
    assert price_field["value"][0]["goods_class"] == "perishable"
    html = e.render_dashboard_html(spec)
    assert "Test Clearance" in html and "perishable" in html and "<table>" in html
    # dynamic subset: only requested fields appear
    sub = e.build_dashboard(tid, fields=["business_name", "zones"])
    keys = [f["key"] for s in sub["sections"] for f in s["fields"]]
    assert keys == ["business_name", "zones"], keys
    # validation: unknown field, scalar for array field, bad price row
    for bad_profile, bad_book in [({"nope": 1}, BOOK), ({"zones": "MLE"}, BOOK),
                                  (PROFILE, [{"goods_class": "wizardry", "per_kg_mvr": 1, "per_cbm_mvr": 1, "min_fee_mvr": 1}]),
                                  (PROFILE, [{"goods_class": "general", "per_kg_mvr": -1, "per_cbm_mvr": 1, "min_fee_mvr": 1}])]:
        try:
            e.create_transporter(bad_profile, bad_book); raise AssertionError("should reject")
        except E2EError:
            pass
    assert any(f["type"] == "array" for f in FIELD_REGISTRY)  # arrays are first-class dashboard fields


def test_knowledge_base_covers_every_goods_class_with_grades():
    for gc, kb in GOODS_KNOWLEDGE.items():
        assert kb["conditions"] and set(kb["packaging_grades"]) == {"A", "B", "C"}, gc
    assert GOODS_KNOWLEDGE["perishable"]["packaging_grades"]["C"].startswith("NOT ACCEPTABLE")


def test_full_pipeline_buyer_pays_to_settled():
    hyper = HyperOS()
    e, tid = make_e2e(hyper=hyper)
    oid = make_order(e, tid)
    view = e.order_view(oid)
    # goods 2*20000=40000; transport: chargeable 40kg/carton vs volumetrics -> per-kg 6*80=480 < min 1500/item -> 3000; handling 1500; platform 3% = 1200
    assert view["goods_value_mvr"] == 40000 and view["transport_estimate_mvr"] == 3000, view
    assert view["total_mvr"] == 40000 + 3000 + 1500 + 1200
    # underpayment rejected (full E2E paid up front)
    try:
        e.pay(oid, 1000); raise AssertionError("underpay should fail")
    except E2EError as ex:
        assert "FULL" in str(ex)
    e.pay(oid, view["total_mvr"], method="bml_transfer", reference="BML-123")
    e.wholesaler_confirm(oid, "IsleMart Wholesale", stock_ref="WH-77")
    # grade C forbidden for perishable
    try:
        e.godown_pack(oid, "Malé godown W3", "C", ["photo://x.jpg"], "packer-1"); raise AssertionError("grade C perishable must fail")
    except E2EError as ex:
        assert "NOT ACCEPTABLE" in str(ex)
    e.godown_pack(oid, "Malé godown W3", "B", ["photo://packed.jpg"], "packer-1")
    # clearance: derived authorities (MFDA + Port Health + Customs + MIRA...)
    rec_preview = e.order_view(oid)
    # clearance requires presenting all required authorities; missing one fails
    try:
        e.clearance(oid, ["MFDA (Maldives Food and Drug Authority)"]); raise AssertionError("incomplete clearance must fail")
    except E2EError as ex:
        assert "not presented" in str(ex)
    required = [r["authority"] for r in rec_preview["goods_knowledge"]["perishable"] and
                __import__("compliance").required_permits("perishable", {"reefer": True, "is_import": True, "gst_counterparty": True})]
    e.clearance(oid, required)
    e.book_vessel(oid, "raajje-logistics", "Naalu", 2800)
    e.custody(oid, "LOADED", "broker-1", "Malé cargo jetty")
    e.custody(oid, "DEPARTED", "broker-1", "Malé cargo jetty")
    e.custody(oid, "DELIVERED", "broker-1", "Rasdhoo")
    s = e.settle(oid)
    assert s["wholesaler_mvr"] == 40000 and s["transporter_mvr"] == 2800 and s["godown_handling_mvr"] == 1500 and s["platform_fee_mvr"] == 1200
    assert s["variance_mvr"] == 200  # estimate 3000 vs booked 2800: shipper keeps the difference
    assert e.order_view(oid)["status"] == "SETTLED"
    # every transition also landed in the hypermarket canonical ledger
    kinds = [r[0] for r in hyper.db.execute("SELECT type FROM events WHERE ref=? ORDER BY ingested_at", (oid,))]
    for expect in ("order_placed", "e2e_paid", "e2e_wholesaler_confirmed", "e2e_godown_packed",
                   "e2e_clearance_cleared", "cargo_booked", "e2e_settled"):
        assert expect in kinds, kinds


def test_cancel_refund_and_vessel_overprice_guard():
    e, tid = make_e2e()
    oid = make_order(e, tid)
    assert e.cancel(oid, "buyer", "changed mind")["refund_due_mvr"] == 0.0  # unpaid yet
    oid2 = make_order(e, tid)
    total = e.order_view(oid2)["total_mvr"]
    e.pay(oid2, total)
    assert e.cancel(oid2, "buyer", "duplicate")["refund_due_mvr"] == total  # full refund before godown
    oid3 = make_order(e, tid)
    e.pay(oid3, e.order_view(oid3)["total_mvr"])
    e.wholesaler_confirm(oid3, "IsleMart", "WH-1")
    e.godown_pack(oid3, "W3", "A", ["photo://a.jpg"], "p1")
    from compliance import required_permits
    req = [r["authority"] for r in required_permits("perishable", {"reefer": True, "is_import": True, "gst_counterparty": True})]
    e.clearance(oid3, req)
    try:
        e.book_vessel(oid3, "litus-maldives", "", 99999); raise AssertionError("overprice vessel must fail")
    except E2EError as ex:
        assert "exceeds" in str(ex)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t(); print(f"PASS {t.__name__}")
    print(f"\n(all {len(tests)} passed)")
