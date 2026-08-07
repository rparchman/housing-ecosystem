"""
PostGIS writer for the County Update Automation Agent.

Wraps pipeline.ingestion.db_writer.bulk_upsert_parcels (which already has
per-record SAVEPOINT-based partial-failure isolation — see that module's
own docstring) rather than reimplementing an UPSERT statement here, which
would just create a second copy of that SQL to keep in sync with the real
schema.

Adds two things bulk_upsert_parcels doesn't do on its own:
1. fetch_existing_content_hashes — reads back {parcel_id: content_hash}
   for a county, the input delta.detect_deltas() needs.
2. mark_stale_deleted — deletes parcels no longer present in a source's
   latest fetch, scoped to (county, source-covered ids) rather than
   db/seed.py's global "DELETE WHERE id NOT IN current dataset" — that
   scoping matters because this agent may run for a single source/county
   at a time; using db/seed.py's global version here would delete every
   *other* county's parcels the moment this agent ran for just one county.
"""
import logging

from api.db import get_cursor
from pipeline.ingestion.db_writer import bulk_upsert_parcels

logger = logging.getLogger(__name__)


def fetch_existing_content_hashes(county: str) -> dict[str, "str | None"]:
    """
    {parcel_id: content_hash} for every parcel currently stored for this
    county. content_hash is None for rows never hashed by this agent
    (see db/migrations/0007_parcel_content_hash.sql's column comment) —
    delta.detect_deltas() treats that the same as "changed."
    """
    with get_cursor() as cur:
        cur.execute(
            "SELECT id, content_hash FROM parcels WHERE lower(county) = lower(%(county)s)",
            {"county": county},
        )
        return {row["id"]: row["content_hash"] for row in cur.fetchall()}


def write_deltas(records_to_write: list[dict]) -> tuple[int, list]:
    """
    Writes only the records delta.detect_deltas() classified as
    created/updated (DeltaResult.to_write) — unchanged records are never
    re-sent to the database at all, which is the whole point of hashing:
    a re-run where nothing actually changed does zero writes here instead
    of unconditionally overwriting every row like db/seed.py does today.
    """
    if not records_to_write:
        return 0, []
    with get_cursor(commit=True) as cur:
        return bulk_upsert_parcels(cur, records_to_write)


def mark_stale_deleted(county: str, current_ids: list[str]) -> int:
    """
    Deletes parcels for `county` whose id is no longer present in
    `current_ids` (this source's latest fetch). Scoped to one county per
    call — safe to run even if other counties haven't been re-ingested
    in this same process, unlike a global delete.

    Guarded the same way db/seed.py guards its own cleanup: refuses to
    run if current_ids is empty, so a source that returned zero records
    (e.g. a transient empty response that slipped past retry) can't wipe
    an entire county's parcels.
    """
    if not current_ids:
        logger.warning("mark_stale_deleted: current_ids is empty for county=%s — refusing to delete anything", county)
        return 0

    with get_cursor(commit=True) as cur:
        cur.execute(
            "DELETE FROM parcels WHERE lower(county) = lower(%(county)s) AND NOT (id = ANY(%(ids)s))",
            {"county": county, "ids": current_ids},
        )
        deleted = cur.rowcount

    if deleted:
        logger.info("mark_stale_deleted: county=%s removed %d stale parcels", county, deleted)
    return deleted
