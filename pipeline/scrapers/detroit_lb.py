from pipeline.scrapers.base_scraper import BaseScraper
from pipeline.utils.arcgis import query_layer


class DetroitLBScraper(BaseScraper):
    """
    Detroit Land Bank Authority (DLBA) inventory scraper.

    Confirmed live and queried successfully during development (Aug 2026):
    the DLBA maintains a public hosted Feature Layer on Detroit's ArcGIS Open
    Data Portal ("DLBA Owned Properties"), item id
    848bc665295f4ca9b1e25068ffa88ab0, resolving to the FeatureServer URL below.
    Confirmed field names (via /FeatureServer/0?f=json): name (address),
    parcel_id, inventory_status_socrata (listing status/program), neighborhood,
    council_district, longitude, latitude. There's no price field in this
    dataset — DLBA doesn't publish list price via open data, only through the
    sales site — so `price` is always None here.
    """

    FEATURE_SERVER = (
        "https://services2.arcgis.com/qvkbeam7Wirps6zC/arcgis/rest/services/"
        "DLBA_Owned_Properties/FeatureServer"
    )
    LAYER_ID = 0

    def __init__(self):
        super().__init__("detroit")

    def fetch_raw(self):
        # Reuse the shared ArcGIS query helper rather than base_scraper's
        # get_json, since this is a FeatureServer, not a flat JSON API.
        # NOTE: the layer's maxRecordCount is 2000 per request and the DLBA
        # inventory is much larger than that — this pulls one page only.
        # Full coverage needs resultOffset-based pagination in query_layer,
        # which doesn't exist yet (out of scope for this pass).
        return query_layer(self.FEATURE_SERVER, self.LAYER_ID, where="1=1", limit=2000)

    def parse(self, raw):
        if not raw:
            return []
        return raw

    def normalize(self, parsed):
        normalized = []

        for item in parsed:
            normalized.append({
                "parcel_id": item.get("parcel_id"),
                "address": item.get("name"),
                "status": item.get("inventory_status_socrata"),
                "program": item.get("inventory_status_socrata"),
                "price": None,
                "county": "wayne",
                "source": "detroit_lb",
            })

        return normalized
