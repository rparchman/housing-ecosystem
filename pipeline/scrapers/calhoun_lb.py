from pipeline.scrapers.epropertyplus_base import EPPPublicScraper


class CalhounLBScraper(EPPPublicScraper):
    """
    Calhoun County Land Bank Authority. Public API confirmed live during
    this build: 155 properties (Battle Creek area).
    """
    epp_subdomain = "public-cclb"
    county_name = "calhoun"

    def __init__(self):
        super().__init__("calhoun")
