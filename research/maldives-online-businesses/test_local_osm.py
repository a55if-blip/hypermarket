"""Tests for the unlimited local OSM mirror. Run: python3 test_local_osm.py"""
import sqlite3
import struct
import sys
import tempfile
import zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import local_osm


def _gpkg_point(lon, lat, envelope=False):
    # flags bits 1-3 hold the envelope indicator, so an XY envelope sets 0b010.
    header = b"GP" + bytes([0]) + bytes([2 if envelope else 0]) + struct.pack("<i", 4326)
    if envelope:
        header += struct.pack("<4d", lon, lon, lat, lat)
    wkb = bytes([1]) + struct.pack("<I", 1) + struct.pack("<dd", lon, lat)
    return header + wkb


def _gpkg_polygon():
    return b"GP" + bytes([0, 1]) + struct.pack("<i", 4326) + bytes([1]) + struct.pack("<I", 3)


def _make_gpkg(path):
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE gis_osm_pois_free_1 (fid INTEGER PRIMARY KEY, geom BLOB,"
        " fclass TEXT, name TEXT, osm_id INTEGER)")
    conn.execute(
        "CREATE TABLE gis_osm_pois_a_free_1 (fid INTEGER PRIMARY KEY, geom BLOB, fclass TEXT)")
    conn.executemany("INSERT INTO gis_osm_pois_free_1 VALUES (?,?,?,?,?)", [
        (1, _gpkg_point(73.51, 4.17), "shop", "Island Electronics", 101),
        (2, _gpkg_point(73.20, 2.90, envelope=True), "marketplace", "Hithadhoo Market", 102),
        (3, _gpkg_polygon(), "park", "Area Park", 103),
    ])
    conn.execute("INSERT INTO gis_osm_pois_a_free_1 VALUES (1, ?, 'park')",
                 (_gpkg_polygon(),))
    conn.commit()
    conn.close()
    return path


def _db():
    conn = sqlite3.connect(":memory:")
    local_osm.ensure_schema(conn)
    return conn


def test_parse_point_with_and_without_envelope():
    assert local_osm.parse_gpkg_point(_gpkg_point(73.5, 4.2)) == (73.5, 4.2)
    assert local_osm.parse_gpkg_point(_gpkg_point(73.5, 4.2, envelope=True)) == (73.5, 4.2)
    assert local_osm.parse_gpkg_point(_gpkg_polygon()) is None
    assert local_osm.parse_gpkg_point(None) is None
    assert local_osm.parse_gpkg_point(b"not-a-geometry") is None


def test_import_reads_points_and_skips_polygons():
    with tempfile.TemporaryDirectory() as tmp:
        gpkg = _make_gpkg(Path(tmp) / "maldives.gpkg")
        db = _db()
        result = local_osm.import_gpkg(gpkg, db)
    assert result["imported"] == 2
    assert result["skipped"] == 2  # one polygon point layer row + empty area layer
    rows = db.execute("SELECT name, fclass, lat, lon FROM places ORDER BY place_id").fetchall()
    assert rows[0] == ("Island Electronics", "shop", 4.17, 73.51)
    assert rows[1] == ("Hithadhoo Market", "marketplace", 2.90, 73.20)


def test_import_is_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        gpkg = _make_gpkg(Path(tmp) / "maldives.gpkg")
        db = _db()
        local_osm.import_gpkg(gpkg, db)
        local_osm.import_gpkg(gpkg, db)
    assert db.execute("SELECT COUNT(*) FROM places").fetchone()[0] == 2


def test_search_by_name_class_and_limit():
    with tempfile.TemporaryDirectory() as tmp:
        gpkg = _make_gpkg(Path(tmp) / "maldives.gpkg")
        db = _db()
        local_osm.import_gpkg(gpkg, db)
    assert [p["name"] for p in local_osm.search(db, "island")] == ["Island Electronics"]
    assert [p["name"] for p in local_osm.search(db, "marketplace")] == ["Hithadhoo Market"]
    assert len(local_osm.search(db, "")) == 2
    assert len(local_osm.search(db, "", limit=1)) == 1


def test_stats_carry_source_and_attribution():
    with tempfile.TemporaryDirectory() as tmp:
        gpkg = _make_gpkg(Path(tmp) / "maldives.gpkg")
        db = _db()
        local_osm.import_gpkg(gpkg, db)
    out = local_osm.stats(db)
    assert out["places"] == 2
    assert out["attribution"] == local_osm.ATTRIBUTION
    assert "ODbL" in out["source"]


def test_ttl_gates_refresh_and_force_overrides():
    db = _db()
    db.execute("INSERT OR REPLACE INTO mirror_meta VALUES ('imported_at', ?)",
               (local_osm.datetime.now(local_osm.timezone.utc).isoformat(),))
    db.commit()
    calls = []

    def fake_fetch(dest):
        calls.append(dest)
        raise AssertionError("must not fetch while fresh")

    assert local_osm.refresh(db, fetch=fake_fetch)["reason"] == "fresh"
    assert calls == []


def test_refresh_imports_from_injected_zip_then_skips():
    with tempfile.TemporaryDirectory() as tmp:
        gpkg = _make_gpkg(Path(tmp) / "maldives.gpkg")
        zip_path = Path(tmp) / "extract.zip"
        with zipfile.ZipFile(zip_path, "w") as archive:
            archive.write(gpkg, "maldives-latest-free.gpkg")
        db = _db()
        first = local_osm.refresh(db, zip_path=zip_path, force=True)
        assert first["imported"] == 2 and first["refreshed"] is True
        second = local_osm.refresh(db, zip_path=zip_path)
        assert second["reason"] == "fresh"


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn(); print(f"PASS {name}")
            except Exception as e:
                fails += 1; print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
