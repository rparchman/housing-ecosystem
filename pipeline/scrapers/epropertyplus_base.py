"""
Shared base for land bank sources running on ePropertyPlus (EPP), a SaaS
platform used by several Michigan land banks (STR, "ePropertyPlus was
designed for land banks by land banks"). Each EPP client gets a subdomain
of the form https://public-<slug>.epropertyplus.com and exposes a public,
unauthenticated JSON API at:

    /landmgmtpub/remote/public/property/getPublishedProperties

Confirmed live during this build for:
    - Wayne County Land Bank      (public-wclb)  — 840 properties
    - Ingham County Land Bank     (public-lans)  — 464 properties
    - Kalamazoo County Land Bank  (public-kzoo)  — 218 properties
    - Saginaw County Land Bank    (public-sclb)  — 736 properties
    - Michigan State Land Bank    (public-mlb)   — 2,049 properties (statewide)
    - Calhoun County Land Bank    (public-cclb)  — 155 properties

Genesee, Monroe, and Washtenaw land banks do not appear to run on EPP (no
public-*.epropertyplus.com subdomain found for them) — those scrapers are
unaffected by this base class. Same is true for Oakland, Muskegon (both
run their own ArcGIS-based property viewers), Jackson, Berrien, Eaton,
Lenawee, and Bay counties (no public EPP subdomain found for any of them
as of this build).
"""
import json
import urllib.parse
from typing import Optional

from pipeline.scrapers.base_scraper import BaseScraper


class EPPPublicScraper(BaseScraper):
    """
    Subclasses must set `epp_subdomain` (the "public-<slug>" part of the
    host) and `county_name` (lowercase, e.g. "wayne"). For multi-county
    sources like the state land bank, leave `county_name` as None — each
    record's own `county` field is used instead.
    """
    epp_subdomain: str = ""
    county_name: Optional[str] = None
    page_size = 1000

    def __init__(self, bucket_name: str):
        super().__init__(bucket_name)
        if not self.epp_subdomain:
            raise ValueError(f"{type(self).__name__} must set epp_subdomain")
        self.base_url = f"https://{self.epp_subdomain}.epropertyplus.com"
        self.api_url = f"{self.base_url}/landmgmtpub/remote/public/property/getPublishedProperties"

    def fetch_raw(self):
        """
        Paginates until every record is collected. The API's `size` field
        is the total matching record count (independent of the requested
        `limit`); `rows` is just the current page.
        """
        all_rows = []
        page = 1

        while True:
            data = self.get_json(self.api_url, params={"page": page, "limit": self.page_size})
            if not data or not data.get("success"):
                break

            rows = data.get("rows") or []
            all_rows.extend(rows)

            total = data.get("size", len(all_rows))
            if len(all_rows) >= total or not rows:
                break
            page += 1

        return all_rows

    def parse(self, raw):
        # fetch_raw already returns a flat list of property dicts.
        return raw or []

    def resolve_photo_url(self, item: dict) -> Optional[str]:
        """
        `publicThumbImgUrl` is the field EPP intends for public display —
        either a path relative to this client's own subdomain, or already
        an absolute URL (commonly an S3-hosted "photo not available"
        placeholder). `thumbImgUrl` is usually an admin-only viewer path,
        so it's only used as a fallback when it's already absolute (i.e.
        genuinely public, not admin-gated).
        """
        public_thumb = item.get("publicThumbImgUrl")
        if public_thumb:
            return public_thumb if public_thumb.startswith("http") else f"{self.base_url}{public_thumb}"

        thumb = item.get("thumbImgUrl")
        if thumb and thumb.startswith("http"):
            return thumb

        return None

    def resolve_status(self, item: dict) -> str:
        """
        EPP deployments vary in how they report availability: some use an
        explicit available: "Y"/"N" field (Wayne), others use a free-text
        currentStatus like "Acquired" (Kalamazoo, Saginaw, the state land
        bank) with no separate Y/N flag. Since these are all pulled from
        the *published* properties endpoint, "available" is a reasonable
        default when neither field gives a clearer signal.
        """
        available = item.get("available")
        if available == "Y":
            return "available"
        if available == "N":
            return "unavailable"

        current_status = item.get("currentStatus")
        if current_status:
            return current_status.strip().lower()

        return "available"

    def listing_url_for(self, parcel_number: Optional[str]) -> str:
        """
        Deep-links into this land bank's own quick-search, pre-filled with
        the parcel number, instead of just the generic property-list
        homepage — so clicking through lands on (ideally exactly) this one
        property instead of dropping the visitor on an unfiltered list of
        hundreds of properties they'd have to re-search themselves.

        This is ePropertyPlus's own quick-search URL shape — confirmed via
        a real, live example from another EPP customer (Columbus/Franklin
        County Land Bank, Ohio) running the same platform, which encodes a
        `searchInfo` query param searching parcelNumber/propertyAddress1/
        city together. Since parcel numbers are effectively unique, using
        it as the sole search term should surface just this one property.

        Caveat: these sites are client-rendered (Angular) SPAs, so this
        couldn't be end-to-end verified by fetching the URL directly (no
        JS execution available) — spot check a handful of generated links
        in a real browser after deploying.
        """
        if not parcel_number:
            return f"{self.base_url}/landmgmtpub/app/base/propertySearch"

        search_info = {
            "criteria": {
                "criterias": [
                    {
                        "name": "parcelNumber",
                        "subCriterias": [
                            {"name": "parcelNumber", "value": parcel_number, "operator": "LIKE"},
                            {"name": "propertyAddress1", "value": parcel_number, "operator": "LIKE"},
                            {"name": "city", "value": parcel_number, "operator": "LIKE"},
                        ],
                    }
                ]
            }
        }
        query = urllib.parse.quote(json.dumps(search_info, separators=(",", ":")))
        return f"{self.base_url}/landmgmtpub/app/base/propertySearch?searchInfo={query}"

    def normalize(self, parsed):
        normalized = []

        for item in parsed:
            county = self.county_name or (item.get("county") or "").strip().lower()
            if not county:
                continue

            normalized.append({
                "parcel_id": item.get("parcelNumber"),
                "address": item.get("propertyAddress1"),
                "city": item.get("city"),
                "zip": item.get("postalCode"),
                "latitude": item.get("latitude"),
                "longitude": item.get("longitude"),
                "status": self.resolve_status(item),
                "program": item.get("propertyClass"),
                "price": item.get("askingPrice"),
                "photo_url": self.resolve_photo_url(item),
                # Deep link to this specific parcel's search result on the
                # land bank's own site (see listing_url_for) — used instead
                # of embedding their photo directly, since we don't have
                # confirmed permission to hotlink/rehost their images.
                "listing_url": self.listing_url_for(item.get("parcelNumber")),
                "county": county.title(),
                "source": f"{self.county}_lb",
            })

        return normalized
