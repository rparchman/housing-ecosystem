"""
Schema mapping for the County Update Automation Agent.

Deliberately thin: pipeline.ingestion.parcel_normalizer.normalize_feature
already does the real work (field-alias resolution, acreage->sqft
conversion) and already matches the parcels table exactly. Reimplementing
that here would just create a second, divergent normalizer to keep in
sync — see the investigation note in county_agent/config.py about
pipeline/models/unified_parcel_model.py being a *different*, incompatible
schema that exists for the land-bank-listing fusion pipeline, not this one.
"""
import logging
from typing import Optional

from pipeline.ingestion.parcel_normalizer import normalize_feature

logger = logging.getLogger(__name__)


def normalize_features(
    features: list[dict],
    county: str,
    field_map: Optional[dict] = None,
) -> tuple[list[dict], int]:
    """
    Normalizes a batch of raw GeoJSON Features. Returns (normalized, skipped)
    where skipped is the count of features with no resolvable parcel id
    (normalize_feature returns None for those — same convention
    api/routes/ingestion.py already uses).
    """
    normalized = []
    skipped = 0
    for feature in features:
        record = normalize_feature(feature, county=county, field_map=field_map)
        if record is None:
            skipped += 1
            continue
        normalized.append(record)

    if skipped:
        logger.info("normalize_features: %s — %d of %d features skipped (no parcel id)",
                    county, skipped, len(features))

    return normalized, skipped
