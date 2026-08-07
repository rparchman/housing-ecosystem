# Data sources and licensing

Every parcel or land-bank record in this system comes from somewhere, and a
county adopting this tool inherits whatever redistribution posture we set up
now. This file is the record of what we ingest, from where, and under what
terms. Nothing gets ingested without a row here.

Last verified: 2026-08-07

---

## The three things people conflate

**Public record ≠ open licence ≠ published endpoint.** They are separate,
and only the first is automatic:

1. **Public record.** Michigan assessment and parcel records are public
   records under the Michigan FOIA (MCL 15.231 et seq.). That governs your
   right to *request* records from a county. It does not grant a right to
   redistribute that county's GIS layer as a dataset.
2. **Published endpoint.** An ArcGIS item with `access: public` was
   deliberately published for anonymous access. Strong evidence of intent to
   share. Still not a licence.
3. **Licence.** Several Michigan counties put a click-through data agreement
   in front of downloads; some prohibit redistribution or commercial use.
   An empty `licenseInfo` field means **unknown**, not permissive.

`pipeline/discover_open_parcels.py` enforces this: unknown licence →
`needs_review` → **not** written into `counties.json`, even with `--commit`.

---

## Current state

`pipeline/config/counties.json` contains 82 county entries and **every
`gis_url` is empty**. The discovery half of the pipeline has never had
anything to discover. The 3,989 parcels in the database today came from the
Wayne shapefile and the land bank scrapers.

Live database coverage, verified 2026-08-07:

| | |
|---|---|
| Counties with at least one parcel | 58 |
| Counties with real polygon geometry | 1 (Wayne) |
| Counties with 1–3 parcels only | ~27 |

"Statewide" is defensible as a data *model* claim. As a data claim it is
currently one county deep and 57 counties wide, and the map shows that the
moment anyone zooms into Keweenaw.

---

## Verified sources

Confirmed responding with real feature counts on 2026-08-07.

### Detroit Land Bank Authority — land bank inventory

| | |
|---|---|
| Endpoint | `https://services2.arcgis.com/qvkbeam7Wirps6zC/arcgis/rest/services/DLBA_Owned_Properties/FeatureServer/0` |
| Records | **58,231** |
| Publisher | `OpenDataAdmin_detroitmi`, marked `public_authoritative` |
| Portal | https://data.detroitmi.gov/ |
| Licence | **Not stated** (`licenseInfo` is null) → needs review |
| Fields | Address, Parcel Number, DLBA Inventory Status, Neighborhood, Council District |

The single highest-value free source for this application. It is **14x the
entire current database** and it is exactly the right shape — land bank
*inventory*, not a generic parcel fabric, so it feeds the disposition
workflow rather than just the map.

### Ottawa County — parcel boundaries

| | |
|---|---|
| Endpoint | `https://gis.miottawa.org/arcgis/rest/services/HostedServices/ParcelsPublic/FeatureServer/0` |
| Records | **118,189** |
| Portal | https://www.miottawa.org/gis/ |
| Licence | **Not stated** → needs review |

County-hosted, layer named `ParcelsPublic`. Would give a second county with
real polygon geometry.

### Lenawee County — parcel boundaries

| | |
|---|---|
| Endpoint | `https://services6.arcgis.com/mjEvhc9AE3ceAXtG/arcgis/rest/services/Lenawee_Parcels_Public/FeatureServer` |
| Records | unknown — layer 0 returned `Invalid URL`; enumerate layer ids first |
| Licence | **Not stated** → needs review |

---

## Ruled out

**Michigan statewide parcel layer (MGF / DTMB).** The state does maintain a
statewide parcel layer in the Michigan Geographic Framework, but per DTMB it
is **for internal use only and is not published to the Open Data Portal**.
Parcels are maintained by individual counties. There is no free statewide
download; do not plan around one.

**Regrid (formerly Loveland).** Commercial. Statewide Michigan parcels are
available for purchase. Not free, and their terms restrict redistribution —
which is disqualifying for a tool we hand to counties.

---

## Counties known to gate downloads behind an agreement

Flagged so nobody scrapes them casually. Both publish parcels but attach a
data agreement, so they need a signed/accepted licence before ingestion:

- **Kent County** — https://www.kentcountymi-accesskent.opendata.arcgis.com/
- **Barry County** — https://opendata.barrycounty.org/

Other portals confirmed to exist and worth probing (licence unreviewed):
Washtenaw (`data-washtenaw.opendata.arcgis.com`), Macomb
(`macomb-county-open-data-portal-mcmap.hub.arcgis.com`).

---

## Before ingesting anything

1. Run `python pipeline/discover_open_parcels.py` (dry run). It writes
   `pipeline/config/open_source_candidates.json`.
2. For each county you actually want, open its portal terms page and record
   the licence and URL in this file.
3. Only then set `licence: permissive` and run with `--commit`.
4. Preserve attribution. ArcGIS `accessInformation` is the publisher's
   requested credit line; several counties require it. The public portal
   should display source and retrieval date per county.

**Attribution and provenance are cheap now and expensive to retrofit.** Once
a county's data is mixed into the database without a recorded source, you
cannot answer "where did this come from and may we publish it" without
re-deriving it.
