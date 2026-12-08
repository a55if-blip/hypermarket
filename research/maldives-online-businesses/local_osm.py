"""Unlimited local OSM passes for the Maldives at zero cost, no API key.

Public Overpass is rate-limited and meant for occasional use. Instead, download
Geofabrik's Maldives GeoPackage once (free, no key), import its POI layers into
SQLite, and query locally as often as you like. Refresh is TTL-bounded unless
forced, so the public download server is hit at most once per TTL.

GeoPackage is SQLite, so this uses only the standard library. Point geometry is
GPKG header + WKB; polygons are skipped (we only need POI points).
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import struct
import sys
import tempfile
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

EXTRACT_URL = "https://download.geofabrik.de/asia/maldives/maldives-latest-free.gpkg.zip"
USER_AGENT = "MaldivesOnlineBusinesses/1.0 (local OSM mirror; stdlib)"
SOURCE = "Geofabrik Maldives extract (OpenStreetMap, ODbL)"
ATTRIBUTION = "© OpenStreetMap contributors (ODbL)"
DEFAULT_TTL_HOURS = 24 * 7
GPKG_MAGIC = b"GP"
ENVELOPE_BYTES = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS places (
            place_id   TEXT PRIMARY KEY,
            layer      TEXT NOT NULL,
            fclass     TEXT,
            name       TEXT,
            lat        REAL NOT NULL,
            lon        REAL NOT NULL,
            osm_id     INTEGER,
            source     TEXT NOT NULL,
            imported_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_places_fclass ON places(fclass);
        CREATE INDEX IF NOT EXISTS idx_places_name ON places(name);
        CREATE TABLE IF NOT EXISTS mirror_meta (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """
    )
    conn.execute("INSERT OR IGNORE INTO mirror_meta VALUES ('source', ?)", (SOURCE,))
    conn.execute("INSERT OR IGNORE INTO mirror_meta VALUES ('attribution', ?)", (ATTRIBUTION,))
    conn.commit()


def parse_gpkg_point(blob: bytes | None) -> tuple[float, float] | None:
    """Return (lon, lat) for a GPKG point, or None for other/empty geometry."""
    if not blob or len(blob) < 8 + 21 or blob[:2] != GPKG_MAGIC:
        return None
    envelope = ENVELOPE_BYTES.get((blob[3] >> 1) & 0x07)
    if envelope is None:
        return None
    wkb = blob[8 + envelope:]
    if len(wkb) < 21:
        return None
    endian = "<" if wkb[0] == 1 else ">"
    geometry_type = struct.unpack(endian + "I", wkb[1:5])[0]
    if geometry_type != 1:  # Point only; skip lines/polygons.
        return None
    lon, lat = struct.unpack(endian + "dd", wkb[5:21])
    return lon, lat


def _quote(name: str) -> str:
    if not name.replace("_", "").isalnum():
        raise ValueError(f"unsupported table name: {name!r}")
    return f'"{name}"'


