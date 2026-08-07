"""
Normalizes a raw GeoJSON Feature — from a converted shapefile
(shapefile_to_geojson.py) or an ArcGIS FeatureServer response already in
GeoJSON form — into the shape the `parcels` table expects (see
db/migrations/0001_init_schema.sql, db/migrations/0003_parcel_zip.sql):
id, county, address, zip, zoning_code, area_sqft, assessed_value, geom.

County GIS exports don't share a column-naming convention (PARCELID vs
PIN vs PARCELNO, SITUS vs SITEADDR, etc.), so this checks a small set of
common aliases per field and also accepts an explicit `field_map` override
for a specific source — the same idea as the FIELD_MAPS used for the
scraped land bank sources in pipeline/models/county_field_maps.py.
"""
from typing import Optional


def normalize_feature(feature: dict, county: Optional[str] = None, field_map: Optional[dict] = None) -> Optional[dict]:
    """
    Returns a normalized parcel dict, or None if the feature has no usable
    parcel id (callers should skip/count these rather than failing the
    whole batch).
    """
    props = feature.get("properties") or {}
    fmap = field_map or {}

    def get(field: str, *fallback_keys: str):
        mapped = fmap.get(field)
        candidates = ([mapped] if mapped else []) + list(fallback_keys)
        for k in candidates:
            if k and k in props and props[k] not in (None, ""):
                return props[k]
        return None

    parcel_id = get("id", "PARCELID", "parcel_id", "PARCELNO", "PIN", "PARCEL_ID")
    if not parcel_id:
        return None

    # Acreage fields are in acres, not square feet — convert so area_sqft is
    # consistently in the same unit regardless of which field the source
    # county happened to populate (1 acre = 43,560 sq ft).
    area_sqft = _to_float(get("area_sqft", "AREA_SQFT", "SHAPE_AREA"))
    if area_sqft is None:
        acreage = _to_float(get("acreage", "ACREAGE", "GISACRES"))
        area_sqft = acreage * 43560 if acreage is not None else None

    return {
        "id": str(parcel_id).strip().upper(),
        "county": county or get("county", "COUNTY", "CNTY_NAME", "COUNTYNAME"),
        "address": get("address", "SITUS", "SITEADDR", "ADDRESS", "SITE_ADDR"),
        "zip": get("zip", "ZIP", "ZIPCODE", "ZIP_CODE", "POSTAL", "POSTALCODE"),
        "zoning_code": get("zoning_code", "ZONING", "ZONE_CODE", "ZONE"),
        "area_sqft": area_sqft,
        "assessed_value": _to_float(get("assessed_value", "TOTALVALUE", "ASSESSED_VALUE", "TAXABLEVALUE")),
        "geometry": feature.get("geometry"),
    }


def _to_float(value) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
