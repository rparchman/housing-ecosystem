from pipeline.scrapers.epropertyplus_base import EPPPublicScraper


class SaginawLBScraper(EPPPublicScraper):
    """
    Saginaw County Land Bank. Public API confirmed live during this
    build: 736 properties.
    """
    epp_subdomain = "public-sclb"
    county_name = "saginaw"

    def __init__(self):
        super().__init__("saginaw")
