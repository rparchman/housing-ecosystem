"""
Map tile regeneration for the County Update Automation Agent.

Scoping note, stated plainly rather than silently: this generates
per-tile GeoJSON (server-side spatial filtering via PostGIS, standard
slippy-map z/x/y tile math), NOT compiled binary vector tiles (.mbtiles
via tippecanoe). Two reasons, both verified before writing this rather
than assumed:

1. No tile pipeline exists anywhere in this repo today (confirmed by a
   repo-wide grep for tile/mbtiles/tippecanoe/vector tile — zero hits
   besides this file and incidental unrelated matches).
2. The frontend doesn't consume tiles at all — apps/web/src/pages/Parcels.tsx
   renders parcels as clustered Leaflet Markers from a plain JSON list
   (fetchParcels), against a third-party raster basemap. Producing real
   .mbtiles would require *also* rewriting the frontend to a vector-tile
   renderer (maplibre-gl or similar) to consume them — a separate, larger
   frontend change, not something to fake here as a side effect of a
   backend agent.

What this DOES give you, for real: a `/tiles/{z}/{x}/{y}.geojson`
endpoint (wired up in county_agent/main.py) that returns only the parcels
whose geometry intersects that tile's bounding box, computed with a real
PostGIS ST_Intersects/ST_MakeEnvelope query — which is a legitimate,
commonly-used intermediate step (many map libraries, including
react-leaflet, can consume per-tile GeoJSON directly) and a natural
stepping stone to full vector tiles later, without over-claiming
compiled-binary tiles that don't exist.
"""
import logging
import math
from typing import Optional

from api.db import get_cursor

logger = logging.getLogger(__name__)

# In-memory cache: {(z, x, y, county): geojson_dict}. Process-local by
# design — this agent typically runs as a single replica triggered by a
# CronJob (see helm/housing-ecosystem/templates/county-agent-cronjob.yaml),
# not a long-lived multi-replica web service, so a shared cache
# (Redis/etc.) would be new infrastructure for a cache that gets rebuilt
# on every scheduled run anyway. Documented here rather than assumed, in
# case this agent's deployment model changes later.
_tile_cache: dict[tuple, dict] = {}


def invalidate_cache(county: Optional[str] = None) -> None:
    """
    Called by the orchestrator after any write. If `county` is given,
    only that county's cached tiles are dropped; otherwise the whole
    cache is cleared (used after a run that touched multiple sources).
    """
    if county is None:
        _tile_cache.clear()
        return
    for key in [k for k in _tile_cache if k[3] == county]:
        del _tile_cache[key]


def deg2num(lat_deg: float, lon_deg: float, zoom: int) -> tuple[int, int]:
    """Standard slippy-map (OSM/Leaflet) lat/lon -> tile x/y at a given zoom."""
    lat_rad = math.radians(lat_deg)
    n = 2.0 ** zoom
    x = int((lon_deg + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return x, y


def num2deg(x: int, y: int, zoom: int) -> tuple[float, float]:
    """Inverse of deg2num — returns the (lat, lon) of the tile's NW corner."""
    n = 2.0 ** zoom
    lon_deg = x / n * 360.0 - 180.0
    lat_rad = math.atan(math.sinh(math.pi * (1 - 2 * y / n)))
    lat_deg = math.degrees(lat_rad)
    return lat_deg, lon_deg


def tile_bounds(x: int, y: int, zoom: int) -> tuple[float, float, float, float]:
    """(min_lon, min_lat, max_lon, max_lat) bounding box for tile (x, y, zoom)."""
    north_lat, west_lon = num2deg(x, y, zoom)
    south_lat, east_lon = num2deg(x + 1, y + 1, zoom)
    return west_lon, south_lat, east_lon, north_lat


def generate_tile(z: int, x: int, y: int, county: Optional[str] = None) -> dict:
    """
    Returns a GeoJSON FeatureCollection of every parcel whose geometry
    intersects tile (z, x, y), optionally scoped to one county. Cached
    per (z, x, y, county) until invalidate_cache() is called.
    """
    cache_key = (z, x, y, county)
    if cache_key in _tile_cache:
        return _tile_cache[cache_key]

    min_lon, min_lat, max_lon, max_lat = tile_bounds(x, y, z)

    where = ["geom IS NOT NULL", "ST_Intersects(geom, ST_MakeEnvelope(%(min_lon)s, %(min_lat)s, %(max_lon)s, %(max_lat)s, 4326))"]
    params = {"min_lon": min_lon, "min_lat": min_lat, "max_lon": max_lon, "max_lat": max_lat}
    if county:
        where.append("lower(county) = lower(%(county)s)")
        params["county"] = county

    sql = f"""
        SELECT id, county, address, zip, zoning_code, area_sqft, assessed_value,
               ST_AsGeoJSON(geom) AS geometry_json
        FROM parcels
        WHERE {' AND '.join(where)}
    """

    with get_cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()

    import json as _json
    features = [
        {
            "type": "Feature",
            "id": row["id"],
            "geometry": _json.loads(row["geometry_json"]),
            "properties": {
                "county": row["county"],
                "address": row["address"],
                "zip": row["zip"],
                "zoning_code": row["zoning_code"],
                "area_sqft": row["area_sqft"],
                "assessed_value": row["assessed_value"],
            },
        }
        for row in rows
    ]

    geojson = {"type": "FeatureCollection", "features": features}
    _tile_cache[cache_key] = geojson
    logger.info("generate_tile: z=%d x=%d y=%d county=%s -> %d features", z, x, y, county, len(features))
    return geojson
