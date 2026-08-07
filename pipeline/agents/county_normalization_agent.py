"""
Unified County Data Model Agent
Normalizes parcel fields across counties into a single statewide schema.
"""

import json
from pathlib import Path
from pipeline.models.unified_parcel_model import UnifiedParcelModel
from pipeline.models.county_field_maps import FIELD_MAPS


class CountyNormalizationAgent:
    def __init__(
        self,
        parcel_join_path=Path("pipeline/config/landbank_parcel_join.json"),
        output_path=Path("pipeline/config/unified_county_data.json"),
    ):
        self.parcel_join_path = parcel_join_path
        self.output_path = output_path

    def load(self):
        self.data = json.loads(self.parcel_join_path.read_text())

    def normalize(self):
        unified = {}

        for county, records in self.data["joined"].items():
            unified.setdefault(county, [])

            field_map = FIELD_MAPS.get(county, {})

            for record in records:
                parcel = record["parcel"]
                unified_record = UnifiedParcelModel.normalize(parcel, field_map)
                unified_record["landbank"] = record
                unified[county].append(unified_record)

        # ParcelJoinAgent puts a record in "unmatched" whenever there's no
        # GIS parcel to join against — either the match failed, or (as with
        # Wayne, which isn't in counties_validated.json yet) the county has
        # no GIS endpoint configured at all. Previously these were dropped
        # here entirely and never reached the seeded dataset, even when the
        # land bank source itself already supplies coordinates (e.g.
        # ePropertyPlus-based sources return latitude/longitude directly —
        # see pipeline/scrapers/wayne_lb.py). This fallback keeps those
        # records instead of silently losing real inventory.
        for county, records in self.data.get("unmatched", {}).items():
            unified.setdefault(county, [])
            for record in records:
                lat, lon = record.get("latitude"), record.get("longitude")
                if lat is None or lon is None:
                    continue
                unified[county].append(UnifiedParcelModel.from_landbank_only(record, lat, lon))

        return unified

    def save(self, unified):
        self.output_path.write_text(json.dumps(unified, indent=2), encoding="utf-8")

    def run(self):
        self.load()
        unified = self.normalize()
        self.save(unified)
        return unified
