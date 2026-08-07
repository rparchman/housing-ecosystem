"""
Identify stale parcels and compress them into a local gzip archive.

"Stale" is keyed off `parcels.updated_at` (a real, existing column —
db/migrations/0001_init_schema.sql — NOT NULL DEFAULT now(), bumped
whenever county_agent writes a real change via its content_hash delta
check). A row that hasn't been updated in `stale_cutoff_days` has not
seen a real change from ingestion in that window — a reasonable, real
signal for "cold" data, as opposed to guessing at one.

This does not delete or modify the source rows. It's an export-and-
compress step only; the parcels stay exactly as they are in Postgres.
"""
import gzip
import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

logger = logging.getLogger(__name__)


@dataclass
class CompressionResult:
    parcel_count: int
    archive_path: str
    raw_bytes: int
    compressed_bytes: int

    @property
    def ratio(self) -> float:
        if self.raw_bytes == 0:
            return 0.0
        return round(1 - (self.compressed_bytes / self.raw_bytes), 4)


def identify_stale_parcels(get_cursor: Callable, cutoff_days: int) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT id, county, address, zip, zoning_code, area_sqft, assessed_value,
                   status, content_hash, created_at, updated_at
            FROM parcels
            WHERE updated_at < now() - (%(cutoff_days)s || ' days')::interval
            ORDER BY updated_at ASC
            """,
            {"cutoff_days": cutoff_days},
        )
        rows = cur.fetchall()
    logger.info("identify_stale_parcels: cutoff_days=%d -> %d stale rows", cutoff_days, len(rows))
    return rows


def _json_default(value):
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def compress_dataset(rows: list[dict], archive_dir: str, label: str = "parcels_stale") -> CompressionResult:
    """
    Writes `rows` as a single gzip-compressed JSON file to `archive_dir`
    (created if missing). Filename includes a UTC timestamp so repeated
    runs don't clobber each other.
    """
    os.makedirs(archive_dir, exist_ok=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    filename = f"{label}_{timestamp}.json.gz"
    path = os.path.join(archive_dir, filename)

    raw_bytes = json.dumps(rows, default=_json_default).encode("utf-8")
    with gzip.open(path, "wb") as f:
        f.write(raw_bytes)

    compressed_bytes = os.path.getsize(path)
    result = CompressionResult(
        parcel_count=len(rows),
        archive_path=path,
        raw_bytes=len(raw_bytes),
        compressed_bytes=compressed_bytes,
    )
    logger.info(
        "compress_dataset: %d rows -> %s (%d -> %d bytes, %.1f%% smaller)",
        result.parcel_count, path, result.raw_bytes, result.compressed_bytes, result.ratio * 100,
    )
    return result
