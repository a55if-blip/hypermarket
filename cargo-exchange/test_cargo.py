"""Run: python3 test_cargo.py  (stdlib only, in-memory DB)"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import Exchange, CargoError, chargeable_weight_kg  # noqa: E402


def fresh():
    return Exchange(db_path=":memory:")


def test_chargeable_weight_volumetric_wins():
    # 100x100x100cm = 1 cbm -> 333kg volumetric beats 100kg actual
    assert chargeable_weight_kg(100, [100, 100, 100]) == 333.0
    assert chargeable_weight_kg(500, [100, 100, 100]) == 500  # actual wins when heavier
    assert chargeable_weight_kg(42, None) == 42


def test_registry_has_named_vessels_and_public_contacts():
    ex = fresh()
    ops = {o["id"]: o for o in ex.operators()}
    assert len(ops) >= 6, ops.keys()
    raajje = ops["raajje-logistics"]
    names = {v["name"] for v in raajje["vessels"]}
    assert {"ALAKA", "Naalu", "FATHOLHU"} <= names
    assert raajje["contact"]["phone"]  # public-listed booking contact
    assert ops["litus-maldives"]["contact"]["email"] == "sales@litusmaldives.com"
    assert ops["mpl-ports"]["contact"]["email"] == "info@port.mv"


def test_full_flow_cargo_photo_quote_counter_approve_broker():
    ex = fresh()
    cid = ex.create_cargo(shipper_role="wholesaler", shipper_name="IsleMart Wholesale",
                          origin_island="MALE", dest_island="HITHADHOO", dest_atoll="S",
                          goods_class="perishable", nature="frozen fish, 40 cartons",
                          packaging="carton", weight_kg=800, dims_cm=[120, 100, 100],
                          handling={"reefer": True}, declared_value_mvr=95000)
    # volumetric: 1.2 cbm * 333 = 399.6kg < 800 actual
    assert ex.cargo_view(cid)["chargeable_kg"] == 800.0
    # approval without photo must fail (approval-with-photo rule)
    q1 = ex.submit_quote(cid, "raajje-logistics", "Naalu", 18500, conditions="deck space, crane at Malé jetty")
    try:
        ex.approve(cid, q1)
        raise AssertionError("approve without photo should have raised")
    except CargoError as e:
        assert "photo" in str(e)
    ex.add_photo(cid, "photo://fish-crates-1.jpg", "abc123")
    ex.counter(cid, q1, "IsleMart Wholesale", 16000, "repeat weekly sailing")
    q2 = ex.submit_quote(cid, "raajje-logistics", "Naalu", 17000, conditions="agreed after counter")
    bid = ex.approve(cid, q2)
    assert bid.startswith("booking-")
    task = ex.assign_broker(bid, "broker-ahmed", "Malé warehouse W3 (rack 12)", "Malé cargo jetty", "Naalu", "MPL clearance")
    ex.broker_event(task, "LOADED", "Malé cargo jetty", "broker-ahmed", "40 cartons on board, seal checked")
    view = ex.cargo_view(cid)
    kinds = [e["kind"] for e in view["negotiation"]]
    assert kinds[0] == "quoted" and "countered" in kinds and "approved" in kinds and "handed_to_vessel" in kinds, kinds
    events = [c["event"] for c in view["custody"]]
    assert events == ["AT_HUB", "LOADED"], events
    # every negotiation event carries its 99 narration
    assert all(e["narration"] for e in view["negotiation"])


def test_live_price_update_after_approval_flags_reprice():
    ex = fresh()
    cid = ex.create_cargo(shipper_role="retailer", shipper_name="Corner Shop",
                          origin_island="MALE", dest_island="MAAFUSHI", packaging="pallet",
                          weight_kg=250, photo_refs=["photo://pallet.jpg"])
    q = ex.submit_quote(cid, "litus-maldives", "", 4200)
    bid = ex.approve(cid, q)
    ex.submit_quote(cid, "litus-maldives", "", 4900, conditions="port congestion surcharge")
    view = ex.cargo_view(cid)
    assert view["bookings"][0]["status"] == "REPRICE_REQUIRED", view["bookings"]
    assert "reprice_required" in [e["kind"] for e in view["negotiation"]]


def test_validation_rejects_bad_inputs():
    ex = fresh()
    for bad in ({"weight_kg": 0}, {"goods_class": "wizardry"}, {"packaging": "bubble"}, {"dims_cm": [0, 10, 10]}):
        kw = dict(shipper_role="retailer", shipper_name="X", origin_island="MALE", dest_island="MAAFUSHI", weight_kg=10)
        kw.update(bad)
        try:
            ex.create_cargo(**kw)
            raise AssertionError(f"should reject {bad}")
        except CargoError:
            pass


def test_route_interface_honest_outside_coverage():
    ex = fresh()
    res = ex.route_candidates("MALE", "MAAFUSHI", day="Mon", time_hhmm="08:00")
    assert "verified" in res  # either a real plan in the central graph or an honest marker — never invented legs
    far = ex.route_candidates("MALE", "HITHADHOO-ADDU")
    assert far["verified"] is False  # Addu is outside the central-region graph today




def test_compliance_food_and_hazardous_permits():
    from compliance import required_permits, gst_lookup_hint
    food = required_permits("perishable", {"reefer": True, "is_import": True, "gst_counterparty": True})
    auths = {r["authority"] for r in food}
    assert any("MFDA" in a for a in auths) and any("MIRA" in a for a in auths) and any("Customs" in a for a in auths)
    assert food[0]["when"] == "before_loading"  # MFDA permit comes before loading, ordered first
    haz = required_permits("hazardous")
    assert any("MNDF" in r["authority"] or "Defense" in r["authority"] for r in haz)
    veh = required_permits("vehicle")
    assert any("Transport" in r["authority"] for r in veh)
    assert "gstlookup" in gst_lookup_hint()["url"]


def test_registry_correlation_no_personal_emergency_contacts():
    import json as _json
    data = _json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "operators.json"), encoding="utf-8"))
    text = _json.dumps(data)
    # CAM rows for company vessels only: MMSIs present, but no private emergency numbers stored
    assert "455173880" in text and "455174670" in text
    assert "emergency_contact" not in text
    src = _json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "registry_sources.json"), encoding="utf-8"))
    tiers = {s["access"] for s in src["sources"]}
    assert {"public-search", "login-portal", "public-lookup-by-TIN"} <= tiers


def test_cargo_view_carries_compliance():
    ex = fresh()
    cid = ex.create_cargo(shipper_role="retailer", shipper_name="Fish Shop", origin_island="MALE",
                          dest_island="MAAFUSHI", goods_class="perishable", packaging="carton",
                          weight_kg=40, handling={"reefer": True, "is_import": True},
                          photo_refs=["photo://fish.jpg"])
    view = ex.cargo_view(cid)
    assert view["compliance"] and view["compliance"][0]["when"] == "before_loading"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print(f"\n(all {len(tests)} passed)")
