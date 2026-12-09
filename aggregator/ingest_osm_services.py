"""Seed service providers and offerings from the local OSM mirror.

The mirror is public OpenStreetMap data (ODbL), so this adds real providers
without scraping or inventing anything: no contact details are copied, and an
unknown price stays `not_listed` (null), never a guessed rate.

Usage:
    python3 ingest_osm_services.py --mirror ../research/maldives-online-businesses/osm_mirror.db \
        --aggregator aggregator.db
"""
from __future__ import annotations

import argparse
import sqlite3
import sys

import provenance
import store

SOURCE = "osm_odbl"

SCOPE_BY_FCLASS = {
    "pharmacy": "Pharmacy",
    "bank": "Banking",
    "hairdresser": "Beauty & Barber",
    "doctors": "Medical",
    "clinic": "Medical",
    "dentist": "Dental",
    "laundry": "Laundry",
    "car_wash": "Vehicle care",
}


def mirror_rows(mirror: sqlite3.Connection, limit: int | None = None) -> list[tuple]:
    placeholders = ",".join("?" * len(SCOPE_BY_FCLASS))
    sql = (f"SELECT fclass, name FROM places WHERE fclass IN ({placeholders})"
           " ORDER BY fclass, name IS NULL, name")
    params: list = list(SCOPE_BY_FCLASS)
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
    return list(mirror.execute(sql, params))


def ingest(mirror: sqlite3.Connection, aggregator: sqlite3.Connection,
           limit: int | None = None, source_record=None, now=None) -> dict:
    """Seed OSM services. Default-deny: raises ProvenanceDenied before any
    write unless `osm_odbl` is approved (or a matching approved record given)."""
    provenance.require_ingestible(
        aggregator, SOURCE, source_record=source_record, now=now)
    providers: set[str] = set()
    offering_ids: set[str] = set()
    skipped = 0
    for fclass, name in mirror_rows(mirror, limit):
        scope = SCOPE_BY_FCLASS.get(fclass)
        if scope is None:
            skipped += 1
            continue
        provider_id = store.upsert_service_provider(
            aggregator, name, scope=scope, source=SOURCE,
            source_record=source_record)
        # Use the stored display name so source casing variants cannot fork an offering.
        stored_name = aggregator.execute(
            "SELECT name FROM service_providers WHERE id = ?", (provider_id,)
        ).fetchone()[0]
        result = store.upsert_service_offering(
            aggregator,
            provider_id=provider_id,
            service_scope=scope,
            title=f"{stored_name} · {scope}",
            price=None,
            island=None,
            url=None,
            source=SOURCE,
            source_record=source_record,
        )
        providers.add(provider_id)
        offering_ids.add(result["offering_id"])
    aggregator.commit()
    return {"providers": len(providers), "offerings": len(offering_ids), "skipped": skipped}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mirror", required=True)
    parser.add_argument("--aggregator", required=True)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--lawful-basis", help="With --approved-by/--retention-days/--permitted-access: register+approve osm_odbl")
    parser.add_argument("--retention-days", type=int)
    parser.add_argument("--permitted-access", action="store_true")
    parser.add_argument("--approved-by", help="Named operator approving osm_odbl")
    parser.add_argument("--expires-at")
    parser.add_argument("--category", default="osm", choices=sorted(provenance.CATEGORIES), help="Source category recorded in the registry")
    args = parser.parse_args(argv)
    mirror = sqlite3.connect(f"file:{args.mirror}?mode=ro", uri=True)
    aggregator = sqlite3.connect(args.aggregator)
    try:
        if args.approved_by:
            if not (args.lawful_basis and args.retention_days and args.permitted_access):
                parser.error("--approved-by requires --lawful-basis, --retention-days and --permitted-access")
            provenance.ensure_approved_source(
                aggregator, SOURCE, lawful_basis=args.lawful_basis,
                retention_days=args.retention_days, permitted_access=True,
                approved_by=args.approved_by, expires_at=args.expires_at, category=args.category)
        print(ingest(mirror, aggregator, args.limit))
    finally:
        mirror.close()
        aggregator.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
