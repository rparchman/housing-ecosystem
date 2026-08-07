"""
Loads pipeline/config/statewide_landbank_dataset.json into Postgres/PostGIS.

Idempotent: re-running upserts owners/zoning/parcels/landbank rather than
duplicating them. Run migrations first (db/migrate.py).

Usage:
    DATABASE_URL=postgresql://user:pass@localhost:5432/housing python3 db/seed.py
"""
import json
import os
import sys
import urllib.parse
from pathlib import Path

import psycopg2

DATASET_PATH = Path(__file__).parent.parent / "pipeline" / "config" / "statewide_landbank_dataset.json"

# pipeline/config/statewide_landbank_dataset.json is a frozen snapshot that
# was captured before listing_url existed on the EPP scrapers (see
# pipeline/scrapers/epropertyplus_base.py) — every one of its ~3,989
# records has listing_url=null, which means no "View photos" link ever
# shows up in the app for any seeded parcel. listing_url is backfilled
# here from each record's landbank['source'] + landbank['parcel_id']
# (the EPP parcelNumber), reusing the exact same deep-link URL shape as
# EPPPublicScraper.listing_url_for() — see that method's docstring for
# why this shape and its verification caveats.
SOURCE_TO_SUBDOMAIN = {
    "wayne_lb": "public-wclb",
    "ingham_lb": "public-lans",
    "kalamazoo_lb": "public-kzoo",
    "saginaw_lb": "public-sclb",
    "state_landbank_lb": "public-mlb",
    "calhoun_lb": "public-cclb",
}


def build_listing_url(source: str, parcel_number: str) -> str:
    subdomain = SOURCE_TO_SUBDOMAIN.get(source)
    if not subdomain:
        return None
    base_url = f"https://{subdomain}.epropertyplus.com"
    if not parcel_number:
        return f"{base_url}/landmgmtpub/app/base/propertySearch"

    search_info = {
        "criteria": {
            "criterias": [
                {
                    "name": "parcelNumber",
                    "subCriterias": [
                        {"name": "parcelNumber", "value": parcel_number, "operator": "LIKE"},
                        {"name": "propertyAddress1", "value": parcel_number, "operator": "LIKE"},
                        {"name": "city", "value": parcel_number, "operator": "LIKE"},
                    ],
                }
            ]
        }
    }
    query = urllib.parse.quote(json.dumps(search_info, separators=(",", ":")))
    return f"{base_url}/landmgmtpub/app/base/propertySearch?searchInfo={query}"


def get_database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("ERROR: DATABASE_URL env var is not set.", file=sys.stderr)
        sys.exit(1)
    return url


