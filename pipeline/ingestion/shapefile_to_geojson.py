"""
Converts an Esri Shapefile (.shp/.dbf/.shx/.prj) into a GeoJSON
FeatureCollection, reprojecting to EPSG:4326 (WGS84) if the shapefile uses a
different coordinate system — common for Michigan county GIS exports, which
are frequently in State Plane or UTM Zone 16/17N.

This is meant to run as a one-time admin/CLI conversion step before calling
the /ingestion/bulk-import API endpoint (see api/routes/ingestion.py), not
inside the API service itself — that keeps the API container free of the
pyshp/pyproj dependency, which it never otherwise needs.

Uses `pyshp` (the `shapefile` package) rather than fiona/geopandas because
it's pure Python with no GDAL system dependency, which matters in
constrained deployment environments. `pyproj` is only imported if
reprojection actually turns out to be necessary.
"""
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

WGS84_SRID = 4326


def read_shapefile_as_geojson(shp_path: str, source_srid: Optional[int] = None) -> dict:
    """
    Reads a shapefile and returns a GeoJSON FeatureCollection dict with all
    geometries normalized to EPSG:4326.

    source_srid: if known, forces the source CRS instead of relying on the
    sidecar .prj file (some county GIS exports omit .prj or declare it
    incorrectly).
    """
    import shapefile  # pyshp — imported lazily; not a hard dependency of

    reader = shapefile.Reader(shp_path)
    fields = [f[0] for f in reader.fields[1:]]  # fields[0] is the deletion flag, not a real column

    srid = source_srid or _detect_srid(shp_path)
    transform = _build_transformer(srid) if srid and srid != WGS84_SRID else None

    features = []
    for shape_rec in reader.iterShapeRecords():
        geom = shape_rec.shape.__geo_interface__
        if transform is not None:
            geom = reproject_geometry(geom, transform)
        props = dict(zip(fields, shape_rec.record))
        features.append({"type": "Feature", "geometry": geom, "properties": props})

    logger.info(
        "read_shapefile_as_geojson: %d features from %s (source_srid=%s)",
        len(features), shp_path, srid,
    )
    return {"type": "FeatureCollection", "features": features}


def _detect_srid(shp_path: str) -> Optional[int]:
    prj_path = Path(shp_path).with_suffix(".prj")
    if not prj_path.exists():
        logger.warning("No .prj sidecar found for %s — assuming EPSG:4326", shp_path)
        return None
    try:
        import pyproj
    except ImportError:
        logger.warning(
            "pyproj not installed — cannot inspect .prj for %s; assuming EPSG:4326 "
            "(install pyproj if this shapefile uses a projected CRS)", shp_path,
        )
        return None

    wkt = prj_path.read_text()
    crs = pyproj.CRS.from_wkt(wkt)
    epsg = crs.to_epsg()
    if epsg is None:
        logger.warning(
            ".prj for %s has no directly resolvable EPSG code — assuming EPSG:4326", shp_path,
        )
    return epsg


def _build_transformer(source_srid: int):
    import pyproj
    return pyproj.Transformer.from_crs(f"EPSG:{source_srid}", f"EPSG:{WGS84_SRID}", always_xy=True)


def reproject_geometry(geom: dict, transform) -> dict:
    """
    Recursively reprojects every coordinate pair in a GeoJSON geometry dict
    using a pyproj-style transformer object (anything exposing
    `.transform(x, y) -> (x, y)`). Handles Point/LineString/Polygon/Multi*
    geometries since GeoJSON coordinate arrays nest uniformly by depth.
    """
    def reproject_coords(coords):
        if isinstance(coords[0], (int, float)):
            x, y = coords[0], coords[1]
            new_x, new_y = transform.transform(x, y)
            return [new_x, new_y, *coords[2:]]
        return [reproject_coords(c) for c in coords]

    return {**geom, "coordinates": reproject_coords(geom["coordinates"])}
