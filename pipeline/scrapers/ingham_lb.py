from pipeline.scrapers.epropertyplus_base import EPPPublicScraper


class InghamLBScraper(EPPPublicScraper):
    """
    Ingham County Land Bank (Lansing area). Public API confirmed live
    during this build: 464 properties.
    """
    epp_subdomain = "public-lans"
    county_name = "ingham"

    def __init__(self):
        super().__init__("ingham")
