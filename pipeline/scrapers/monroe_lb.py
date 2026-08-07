import logging

from pipeline.scrapers.base_scraper import BaseScraper

logger = logging.getLogger(__name__)


class MonroeLBScraper(BaseScraper):
    def __init__(self):
        super().__init__("monroe")

        # monroecountylandbank.com does not appear to be Monroe County's real
        # domain. Confirmed via search: the Monroe County Land Bank Authority
        # is administered through the county's own site.
        self.listing_url = "https://www.co.monroe.mi.us/626/Land-Bank-Authority"

    def fetch_raw(self):
        return self.get(self.listing_url)

    def parse(self, raw):
        if not raw:
            return []

        html = raw.text  # noqa: F841 — reserved for the BeautifulSoup parsing below

        # TODO: not implemented. This scraper fetches the page successfully but
        # has no HTML parsing logic, so it always returns zero records. Needs a
        # human (or an environment with real network access to the live site)
        # to inspect monroecountylandbank.com/properties and write the actual
        # BeautifulSoup selectors — guessing them without seeing the real page
        # would silently produce wrong data instead of an honest empty result.
        logger.warning(
            "[monroe] parse() is not implemented — fetched %d bytes of HTML but "
            "returning 0 records. See TODO in pipeline/scrapers/monroe_lb.py.",
            len(html) if html else 0,
        )
        parsed = []

        # Example structure once implemented:
        # parsed.append({
        #     "parcel_id": "...",
        #     "address": "...",
        #     "status": "...",
        #     "program": "...",
        #     "price": "...",
        # })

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
                "county": "monroe",
                "source": "monroe_lb",
            })

        return normalized
