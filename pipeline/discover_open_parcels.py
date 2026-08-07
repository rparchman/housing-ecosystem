"""
Discover legally-usable open parcel / land-bank sources for Michigan.

WHY THIS EXISTS
---------------
pipeline/config/counties.json has 82 county entries and every single
gis_url is empty, so the discovery half of the pipeline has never had
anything to discover. The 3,989 parcels currently in the database came
from the Wayne shapefile and the land bank scrapers, not from here.

WHAT "LEGALLY COMPLIANT" MEANS HERE
-----------------------------------
Three separate things get confused, so this script keeps them apart:

1. PUBLIC RECORD. Michigan assessment and parcel records are public
   records under the Michigan FOIA (MCL 15.231 et seq.). That governs
   your right to REQUEST them from the county. It does not, by itself,
   grant you the right to redistribute a county's GIS layer.

2. PUBLICATION. An ArcGIS item with access == "public" has been
   deliberately published for anonymous access by its owner. That is
   strong evidence of intent to share, and it is what this script
   filters on first.

3. LICENCE. Publication is not a licence. Several Michigan counties
   (Kent and Barry among them) put a click-through data agreement in
   front of downloads, and some prohibit redistribution or commercial
   use outright. An empty licenseInfo field means UNKNOWN, not
   permissive - so this script classifies those as needs_review and
   REFUSES to auto-enable them.

The output is therefore a triage list, not an ingestion queue. A human
records the licence per county before anything is switched on. That
ordering is the entire point: a land bank adopting this tool inherits
whatever redistribution posture you set up now, and "we scraped it
because the endpoint answered" is not a position any county counsel
will sign off on.

USAGE
    python pipeline/discover_open_parcels.py                 # probe + report
    python pipeline/discover_open_parcels.py --commit        # write counties.json
    python pipeline/discover_open_parcels.py --known-only    # skip AGO search
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import requests

REPO_ROOT = Path(__file__).resolve().parent.parent
COUNTIES_JSON = REPO_ROOT / "pipeline" / "config" / "counties.json"
REPORT_JSON = REPO_ROOT / "pipeline" / "config" / "open_source_candidates.json"

AGO_SEARCH = "https://www.arcgis.com/sharing/rest/search"
AGO_ITEM = "https://www.arcgis.com/sharing/rest/content/items/{item_id}"
TIMEOUT = 30
USER_AGENT = "housing-ecosystem-source-discovery/1.0 (public open-data probe)"

# Endpoints already probed and confirmed responding with a real feature
# count. Kept as a seed set so the script is useful even if the ArcGIS
# search API changes shape - and so there is a regression check that the
# sources we depend on are still alive.
#
# licence is deliberately "unknown" where the publisher recorded none.
# Do not upgrade these to "open" without reading the portal's terms page
# and putting the URL in licence_url.
KNOWN_SOURCES = {
    "ottawa": {
        "name": "Ottawa County",
        "gis_url": "https://gis.miottawa.org/arcgis/rest/services/HostedServices/ParcelsPublic/FeatureServer",
        "layer_id": 0,
        "kind": "parcels",
        "verified_count": 118189,
        "licence": "unknown",
        "licence_url": "https://www.miottawa.org/gis/",
        "notes": "Layer literally named ParcelsPublic; county-hosted ArcGIS Server.",
    },
    "wayne_dlba": {
        "name": "Detroit Land Bank Authority (Wayne County, City of Detroit)",
        "gis_url": "https://services2.arcgis.com/qvkbeam7Wirps6zC/arcgis/rest/services/DLBA_Owned_Properties/FeatureServer",
        "layer_id": 0,
        "kind": "landbank_inventory",
        "verified_count": 58231,
        "licence": "unknown",
        "licence_url": "https://data.detroitmi.gov/",
        "notes": (
            "Marked public_authoritative on Detroit's open data portal. "
            "This is land bank INVENTORY (owned properties), not a county "
            "parcel fabric - it is the single largest free source relevant "
            "to this app and it is 14x the entire current database."
        ),
    },
    "lenawee": {
        "name": "Lenawee County",
        "gis_url": "https://services6.arcgis.com/mjEvhc9AE3ceAXtG/arcgis/rest/services/Lenawee_Parcels_Public/FeatureServer",
        "layer_id": None,  # layer 0 returned "Invalid URL" - enumerate before use
        "kind": "parcels",
        "verified_count": None,
        "licence": "unknown",
        "licence_url": "",
        "notes": "Published public, but layer 0 rejected a query - probe layer ids.",
    },
}

# Terms that indicate a real restriction rather than boilerplate. Matching
# any of these forces needs_review even when a licence string exists.
RESTRICTIVE_MARKERS = (
    "not for resale",
    "no redistribution",
    "may not be redistributed",
    "internal use only",
    "license agreement",
    "licence agreement",
    "non-commercial",
    "noncommercial",
    "all rights reserved",
    "written permission",
    "subscription",
)

PERMISSIVE_MARKERS = (
    "public domain",
    "creative commons",
    "cc0",
    "cc-by",
    "cc by",
    "open data commons",
    "odbl",
    "no restrictions",
    "freely available",
)


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT})
    return s


def classify_licence(item: dict) -> tuple[str, str]:
    """
    Returns (classification, evidence).

    Deliberately pessimistic. Anything unrecognised is 'unknown', which
    downstream means needs_review, which means a human reads the portal
    terms before ingestion. Guessing permissively here is the one failure
    mode with legal consequences.
    """
    if item.get("access") != "public":
        return "not_public", f"access={item.get('access')!r}"

    blob = " ".join(
        str(item.get(field) or "")
        for field in ("licenseInfo", "accessInformation", "description", "snippet")
    ).lower()

    for marker in RESTRICTIVE_MARKERS:
        if marker in blob:
            return "restricted", f"matched {marker!r}"
    for marker in PERMISSIVE_MARKERS:
        if marker in blob:
            return "permissive", f"matched {marker!r}"
    if not (item.get("licenseInfo") or "").strip():
        return "unknown", "publisher recorded no licenseInfo"
    return "unknown", "licence text present but unrecognised"


def probe_layer(session: requests.Session, service_url: str, layer_id: Optional[int]) -> dict:
    """Feature count and field list for one layer, or the error that stopped us."""
    result: dict = {"service_url": service_url, "layer_id": layer_id}

    if layer_id is None:
        try:
            meta = session.get(f"{service_url}?f=json", timeout=TIMEOUT).json()
            layers = meta.get("layers") or []
            if not layers:
                result["error"] = "service exposes no layers"
                return result
            layer_id = layers[0]["id"]
            result["layer_id"] = layer_id
            result["available_layers"] = [(l.get("id"), l.get("name")) for l in layers]
        except Exception as exc:
            result["error"] = f"service metadata failed: {exc}"
            return result

    base = f"{service_url}/{layer_id}"
    try:
        count = session.get(
            f"{base}/query",
            params={"where": "1=1", "returnCountOnly": "true", "f": "json"},
            timeout=TIMEOUT,
        ).json()
        if "error" in count:
            result["error"] = f"count query rejected: {count['error'].get('message')}"
            return result
        result["feature_count"] = count.get("count")

        info = session.get(f"{base}?f=json", timeout=TIMEOUT).json()
        result["layer_name"] = info.get("name")
        result["fields"] = [f["name"] for f in (info.get("fields") or [])][:40]
        result["max_record_count"] = info.get("maxRecordCount")
        # Without pagination support a large layer cannot be fully retrieved.
        result["supports_pagination"] = bool(
            info.get("advancedQueryCapabilities", {}).get("supportsPagination")
        )
    except Exception as exc:
        result["error"] = str(exc)
    return result


def search_ago(session: requests.Session, query: str, num: int = 50) -> list[dict]:
    """One page of ArcGIS Online public search results."""
    try:
        resp = session.get(
            AGO_SEARCH,
            params={
                "q": query,
                "f": "json",
                "num": num,
                "sortField": "numViews",
                "sortOrder": "desc",
            },
            timeout=TIMEOUT,
        )
        return resp.json().get("results", []) or []
    except Exception as exc:
        print(f"  ! search failed for {query!r}: {exc}", file=sys.stderr)
        return []


SEARCH_QUERIES = [
    'parcels Michigan county type:"Feature Service"',
    'parcel boundaries Michigan type:"Feature Service"',
    '"land bank" Michigan type:"Feature Service"',
    'tax parcels Michigan type:"Feature Service"',
    'Michigan county assessor parcels type:"Feature Service"',
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", action="store_true",
                        help="write confirmed sources into counties.json")
    parser.add_argument("--known-only", action="store_true",
                        help="skip the ArcGIS Online search, probe KNOWN_SOURCES only")
    args = parser.parse_args()

    session = _session()
    candidates: dict[str, dict] = {}

    print("=== probing known-good sources ===")
    for key, src in KNOWN_SOURCES.items():
        probe = probe_layer(session, src["gis_url"], src["layer_id"])
        status = probe.get("error") or f"{probe.get('feature_count'):,} features"
        print(f"  {src['name']:<52} {status}")
        candidates[key] = {**src, "probe": probe, "source": "known"}

    if not args.known_only:
        print("\n=== searching ArcGIS Online for public Michigan parcel layers ===")
        seen: set[str] = set()
        for query in SEARCH_QUERIES:
            for item in search_ago(session, query):
                url = item.get("url") or ""
                if not url or "rest/services" in url is False or url in seen:
                    continue
                if "rest/services" not in url:
                    continue
                seen.add(url)
                title = (item.get("title") or "").strip()
                classification, evidence = classify_licence(item)
                if classification == "not_public":
                    continue
                candidates[f"ago::{item['id']}"] = {
                    "name": title,
                    "gis_url": url,
                    "layer_id": None,
                    "kind": "unclassified",
                    "licence": classification,
                    "licence_evidence": evidence,
                    "licence_url": "",
                    "owner": item.get("owner"),
                    "attribution": item.get("accessInformation"),
                    "num_views": item.get("numViews"),
                    "source": "arcgis_online_search",
                }
        print(f"  {len(seen)} distinct public service URLs found")

    usable = [c for c in candidates.values()
              if c.get("licence") == "permissive" and not c.get("probe", {}).get("error")]
    review = [c for c in candidates.values() if c.get("licence") in ("unknown", "restricted")]

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "counts": {
            "candidates": len(candidates),
            "auto_usable": len(usable),
            "needs_human_licence_review": len(review),
        },
        "candidates": candidates,
    }
    REPORT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"\ncandidates                    : {len(candidates)}")
    print(f"licence permissive (auto-ok)  : {len(usable)}")
    print(f"needs human licence review    : {len(review)}")
    print(f"\nreport written to {REPORT_JSON.relative_to(REPO_ROOT)}")

    if not args.commit:
        print("\nDry run. Nothing written to counties.json. Re-run with --commit")
        print("AFTER recording a licence for each county you intend to ingest.")
        return 0

    counties = json.loads(COUNTIES_JSON.read_text(encoding="utf-8-sig"))
    written = 0
    for key, cand in candidates.items():
        if key not in counties:
            continue  # only fill slots that already exist; never invent counties
        if cand.get("licence") != "permissive":
            continue  # the whole guard: unknown licence is not ingested
        probe = cand.get("probe", {})
        if probe.get("error"):
            continue
        counties[key].update({
            "gis_url": cand["gis_url"],
            "layer_id": probe.get("layer_id", cand.get("layer_id")),
            "notes": f"licence={cand['licence']}; {cand.get('notes', '')}".strip(),
        })
        written += 1

    COUNTIES_JSON.write_text(json.dumps(counties, indent=2), encoding="utf-8")
    print(f"\ncounties.json updated: {written} county entries filled.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
