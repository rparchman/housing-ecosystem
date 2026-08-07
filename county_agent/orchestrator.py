"""
Orchestrates one ingestion run: fetch -> normalize -> delta -> write ->
tile-cache-invalidate, per configured source (county_agent/config.py),
with per-source error isolation (one bad county's fetch failure doesn't
abort the run for every other county — a real gap in the existing
scheduler, where weekly_fusion_pipeline's single try/except wraps the
*entire* four-stage pipeline in one block: any one source failing raises
and skips the whole week's run for every source, per
scheduler/scheduler_service.py).

Full metrics + structured logging (not print()) throughout — the
existing scrapers' error handling is print()-based (pipeline/scrapers/base_scraper.py),
which is fine for an interactively-run CLI scraper but not for a
service meant to run unattended and be observable afterward.
"""
import logging
import time
from dataclasses import dataclass, field
from typing import Optional

from county_agent import config, db, tiles
from county_agent.delta import DeltaResult, detect_deltas
from county_agent.ingestion import FetchError, fetch_arcgis_layer, fetch_shapefile
from county_agent.normalize import normalize_features

logger = logging.getLogger(__name__)


@dataclass
class SourceRunResult:
    key: str
    county: str
    status: str  # "ok" | "error"
    fetched: int = 0
    skipped_no_id: int = 0
    delta: dict = field(default_factory=dict)
    written: int = 0
    write_errors: list = field(default_factory=list)
    deleted: int = 0
    duration_seconds: float = 0.0
    error: Optional[str] = None


@dataclass
class RunResult:
    sources: list[SourceRunResult] = field(default_factory=list)
    started_at: Optional[float] = None
    finished_at: Optional[float] = None

    def summary(self) -> dict:
        return {
            "sources_run": len(self.sources),
            "sources_ok": sum(1 for s in self.sources if s.status == "ok"),
            "sources_error": sum(1 for s in self.sources if s.status == "error"),
            "total_fetched": sum(s.fetched for s in self.sources),
            "total_written": sum(s.written for s in self.sources),
            "total_deleted": sum(s.deleted for s in self.sources),
            "duration_seconds": round((self.finished_at or 0) - (self.started_at or 0), 2),
        }


def _run_arcgis_source(source: "config.ArcGISSource") -> SourceRunResult:
    result = SourceRunResult(key=source.key, county=source.county, status="ok")
    start = time.monotonic()
    try:
        features = fetch_arcgis_layer(
            source.feature_server_url, layer_id=source.layer_id, where=source.where,
        )
        result.fetched = len(features)

        normalized, skipped = normalize_features(features, county=source.county, field_map=source.field_map)
        result.skipped_no_id = skipped

        existing_hashes = db.fetch_existing_content_hashes(source.county)
        delta_result: DeltaResult = detect_deltas(normalized, existing_hashes)
        result.delta = delta_result.summary()

        written, write_errors = db.write_deltas(delta_result.to_write)
        result.written = written
        result.write_errors = write_errors

        result.deleted = db.mark_stale_deleted(source.county, [r["id"] for r in normalized])

        tiles.invalidate_cache(source.county)

    except FetchError as e:
        result.status = "error"
        result.error = f"fetch failed after retries: {e}"
        logger.error("county_agent source=%s: %s", source.key, result.error)
    except Exception as e:  # noqa: BLE001 - deliberate: isolate one source's failure from the rest of the run
        result.status = "error"
        result.error = str(e)
        logger.exception("county_agent source=%s: unexpected failure", source.key)
    finally:
        result.duration_seconds = round(time.monotonic() - start, 2)

    return result


def _run_shapefile_source(source: "config.ShapefileSource") -> SourceRunResult:
    result = SourceRunResult(key=source.key, county=source.county, status="ok")
    start = time.monotonic()
    try:
        features = fetch_shapefile(source.shp_path, source_srid=source.source_srid)
        result.fetched = len(features)

        normalized, skipped = normalize_features(features, county=source.county, field_map=source.field_map)
        result.skipped_no_id = skipped

        existing_hashes = db.fetch_existing_content_hashes(source.county)
        delta_result = detect_deltas(normalized, existing_hashes)
        result.delta = delta_result.summary()

        written, write_errors = db.write_deltas(delta_result.to_write)
        result.written = written
        result.write_errors = write_errors

        result.deleted = db.mark_stale_deleted(source.county, [r["id"] for r in normalized])

        tiles.invalidate_cache(source.county)

    except Exception as e:  # noqa: BLE001
        result.status = "error"
        result.error = str(e)
        logger.exception("county_agent source=%s: unexpected failure", source.key)
    finally:
        result.duration_seconds = round(time.monotonic() - start, 2)

    return result


def run(source_keys: Optional[list[str]] = None) -> RunResult:
    """
    Runs every configured source, or just `source_keys` if given.
    One source failing (fetch error, normalize error, DB error) is
    caught and recorded in that source's SourceRunResult — it does not
    stop the other sources from running, unlike the existing
    weekly_fusion_pipeline job.
    """
    run_result = RunResult(started_at=time.monotonic())

    arcgis_sources = [s for s in config.ARCGIS_SOURCES if source_keys is None or s.key in source_keys]
    shapefile_sources = [s for s in config.SHAPEFILE_SOURCES if source_keys is None or s.key in source_keys]

    for source in arcgis_sources:
        logger.info("county_agent: starting source=%s (arcgis, county=%s)", source.key, source.county)
        run_result.sources.append(_run_arcgis_source(source))

    for source in shapefile_sources:
        logger.info("county_agent: starting source=%s (shapefile, county=%s)", source.key, source.county)
        run_result.sources.append(_run_shapefile_source(source))

    run_result.finished_at = time.monotonic()
    logger.info("county_agent: run complete %s", run_result.summary())
    return run_result
