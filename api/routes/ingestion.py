"""
Bulk parcel import. Accepts an uploaded GeoJSON FeatureCollection —
produced either directly by a GIS export or by converting a shapefile via
pipeline/ingestion/shapefile_to_geojson.read_shapefile_as_geojson (a
CLI/admin step; that converter's pyshp/pyproj dependency is intentionally
kept out of the API service) — normalizes, dedups, and upserts it into the
parcels table.

Restricted to staff/director/admin since this mutates the authoritative
parcel inventory.
"""
import json
import logging
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile

from api.auth import require_role
from api.db import get_cursor
from api import audit
from pipeline.ingestion.parcel_normalizer import normalize_feature
from pipeline.ingestion.dedup import dedup_parcels
from pipeline.ingestion.db_writer import bulk_upsert_parcels

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/bulk-import")
async def bulk_import_parcels(
    file: UploadFile = File(...),
    county: Optional[str] = Query(None, description="Applied to every imported parcel if the source data has no county field"),
    current_user: dict = Depends(require_role("staff", "director", "admin")),
):
    raw = await file.read()
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as e:
        raise HTTPException(400, f"Uploaded file is not valid JSON: {e}")

    features = payload.get("features") if isinstance(payload, dict) else None
    if not features:
        raise HTTPException(400, "Expected a GeoJSON FeatureCollection with a non-empty 'features' array")

    normalized = []
    skipped_no_id = 0
    for feature in features:
        record = normalize_feature(feature, county=county)
        if record is None:
            skipped_no_id += 1
            continue
        normalized.append(record)

    deduped = dedup_parcels(normalized, key="id")

    with get_cursor(commit=True) as cur:
        written, errors = bulk_upsert_parcels(cur, deduped)

        audit.record(
            action="bulk_import",
            entity_type="parcel",
            entity_id=f"batch:{file.filename}",
            actor_user_id=current_user["id"],
            after={
                "filename": file.filename,
                "features_received": len(features),
                "skipped_no_id": skipped_no_id,
                "deduped_count": len(deduped),
                "written": written,
                "error_count": len(errors),
            },
        )

    return {
        "filename": file.filename,
        "features_received": len(features),
        "skipped_no_id": skipped_no_id,
        "deduped_count": len(deduped),
        "written": written,
        "errors": errors,
    }
