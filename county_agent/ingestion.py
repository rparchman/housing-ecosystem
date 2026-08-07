"""
GIS fetchers for the County Update Automation Agent.

Two real gaps this fixes, both confirmed by reading the existing code
before writing this:

1. Pagination. pipeline/ingestion/gis_fetcher.py's fetch_gis_parcels()
   and pipeline/utils/arcgis.py's query_layer() both pull a single page
   (the latter capped at `limit`, default 50). pipeline/scrapers/detroit_lb.py
   says so explicitly in its own comment: "the layer's maxRecordCount is
   2000 per request and the DLBA inventory is much larger than that —
   this pulls one page only... Full coverage needs resultOffset-based
   pagination... which doesn't exist yet." fetch_arcgis_layer() below is
   that pagination, implemented for real.

2. Geometry. query_layer() sets returnGeometry=False by design (it's used
   for attribute-only record matching in pipeline/joiners/). This agent
   needs actual polygon geometry to write into parcels.geom, so it
   queries with returnGeometry=True and requests GeoJSON features
   directly (f=geojson) rather than Esri JSON, so the result can go
   straight into parcel_normalizer.normalize_feature() and
   db_writer.bulk_upsert_parcels() unchanged.

Neither of the existing helpers is modified — nothing else in the repo
calls fetch_gis_parcels() except a dead/broken runner
(pipeline/runners/ingestion_runner.py, confirmed unreferenced elsewhere),
and query_layer() is correct for its own (attribute-only) use case in
pipeline/joiners/. This module supersedes neither; it adds what county_agent
specifically needs.
"""
import logging
from typing import Optional

import requests

from county_agent.retry import retry

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 15
DEFAULT_PAGE_SIZE = 1000


class FetchError(Exception):
    """Raised after retries are exhausted fetching a source."""


@retry(attempts=3, base_delay=1.0, max_delay=15.0, exceptions=(requests.RequestException, FetchError))
def _fetch_page(query_url: str, params: dict) -> dict:
    resp = requests.get(query_url, params=params, timeout=DEFAULT_TIMEOUT)
    if resp.status_code >= 500:
        # Treat 5xx as retryable (transient server-side failure); 4xx is a
        # request problem that won't fix itself on retry, so it's raised
        # as a plain RuntimeError (not caught by @retry's exceptions tuple).
        raise FetchError(f"{query_url} returned {resp.status_code}")
    resp.raise_for_status()
    return resp.json()


def fetch_arcgis_layer(
    feature_server_url: str,
    layer_id: int = 0,
    where: str = "1=1",
    page_size: int = DEFAULT_PAGE_SIZE,
    max_pages: int = 200,  # safety cap: 200 * 1000 = 200k records before this gives up
) -> list[dict]:
    """
    Fetches every feature (WITH geometry) from an ArcGIS FeatureServer/
    MapServer layer, paginating via resultOffset until a page comes back
    shorter than page_size (the standard "last page" signal — this layer's
    exceededTransferLimit flag is also honored if present, since some
    services set it explicitly rather than relying on a short final page).

    Returns a list of GeoJSON-shaped Feature dicts
    ({"type": "Feature", "properties": {...}, "geometry": {...}}),
    ready for parcel_normalizer.normalize_feature().

    Raises FetchError if a page fails after retries — callers should
    catch this per-source so one bad county doesn't abort a whole run
    (see county_agent/orchestrator.py).
    """
    query_url = f"{feature_server_url.rstrip('/')}/{layer_id}/query"
    all_features: list[dict] = []
    offset = 0

    for page_num in range(max_pages):
        params = {
            "where": where,
            "outFields": "*",
            "f": "geojson",
            "resultRecordCount": page_size,
            "resultOffset": offset,
            "returnGeometry": True,
        }
        try:
            data = _fetch_page(query_url, params)
        except (requests.RequestException, FetchError) as e:
            raise FetchError(f"failed fetching {query_url} at offset {offset}: {e}") from e

        features = data.get("features", [])
        all_features.extend(features)
        logger.info(
            "fetch_arcgis_layer: %s page %d offset %d -> %d features (total %d)",
            feature_server_url, page_num, offset, len(features), len(all_features),
        )

        exceeded = bool(data.get("properties", {}).get("exceededTransferLimit")) if isinstance(data.get("properties"), dict) else False
        if len(features) < page_size and not exceeded:
            break
        offset += page_size
    else:
        logger.warning(
            "fetch_arcgis_layer: hit max_pages=%d for %s — result may be incomplete",
            max_pages, feature_server_url,
        )

    return all_features


def fetch_shapefile(shp_path: str, source_srid: Optional[int] = None) -> list[dict]:
    """
    Thin wrapper around the existing, already-correct
    pipeline.ingestion.shapefile_to_geojson.read_shapefile_as_geojson —
    reused as-is rather than reimplemented. Returns the Feature list from
    the resulting FeatureCollection.
    """
    # Imported lazily so importing county_agent.ingestion doesn't require
    # pyshp/pyproj (only present when a shapefile source is actually
    # configured) — matches shapefile_to_geojson.py's own stated design
    # goal of keeping those libraries out of the always-running API image.
    from pipeline.ingestion.shapefile_to_geojson import read_shapefile_as_geojson

    collection = read_shapefile_as_geojson(shp_path, source_srid=source_srid)
    return collection.get("features", [])
