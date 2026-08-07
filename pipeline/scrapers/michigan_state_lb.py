from pipeline.scrapers.epropertyplus_base import EPPPublicScraper


class MichiganStateLBScraper(EPPPublicScraper):
    """
    Michigan Land Bank Fast Track Authority — the state-level land bank
    (distinct from every county land bank), with inventory spanning many
    counties. Public API confirmed live during this build: 2,049
    properties statewide.

    county_name is left unset (None) since this source isn't scoped to one
    county — EPPPublicScraper.normalize() falls back to each record's own
    `county` field instead. The bucket key ("state_landbank") this scraper
    is registered under in statewide_lb_runner.py has no matching entry in
    counties_validated.json, so every record naturally lands in
    CountyNormalizationAgent's unmatched-but-geocoded fallback path — which
    is fine, since these records already carry real lat/long and their own
    correct county from the source data.
    """
    epp_subdomain = "public-mlb"
    county_name = None

    def __init__(self):
        super().__init__("state_landbank")
