import logging

from pipeline.scrapers.base_scraper import BaseScraper

logger = logging.getLogger(__name__)


class GeneseeLBScraper(BaseScraper):
    """
    Genesee County Land Bank inventory scraper.

    The original `api_url` (thelandbank.org/api/properties) was a guess and
    doesn't exist — confirmed via search that thelandbank.org is a classic
    server-rendered ASP site (find_properties.asp, property_search.asp), not
    a JSON API. Pointed at the real search page instead; parsing is not
    implemented (needs a human to inspect the actual HTML/ASP response and
    write real selectors — see TODO in parse()).
    """

    def __init__(self):
        super().__init__("genesee")

        self.listing_url = "https://www.thelandbank.org/find_properties.asp"

    def fetch_raw(self):
        return self.get(self.listing_url)

    def parse(self, raw):
        if not raw:
            return []

        html = raw.text  # noqa: F841 — reserved for the HTML parsing below

        # TODO: not implemented. thelandbank.org has no JSON API; this needs
        # real HTML/ASP parsing (BeautifulSoup) against the live page, which
        # requires an environment with network access to verify selectors.
        logger.warning(
            "[genesee] parse() is not implemented — fetched %d bytes of HTML "
            "but returning 0 records. See TODO in pipeline/scrapers/genesee_lb.py.",
            len(html) if html else 0,
        )
        return []

    def normalize(self, parsed):
        normalized = []

        for item in parsed:
            normalized.append({
                "parcel_id": item.get("sidwell"),
                "address": item.get("address"),
                "status": item.get("status"),
                "program": item.get("program"),
                "price": item.get("price"),
                "county": "genesee",
                "source": "genesee_lb",
            })

        return normalized
