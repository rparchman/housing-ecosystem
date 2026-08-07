# pipeline/utils/arcgis.py
import requests
from typing import Optional, List, Dict, Any

DEFAULT_TIMEOUT = 10

def validate_service(url: str) -> bool:
    try:
        resp = requests.get(url.rstrip('/') + '?f=json', timeout=DEFAULT_TIMEOUT)
        if resp.status_code != 200:
            return False
        data = resp.json()
        return any(k in data for k in ("layers", "services", "currentVersion", "type"))
    except Exception:
        return False

def validate_layer(url: str, layer_id: int) -> Optional[Dict[str, Any]]:
    try:
        layer_url = f"{url.rstrip('/')}/{layer_id}?f=json"
        resp = requests.get(layer_url, timeout=DEFAULT_TIMEOUT)
        if resp.status_code != 200:
            return None
        data = resp.json()
        if isinstance(data, dict) and ("fields" in data or "geometryType" in data):
            return data
        return None
    except Exception:
        return None

def sample_features(url: str, layer_id: int, limit: int = 5) -> Optional[List[Dict[str, Any]]]:
    try:
        query_url = f"{url.rstrip('/')}/{layer_id}/query"
        params = {"where":"1=1","outFields":"*","f":"json","resultRecordCount":limit,"orderByFields":"OBJECTID ASC","returnGeometry":False}
        resp = requests.get(query_url, params=params, timeout=DEFAULT_TIMEOUT)
        if resp.status_code != 200:
            return []
        data = resp.json()
        return data.get("features", [])
    except Exception:
        return []


def query_layer(url: str, layer_id: int, where: str, limit: int = 50, out_fields: str = "*") -> List[Dict[str, Any]]:
    """
    Runs a WHERE-clause query against an ArcGIS FeatureServer/MapServer layer.

    Used by pipeline/joiners/* to match land bank listings to GIS parcel records.
    Returns a list of flattened attribute dicts (geometry omitted — callers only
    need attribute fields for matching).
    """
    try:
        query_url = f"{url.rstrip('/')}/{layer_id}/query"
        params = {
            "where": where,
            "outFields": out_fields,
            "f": "json",
            "resultRecordCount": limit,
            "returnGeometry": False,
        }
        resp = requests.get(query_url, params=params, timeout=DEFAULT_TIMEOUT)
        if resp.status_code != 200:
            return []
        data = resp.json()
        features = data.get("features", [])
        return [f["attributes"] for f in features if isinstance(f, dict) and "attributes" in f]
    except Exception:
        return []
