from pipeline.scrapers.epropertyplus_base import EPPPublicScraper


class WayneLBScraper(EPPPublicScraper):
    """
    Wayne County Land Bank Corporation (distinct from the Detroit Land Bank
    Authority — this holds parcels in Wayne County outside Detroit). Public
    API confirmed live during this build: 840 properties.
    """
    epp_subdomain = "public-wclb"
    county_name = "wayne"

    def __init__(self):
        super().__init__("wayne")
