"""
County field maps.

Loads the county-specific GIS field name mappings from county_field_maps.json
(kept as JSON so it's easy to edit without touching code) and exposes them as
FIELD_MAPS, which pipeline/agents/county_normalization_agent.py imports.
"""
import json
from pathlib import Path

_MAP_PATH = Path(__file__).resolve().parent / "county_field_maps.json"

with _MAP_PATH.open(encoding="utf-8") as _f:
    FIELD_MAPS = json.load(_f)