def poi_tables(conn: sqlite3.Connection) -> list[str]:
    tables = [row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'gis_%'")]
    found = []
    for table in tables:
        columns = {row[1] for row in conn.execute(f"PRAGMA table_info({_quote(table)})")}
        if {"geom", "fclass"} <= columns:
            found.append(table)
    return sorted(found)


def import_gpkg(gpkg_path: Path, db: sqlite3.Connection) -> dict:
    """Import every POI point layer; idempotent by (layer, fid)."""
    ensure_schema(db)
    src = sqlite3.connect(f"file:{gpkg_path}?mode=ro", uri=True)
    imported = skipped = 0
    tables: list[str] = []
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        tables = poi_tables(src)
        for table in tables:
            columns = {row[1] for row in src.execute(f"PRAGMA table_info({_quote(table)})")}
            name_expr = "name" if "name" in columns else "NULL"
            osm_expr = "osm_id" if "osm_id" in columns else "NULL"
            rows = src.execute(
                f"SELECT fid, geom, fclass, {name_expr}, {osm_expr} FROM {_quote(table)}"
            )
            for fid, geom, fclass, name, osm_id in rows:
                parsed = parse_gpkg_point(geom)
                if parsed is None:
                    skipped += 1
                    continue
                lon, lat = parsed
                db.execute(
                    """INSERT OR REPLACE INTO places
                         (place_id, layer, fclass, name, lat, lon, osm_id, source, imported_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (f"{table}:{fid}", table, fclass, name, lat, lon, osm_id, SOURCE, now),
                )
                imported += 1
        db.execute("INSERT OR REPLACE INTO mirror_meta VALUES ('imported_at', ?)", (now,))
        db.commit()
    finally:
        src.close()
    return {"imported": imported, "skipped": skipped, "tables": tables}


def download_extract(dest: Path, url: str = EXTRACT_URL, timeout: float = 90.0) -> Path:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        dest.write_bytes(response.read())
    return dest


def extract_gpkg(zip_path: Path, workdir: Path) -> Path:
    with zipfile.ZipFile(zip_path) as archive:
        members = [name for name in archive.namelist() if name.endswith(".gpkg")]
        if not members:
            raise ValueError(f"no .gpkg member in {zip_path}")
        archive.extract(members[0], workdir)
        return workdir / members[0]


def is_fresh(db: sqlite3.Connection, ttl_hours: float) -> bool:
    row = db.execute("SELECT value FROM mirror_meta WHERE key='imported_at'").fetchone()
    if not row:
        return False
    try:
        imported = datetime.fromisoformat(row[0])
    except ValueError:
        return False
    if imported.tzinfo is None:
        imported = imported.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - imported).total_seconds()
    return age < ttl_hours * 3600


def refresh(db: sqlite3.Connection, *, zip_path: Path | None = None,
            ttl_hours: float = DEFAULT_TTL_HOURS, force: bool = False,
            fetch=download_extract, workdir: Path | None = None) -> dict:
    """Import the extract unless the mirror is fresh. Never hits the network on skip."""
    ensure_schema(db)
    if not force and is_fresh(db, ttl_hours):
        return {"refreshed": False, "reason": "fresh", "ttl_hours": ttl_hours}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(workdir or tmp)
        work.mkdir(parents=True, exist_ok=True)
        if zip_path is None:
            zip_path = fetch(work / "maldives-latest-free.gpkg.zip")
        gpkg = extract_gpkg(Path(zip_path), work)
        result = import_gpkg(gpkg, db)
    return {"refreshed": True, **result}


def search(db: sqlite3.Connection, keyword: str = "", limit: int = 50) -> list[dict]:
    keyword = (keyword or "").strip()
    like = f"%{keyword}%"
    rows = db.execute(
        """SELECT place_id, fclass, name, lat, lon
             FROM places
            WHERE ? = '' OR name LIKE ? OR fclass LIKE ?
            ORDER BY name IS NULL, name, place_id
            LIMIT ?""",
        (keyword, like, like, max(1, int(limit))),
    )
    return [{"place_id": pid, "fclass": fclass, "name": name, "lat": lat, "lon": lon}
            for pid, fclass, name, lat, lon in rows]


def stats(db: sqlite3.Connection) -> dict:
    meta = dict(db.execute("SELECT key, value FROM mirror_meta"))
    count = db.execute("SELECT COUNT(*) FROM places").fetchone()[0]
    classes = [row[0] for row in db.execute(
        "SELECT fclass FROM places GROUP BY fclass ORDER BY COUNT(*) DESC LIMIT 10")]
    return {"places": count, "top_fclasses": classes, **meta}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="osm_mirror.db")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--zip", help="import an already-downloaded extract")
    parser.add_argument("--ttl-hours", type=float, default=DEFAULT_TTL_HOURS)
    parser.add_argument("--search", default=None)
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--stats", action="store_true")
    args = parser.parse_args(argv)

    conn = sqlite3.connect(args.db)
    try:
        ensure_schema(conn)
        output: dict = {}
        if args.refresh or args.zip:
            output["refresh"] = refresh(
                conn, zip_path=Path(args.zip) if args.zip else None,
                ttl_hours=args.ttl_hours, force=args.force,
            )
        if args.search is not None:
            output["search"] = search(conn, args.search, args.limit)
        if args.stats or not output:
            output["stats"] = stats(conn)
    finally:
        conn.close()
    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
