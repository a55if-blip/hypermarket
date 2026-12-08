"""Tests for the Places pass scaffold. Run: python3 test_places_pass.py"""
import contextlib
import io
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import places_pass


def test_key_from_env_prefers_first_present_name():
    assert places_pass.key_from_env({}) is None
    assert places_pass.key_from_env({"PLACES_API_KEY": "k1",
                                     "GOOGLE_MAPS_API_KEY": "k2"}) == "k1"
    assert places_pass.key_from_env({"GOOGLE_MAPS_API_KEY": "k2"}) == "k2"
    assert places_pass.key_from_env({"PLACES_API_KEY": "   "}) is None


def test_normalize_place_preserves_missing_fields_as_none():
    out = places_pass.normalize_place({"id": "abc", "displayName": {"text": "Shop"}})
    assert out == {"place_id": "abc", "name": "Shop", "address": None,
                   "website": None, "rating": None, "rating_count": None,
                   "types": None}


def test_normalize_place_extracts_api_fields():
    out = places_pass.normalize_place({
        "id": "abc", "displayName": {"text": "Shop"}, "formattedAddress": "Male",
        "websiteUri": "https://shop.example", "rating": 4.5,
        "userRatingCount": 10, "types": ["store"]})
    assert out["address"] == "Male" and out["website"] == "https://shop.example"
    assert out["rating"] == 4.5 and out["rating_count"] == 10 and out["types"] == ["store"]


def test_run_pass_dedupes_across_pages_and_counts_requests():
    pages = {
        None: {"places": [{"id": "p1"}, {"id": "p2"}], "nextPageToken": "t2"},
        "t2": {"places": [{"id": "p2"}, {"id": "p3"}]},
    }
    calls = []

    def fake_post(query, token, page_size):
        calls.append((query, token, page_size))
        return pages[token]

    result = places_pass.run_pass(fake_post, ["q1"], max_pages=2, page_size=5)
    assert [p["place_id"] for p in result["places"]] == ["p1", "p2", "p3"]
    assert all(p["source_query"] == "q1" for p in result["places"])
    assert result["requests"] == 2
    assert calls == [("q1", None, 5), ("q1", "t2", 5)]
    assert result["estimated_cost_usd"] == places_pass.estimate_cost_usd(2)


def test_main_without_key_exits_2_and_does_not_scrape():
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        code = places_pass.main([], env={})
    assert code == 2
    assert "Refusing to scrape" in stderr.getvalue()


def test_dry_run_needs_no_key_and_prints_plan():
    stdout = io.StringIO()
    with contextlib.redirect_stdout(stdout):
        code = places_pass.main(["--dry-run"], env={})
    assert code == 0
    plan = stdout.getvalue()
    assert "max_requests" in plan and "estimated_cost_usd" in plan


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
