"""
Registry of GIS sources the County Update Automation Agent manages.

Scope note: this agent owns the polygon-geometry GIS ingestion path —
ArcGIS FeatureServer/MapServer layers and converted shapefiles that write
into the `parcels` table (id, county, address, zip, zoning_code,
area_sqft, assessed_value, geom). It deliberately does NOT re-implement
land bank *listing* ingestion (price/status/program/photo_url) — that
pipeline already exists and works (pipeline/scrapers/*_lb.py +
pipeline/agents/fusion_pipeline_agent.py, run weekly by
scheduler/scheduler_service.py's weekly_fusion_pipeline job) and writes
into landbank_entries, a different table with a different shape. Building
a second, competing ingestion path for the same data would violate "do
not break current architecture." If a source publishes both a parcel
GIS layer and a land bank listing feed, it gets one entry here (for the
GIS/geometry side) and is likely already covered separately on the
listings side.
"""
from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class ArcGISSource:
    """An ArcGIS FeatureServer/MapServer layer providing parcel polygons."""

    key: str  # stable identifier, used as the county_agent run/report key
    county: str
    feature_server_url: str
    layer_id: int = 0
    where: str = "1=1"
    # Per-source field aliases, passed through to
    # pipeline.ingestion.parcel_normalizer.normalize_feature's field_map —
    # only needed when a source's column names aren't already covered by
    # that function's built-in alias list.
    field_map: dict = field(default_factory=dict)
    notes: str = ""


@dataclass(frozen=True)
class ShapefileSource:
    """A shapefile drop (manually staged or fetched) for one-time/periodic conversion."""

    key: str
    county: str
    shp_path: str
    source_srid: Optional[int] = None
    field_map: dict = field(default_factory=dict)
    notes: str = ""


# Verified-live sources only — mirrors the standard this codebase already
# holds itself to for pipeline/scrapers/*_lb.py (each of those documents
# how/when it was confirmed rather than being taken on faith). Detroit's
# DLBA FeatureServer is confirmed live and already queried successfully
# elsewhere in this repo (pipeline/scrapers/detroit_lb.py), but that
# existing query explicitly sets returnGeometry=False (it only needs
# attributes for record matching) — this agent queries the same layer
# WITH geometry, which is new.
ARCGIS_SOURCES: tuple[ArcGISSource, ...] = (
    ArcGISSource(
        key="detroit_dlba_parcels",
        county="wayne",
        feature_server_url=(
            "https://services2.arcgis.com/qvkbeam7Wirps6zC/arcgis/rest/services/"
            "DLBA_Owned_Properties/FeatureServer"
        ),
        layer_id=0,
        field_map={"id": "parcel_id", "address": "name"},
        notes=(
            "Confirmed live (see pipeline/scrapers/detroit_lb.py). Field names "
            "confirmed via /FeatureServer/0?f=json: parcel_id, name (address). "
            "No zip/zoning/assessed_value fields published via this layer as of "
            "the last confirmation — those will normalize to None here, which "
            "is correct (not a bug), until/unless DLBA publishes them."
        ),
    ),
)

SHAPEFILE_SOURCES: tuple[ShapefileSource, ...] = (
    # Empty on purpose: no shapefile has been staged for this agent yet.
    # Add entries here once a county drops a .shp for conversion via
    # pipeline/ingestion/shapefile_to_geojson.py — that module already
    # exists and is reused as-is by county_agent/ingestion.py, not
    # reimplemented.
)


def all_source_keys() -> list[str]:
    return [s.key for s in ARCGIS_SOURCES] + [s.key for s in SHAPEFILE_SOURCES]


def get_arcgis_source(key: str) -> Optional[ArcGISSource]:
    return next((s for s in ARCGIS_SOURCES if s.key == key), None)


def get_shapefile_source(key: str) -> Optional[ShapefileSource]:
    return next((s for s in SHAPEFILE_SOURCES if s.key == key), None)
