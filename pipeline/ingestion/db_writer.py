"""
Bulk-upserts normalized parcel records into the `parcels` table.

Previously this module opened its own hardcoded psycopg2 connection
(dbname/user/password/host literally in source) instead of using the app's
connection pool, and its INSERT targeted columns (parcel_id, city, state,
zip, land_value, building_value, geometry) that don't exist in the real
schema (db/migrations/0001_init_schema.sql defines id, county, address,
owner_id, zoning_code, area_sqft, assessed_value, geom) — it would have
failed immediately against the real database, and shipped a real-looking
password in source control in the meantime. Rewritten to take an
already-open cursor (api.db.get_cursor) and match the actual schema.

content_hash (db/migrations/0007_parcel_content_hash.sql) is an optional
field on each parcel dict, keyed "_content_hash" — set by
county_agent/delta.py's compute_content_hash() when the caller is the
County Update Automation Agent. The existing caller
(api/routes/ingestion.py's POST /bulk-import) doesn't set it, so it
upserts as NULL there, same as before this column existed — this is a
backward-compatible extension, not a breaking change, and requires
migration 0007 to be applied (adds the column) before this runs.
"""
import json
import logging
from typing import Tuple

logger = logging.getLogger(__name__)

_UPSERT_SQL = """
    INSERT INTO parcels (id, county, address, zip, zoning_code, area_sqft, assessed_value, geom, content_hash)
    VALUES (
        %(id)s, %(county)s, %(address)s, %(zip)s, %(zoning_code)s, %(area_sqft)s, %(assessed_value)s,
        CASE WHEN %(geometry)s IS NULL THEN NULL
             ELSE ST_SetSRID(ST_GeomFromGeoJSON(%(geometry)s), 4326)
        END,
        %(content_hash)s
    )
    ON CONFLICT (id) DO UPDATE SET
        county          = EXCLUDED.county,
        address         = EXCLUDED.address,
        zip             = EXCLUDED.zip,
        zoning_code     = EXCLUDED.zoning_code,
        area_sqft       = EXCLUDED.area_sqft,
        assessed_value  = EXCLUDED.assessed_value,
        geom            = COALESCE(EXCLUDED.geom, parcels.geom),
        content_hash    = COALESCE(EXCLUDED.content_hash, parcels.content_hash),
        updated_at      = now()
"""


def bulk_upsert_parcels(cur, parcels: list) -> Tuple[int, list]:
    """
    Upserts each normalized parcel dict (see parcel_normalizer.normalize_feature)
    within the caller's transaction. Uses a SAVEPOINT per record so one bad
    record (e.g. an FK violation on an unrecognized zoning_code) doesn't
    abort the whole batch — the failing record is rolled back to the
    savepoint and recorded in `errors`, and the rest of the batch continues.

    Returns (written_count, errors) where errors is a list of
    {"id": ..., "error": ...} dicts.
    """
    written = 0
    errors = []

    for parcel in parcels:
        cur.execute("SAVEPOINT parcel_upsert")
        try:
            cur.execute(_UPSERT_SQL, {
                "id": parcel["id"],
                "county": parcel.get("county"),
                "address": parcel.get("address"),
                "zip": parcel.get("zip"),
                "zoning_code": parcel.get("zoning_code"),
                "area_sqft": parcel.get("area_sqft"),
                "assessed_value": parcel.get("assessed_value"),
                "geometry": json.dumps(parcel["geometry"]) if parcel.get("geometry") else None,
                "content_hash": parcel.get("_content_hash"),
            })
            cur.execute("RELEASE SAVEPOINT parcel_upsert")
            written += 1
        except Exception as e:
            cur.execute("ROLLBACK TO SAVEPOINT parcel_upsert")
            logger.warning("bulk_upsert_parcels: failed to write parcel %s: %s", parcel.get("id"), e)
            errors.append({"id": parcel.get("id"), "error": str(e)})

    logger.info("bulk_upsert_parcels: %d written, %d errors", written, len(errors))
    return written, errors
