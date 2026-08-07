from pipeline.scrapers.epropertyplus_base import EPPPublicScraper


class KalamazooLBScraper(EPPPublicScraper):
    """
    Kalamazoo County Land Bank. Public API confirmed live during this
    build: 218 properties.
    """
    epp_subdomain = "public-kzoo"
    county_name = "kalamazoo"

    def __init__(self):
        super().__init__("kalamazoo")
