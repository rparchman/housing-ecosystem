import logging

from pipeline.scrapers.base_scraper import BaseScraper

logger = logging.getLogger(__name__)


class WashtenawLBScraper(BaseScraper):
    def __init__(self):
        super().__init__("washtenaw")

        # washtenawlandbank.org does not appear to be real. Confirmed via
        # search: Washtenaw County's land bank authority has a complicated
        # history (dissolved by county commissioners in 2010, later
        # reinstated) — confirm it's currently active before relying on this.
        # The county's own redirect for it is used here.
        self.listing_url = "https://www.washtenaw.org/urls/landbank"

    def fetch_raw(self):
        return self.get(self.listing_url)

    def parse(self, raw):
        if not raw:
            return []

        text = raw.text

        # TODO: not implemented. This scraper fetches the page successfully but
        # has no CSV/HTML parsing logic, so it always returns zero records. Needs
        # a human (or an environment with real network access to the live site)
        # to inspect washtenawlandbank.org/listings and write the actual parsing
        # logic — guessing it blind would silently produce wrong data instead of
        # an honest empty result.
        logger.warning(
            "[washtenaw] parse() is not implemented — fetched %d bytes but "
            "returning 0 records. See TODO in pipeline/scrapers/washtenaw_lb.py.",
            len(text) if text else 0,
        )
        parsed = []

        return parsed

    def normalize(self, parsed):
        normalized = []

        for item in parsed:
            normalized.append({
                "parcel_id": item.get("parcel_id"),
                "address": item.get("address"),
                "status": item.get("status"),
                "program": item.get("program"),
                "price": item.get("price"),
                "county": "washtenaw",
                "source": "washtenaw_lb",
            })

        return normalized
