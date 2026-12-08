"""Tests for the 0-cost OSM pass. Run: python3 test_osm_pass.py (offline)."""
import json
import os
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import osm_pass


def _element(osm_id=1, tags=None, osm_type="node"):
    return {"type": osm_type, "id": osm_id, "tags": tags or {}}


def test_normalize_missing_fields_stay_none_and_contacts_dropped():
    place = osm_pass.normalize_element(_element(tags={
        "shop": "electronics", "phone": "+9600000000", "email": "x@example.mv"}))
    assert place["place_id"] == "osm:node/1"
    assert place["name"] is None and place["address"] is None and place["website"] is None
    assert place["rating"] is None and place["rating_count"] is None
    assert place["types"] == ["shop=electronics"]
    assert "phone" not in json.dumps(place) and "example.mv" not in json.dumps(place)


def test_normalize_prefers_name_and_contact_website():
    place = osm_pass.normalize_element(_element(tags={
        "name:en": "Island Shop", "contact:website": "https://shop.example",
        "addr:street": "Boduthakurufaanu Magu", "addr:city": "Male"}))
    assert place["name"] == "Island Shop"
    assert place["website"] == "https://shop.example"
    assert place["address"] == "Boduthakurufaanu Magu, Male"


def test_collect_keeps_online_leads_only_and_dedupes():
    elements = [
        _element(1, {"shop": "fashion", "website": "https://a.example"}),
        _element(1, {"shop": "fashion", "website": "https://a.example"}),
        _element(2, {"shop": "grocery"}),
        _element(3, {"amenity": "marketplace", "website": "https://b.example"}),
        {"id": 4},  # no type -> skipped
    ]
    places = osm_pass.collect_places(elements)
    assert [p["place_id"] for p in places] == ["osm:node/1", "osm:node/3"]
    assert len(osm_pass.collect_places(elements, online_only=False)) == 3


def test_envelope_and_emit_use_kernel_topic():
    place = osm_pass.normalize_element(_element(7, {"shop": "home", "website": "https://c.example"}))
    envelope = osm_pass.envelope_for(place)
    assert envelope["topic"] == osm_pass.TOPIC
    assert envelope["event_id"] == "osm_node_7"
    assert envelope["payload"]["place_id"] == "osm:node/7"

    calls = []
    count = osm_pass.emit_events([place, place], lambda topic, env: calls.append((topic, env)))
    assert count == 2 and all(topic == osm_pass.TOPIC for topic, _ in calls)


def test_classify_with_model_accepts_only_known_labels():
    place = {"name": "Shop", "types": ["shop=electronics"]}
    assert osm_pass.classify_with_model(place, lambda prompt: "electronics") == "electronics"
    assert osm_pass.classify_with_model(place, lambda prompt: "Electronics.") == "electronics"
    assert osm_pass.classify_with_model(place, lambda prompt: "I cannot help") is None
    assert osm_pass.classify_with_model(place, lambda prompt: "") is None
    # The local chain prepends a status line; the label is the last line.
    assert osm_pass.classify_with_model(
        place, lambda prompt: "[model] lmstudio/x\nElectronics") == "electronics"


def test_query_is_bounded():
    query = osm_pass.overpass_query(42)
    assert "[timeout:25]" in query
    assert "out tags center 42;" in query
    assert 'area["ISO3166-1"="MV"]' in query


def test_offline_cli_writes_document_with_attribution():
    fixture = {"elements": [
        {"type": "node", "id": 9, "tags": {"name": "Test Shop", "shop": "electronics",
                                          "website": "https://d.example"}},
    ]}
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "fixture.json"
        out = Path(tmp) / "out.json"
        src.write_text(json.dumps(fixture), encoding="utf-8")
        assert osm_pass.main(["--offline", str(src), "--out", str(out)]) == 0
        document = json.loads(out.read_text(encoding="utf-8"))
        assert document["count"] == 1
        assert document["attribution"] == osm_pass.ATTRIBUTION
        assert document["places"][0]["place_id"] == "osm:node/9"


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