def seed():
    if not DATASET_PATH.exists():
        print(f"ERROR: dataset not found at {DATASET_PATH}", file=sys.stderr)
        sys.exit(1)

    records = json.loads(DATASET_PATH.read_text())
    conn = psycopg2.connect(get_database_url())
    conn.autocommit = False

    owner_ids: dict[str, int] = {}
    zoning_seen: set[str] = set()
    parcel_count = 0
    landbank_count = 0
    deleted_count = 0

    # Parcel ids belonging to the current dataset. Used below to clean up
    # stale rows — this script only ever INSERT/UPDATEs what's in the
    # dataset, it never removed parcels that fall out of it, so leftover
    # records from earlier test seeds (different id format, no matching
    # land bank data, e.g. from before the real statewide dataset existed)
    # would otherwise linger in the DB forever and show up in the app with
    # no photos/listing link since they were never real land bank records.
    current_ids = [r["parcel_id"] for r in records if r.get("parcel_id")]

    try:
        with conn.cursor() as cur:
            for record in records:
                owner_name = record.get("owner")
                owner_id = None
                if owner_name:
                    if owner_name in owner_ids:
                        owner_id = owner_ids[owner_name]
                    else:
                        cur.execute(
                            """
                            INSERT INTO owners (name)
                            VALUES (%s)
                            ON CONFLICT DO NOTHING
                            RETURNING id
                            """,
                            (owner_name,),
                        )
                        row = cur.fetchone()
                        if row is None:
                            cur.execute("SELECT id FROM owners WHERE name = %s", (owner_name,))
                            row = cur.fetchone()
                        owner_id = row[0]
                        owner_ids[owner_name] = owner_id

                # The synthetic dev dataset uses "zoning_code"/"area_sqft";
                # the real ingestion pipeline's UnifiedParcelModel produces
                # "zoning"/"sqft" instead (see pipeline/models/
                # unified_parcel_model.py) — these names diverged from what
                # this seeder originally expected, which meant real pipeline
                # output would have loaded with zoning/area silently null.
                # Accept either so both sources work.
                zoning_code = record.get("zoning_code") or record.get("zoning")
                area_sqft = record.get("area_sqft") or record.get("sqft")
                if zoning_code and zoning_code not in zoning_seen:
                    cur.execute(
                        "INSERT INTO zoning_codes (code) VALUES (%s) ON CONFLICT DO NOTHING",
                        (zoning_code,),
                    )
                    zoning_seen.add(zoning_code)

                geom = record.get("geometry")
                cur.execute(
                    """
                    INSERT INTO parcels (
                        id, county, address, zip, owner_id, zoning_code,
                        area_sqft, assessed_value, geom, updated_at
                    )
                    VALUES (
                        %(id)s, %(county)s, %(address)s, %(zip)s, %(owner_id)s, %(zoning_code)s,
                        %(area_sqft)s, %(assessed_value)s,
                        ST_SetSRID(ST_GeomFromGeoJSON(%(geom)s), 4326), now()
                    )
                    ON CONFLICT (id) DO UPDATE SET
                        county = EXCLUDED.county,
                        address = EXCLUDED.address,
                        zip = COALESCE(EXCLUDED.zip, parcels.zip),
                        owner_id = EXCLUDED.owner_id,
                        zoning_code = COALESCE(EXCLUDED.zoning_code, parcels.zoning_code),
                        -- COALESCE, not straight assignment: db/backfill_gis.py
                        -- fills area_sqft/zip/zoning from county GIS, and the
                        -- scraped land bank feed has those as null. Assigning
                        -- EXCLUDED directly meant every re-seed silently erased
                        -- the enrichment.
                        area_sqft = COALESCE(EXCLUDED.area_sqft, parcels.area_sqft),
                        assessed_value = EXCLUDED.assessed_value,
                        -- Never downgrade a real boundary to a centroid. The
                        -- scraped feed only ever supplies a Point; once GIS has
                        -- given a parcel its true Polygon, re-seeding must
                        -- leave it alone. Without this guard the demo-morning
                        -- `python db/seed.py` in docs/demo-runbook.md would
                        -- undo the entire backfill every single time.
                        geom = CASE
                            WHEN parcels.geom IS NULL THEN EXCLUDED.geom
                            WHEN ST_GeometryType(parcels.geom) = 'ST_Point' THEN EXCLUDED.geom
                            ELSE parcels.geom
                        END,
                        updated_at = now()
                    """,
                    {
                        "id": record["parcel_id"],
                        "county": record["county"],
                        "address": record.get("address"),
                        "zip": record.get("zip"),
                        "owner_id": owner_id,
                        "zoning_code": zoning_code,
                        "area_sqft": area_sqft,
                        "assessed_value": record.get("assessed_value"),
                        "geom": json.dumps(geom) if geom else None,
                    },
                )
                parcel_count += 1

                landbank = record.get("landbank")
                if landbank:
                    cur.execute(
                        """
                        INSERT INTO landbank_entries (parcel_id, program, status, photo_url, listing_url, updated_at)
                        VALUES (%(parcel_id)s, %(program)s, %(status)s, %(photo_url)s, %(listing_url)s, now())
                        ON CONFLICT (parcel_id) DO UPDATE SET
                            program = EXCLUDED.program,
                            status = EXCLUDED.status,
                            photo_url = EXCLUDED.photo_url,
                            listing_url = EXCLUDED.listing_url,
                            updated_at = now()
                        """,
                        {
                            "parcel_id": record["parcel_id"],
                            "program": landbank.get("program"),
                            "status": landbank.get("status"),
                            "photo_url": landbank.get("photo_url"),
                            "listing_url": landbank.get("listing_url")
                                or build_listing_url(landbank.get("source"), landbank.get("parcel_id")),
                        },
                    )
                    landbank_count += 1

            # Safety guard: never let an empty/corrupt dataset file wipe the
            # entire parcels table — only run the cleanup if the dataset
            # actually loaded a meaningful number of records.
            if current_ids:
                cur.execute(
                    "DELETE FROM parcels WHERE NOT (id = ANY(%(ids)s))",
                    {"ids": current_ids},
                )
                deleted_count = cur.rowcount

        conn.commit()
        print(f"Seeded {parcel_count} parcels, {landbank_count} landbank entries, "
              f"{len(owner_ids)} owners, {len(zoning_seen)} zoning codes. "
              f"Removed {deleted_count} stale parcel(s) no longer in the dataset.")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    seed()
