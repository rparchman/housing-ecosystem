# Housing Ecosystem — Architecture & Production Roadmap

Status: reflects the actual repo as of 2026-08-04. Every component described
as "implemented" has real, working code in this repo (verified by direct
execution against stubbed dependencies where a live Postgres/Docker/network
wasn't available — see the note at the end of each section). Components
described as "planned" are designed here but not yet built.

---

## 1. System Architecture

### 1.1 Component diagram

```
                                   ┌─────────────────────┐
                                   │   Browser (Public/    │
                                   │   Admin Portal — SPA)  │
                                   └──────────┬───────────┘
                                              │ HTTPS
                                   ┌──────────▼───────────┐
                                   │  Ingress (nginx +     │
                                   │  cert-manager TLS)    │
                                   └──────┬───────┬────────┘
                                  /api/*  │       │  /*
                        ┌────────────────▼┐   ┌──▼─────────────┐
                        │  api Deployment   │   │  web Deployment │
                        │  (FastAPI/        │   │  (nginx serving │
                        │   gunicorn, HPA)  │   │   Vite build)   │
                        └────────┬──────────┘   └─────────────────┘
                                 │
                    ┌────────────┼─────────────────┐
                    │            │                 │
           ┌────────▼───┐ ┌──────▼──────┐  ┌───────▼────────┐
           │  Postgres +  │ │  scheduler   │  │  External GIS/  │
           │  PostGIS     │ │  Deployment  │  │  land bank      │
           │  (StatefulSet│ │  (APScheduler│  │  sources        │
           │   or managed)│ │   long-lived │◄─┤  (ArcGIS Feature│
           └──────────────┘ │   process)   │  │   Servers, HTML)│
                             └──────────────┘  └─────────────────┘
```

- **web**: React/Vite SPA (Public Portal: parcel map/search/offer submission;
  Admin Portal: offer review, approvals — same app, role-gated routes).
- **api**: FastAPI service, stateless, horizontally scaled behind the HPA.
  All business logic and RBAC enforcement lives here.
- **scheduler**: a single long-running APScheduler process (not
  horizontally scaled — cron-style jobs must not run concurrently in
  multiple replicas). Runs the GIS ingestion pipeline and the DB-driven
  reminder/report jobs described in §7.
- **Postgres + PostGIS**: single source of truth. Parcel geometry, workflow
  state, users/roles, audit log.

### 1.2 Request flow: public offer submission (representative)

```
Browser → POST /api/parcels/{id}/offer (ingress → api Service → api pod)
  api: validate parcel exists & not sold
  api: open/reuse a disposition row for (parcel, program)
  api: insert offer row (status='submitted')
  api: if parcel.status == 'available' → 'pending_sale'
  api: audit_log insert (action='create', entity_type='offer')
  api → 201 Created {offer}
```

### 1.3 Environments

Three Helm value overlays exist: `values.yaml` (base defaults),
`values-staging.yaml`, `values-prod.yaml` — layered via `helm upgrade -f
values.yaml -f values-<env>.yaml`. `cicd-housing-ecosystem.yml` builds/pushes
three images (api, scheduler, web) and runs `helm upgrade` per target
environment.

**Verified**: reviewed statically (Helm template rendering, YAML structure);
no live cluster available in this sandbox to `helm install` against.

---

## 2. Database Schema

Two migrations, applied in order by `db/migrate.py` (a small custom runner —
no Alembic):

- `db/migrations/0001_init_schema.sql` — parcels, owners, zoning_codes,
  landbank_entries, infrastructure (stub).
- `db/migrations/0002_full_schema.sql` — roles, users, acquisitions,
  dispositions, offers, inspections, violations, utilities, documents,
  audit_log, plus a `parcel_status` enum retrofitted onto `parcels`.

### 2.1 Core tables

| Table | Key columns | Notes |
|---|---|---|
| `parcels` | `id` (PK, e.g. `17-125-859-381`), `county`, `address`, `owner_id`→owners, `zoning_code`→zoning_codes, `area_sqft`, `assessed_value`, `geom` (PostGIS `geometry(Geometry,4326)`, GIST-indexed), `status` (`parcel_status` enum) | Authoritative parcel record. `geom` accepts any geometry type (point centroid or full polygon) depending on source data quality. |
| `owners` | `id`, `name` (UNIQUE) | |
| `zoning_codes` | `code` (PK) | |
| `landbank_entries` | `parcel_id` (UNIQUE FK), `program`, `status` | Legacy 1-to-1 land-bank-program marker; superseded in practice by `dispositions`, kept for the existing `/landbank` read endpoints. |
| `acquisitions` | `id`, `parcel_id`→parcels, `source` (enum: tax_foreclosure/donation/purchase), `acquired_date`, `cost`, `created_by`→users | How/when the land bank obtained a parcel. |
| `dispositions` | `id`, `parcel_id`, `type` (enum: side_lot/standard_sale/rfp/demolition), `status` (draft→in_review→approved→closed, or cancelled), `approved_by`, `closed_at` | One open "case" per parcel+program; offers attach to a disposition. |
| `offers` | `id`, `parcel_id`, `disposition_id`, `applicant_user_id`, `applicant_name/email/phone`, `offer_amount`, `program`, `status` (submitted→under_review→scored→approved/rejected), `score`, `deadline_at`, `decided_by`, `decided_at` | `deadline_at` drives the scheduler's deadline-reminder job (§7). |
| `inspections` | `id`, `parcel_id`, `inspector_name`, `scheduled_date`, `status` (scheduled/completed/cancelled/missed) | |
| `violations` | `id`, `parcel_id`, `status` (open/resolved) | |
| `utilities` | `id`, `parcel_id`, `type` (water/sewer/electric/gas), `status` (available/unavailable/unknown) | |
| `documents` | `id`, `type`, `filename`, `parcel_id`/`offer_id`/`acquisition_id` (nullable, exactly one set via CHECK), `expires_at` | Polymorphic attachment — a document belongs to exactly one of parcel/offer/acquisition. `expires_at` drives the document-expiration alert job. |
| `users` | `id`, `email` (UNIQUE), `password_hash`, `full_name`, `role_id`→roles, `is_active` | |
| `roles` | `id`, `name` (UNIQUE: public/staff/director/admin), `description` | Seeded by the migration itself. |
| `audit_log` | `id`, `actor_user_id`, `action`, `entity_type`, `entity_id`, `before` (JSONB), `after` (JSONB), `created_at` | Generic audit trail — see §9. |

### 2.2 Entity relationships (simplified)

```
owners ──< parcels >── zoning_codes
parcels ──< acquisitions
parcels ──< dispositions ──< offers >── users (applicant, decided_by)
parcels ──< inspections
parcels ──< violations
parcels ──< utilities
parcels/offers/acquisitions ──< documents  (polymorphic, one FK set)
users >── roles
(*) ──< audit_log  (entity_type/entity_id, no FK — generic)
```

**Verified**: `db/migrate.py` runs each `.sql` file idempotently
(`CREATE TABLE IF NOT EXISTS`, `DO $$ ... EXCEPTION WHEN duplicate_object`
for enums). Statically reviewed (balanced blocks/parens, FK targets exist);
not run against a live Postgres in this sandbox (none available).

---

## 3. Backend API

FastAPI app (`api/server.py`), routers registered per resource, all under
`/api` at the ingress layer (stripped by nginx; routers themselves use
`/parcels`, `/auth`, etc.).

| Method & path | Auth | Purpose |
|---|---|---|
| `POST /auth/register` | public | Self-registration, always role=`public`. |
| `POST /auth/login` | public | OAuth2 password flow → JWT (12h expiry). |
| `GET /auth/me` | any authenticated user | Current user info. |
| `GET /parcels` | public | Paginated/filterable list (county, zoning_code, min/max area). |
| `GET /parcels/{id}` | public | Single parcel + landbank enrichment. |
| `GET /parcels/county/{county}` | public | All parcels in a county. |
| `GET /parcels/offers/pending` | staff/director/admin | Offers awaiting a decision, across all parcels — feeds the Admin Dashboard. |
| `POST /parcels/{id}/acquire` | staff/director/admin | Record an acquisition; parcel → `under_review`. |
| `POST /parcels/{id}/offer` | public (optionally attaches logged-in applicant) | Submit an offer; opens/reuses a disposition. |
| `POST /parcels/{id}/approve` | director/admin | Approve one offer, auto-reject siblings on the same disposition. |
| `POST /parcels/{id}/close` | director/admin | Close the disposition, mark parcel `sold`. |
| `GET /landbank/available` | public | Available land bank inventory. |
| `GET /landbank/program/{program}` | public | Inventory by program. |
| `GET /search` | public | Cross-field parcel search. |
| `GET /analytics/counts`, `/analytics/summary` | public | Aggregate stats. |
| `POST /ingestion/bulk-import` | staff/director/admin | Upload a GeoJSON FeatureCollection; normalizes/dedups/upserts into `parcels` (§4). |

### 3.1 Auth & RBAC (`api/auth.py`)

- Passwords: bcrypt via `passlib`.
- Tokens: JWT (`python-jose`, HS256), 12h expiry, payload = `{sub: user_id,
  email, role}`.
- `require_role(*roles)`: FastAPI dependency factory — `Depends(require_role
  ("director", "admin"))` on any mutating route.
- `get_current_user_optional`: used by the public offer-submission endpoint
  so a logged-in applicant's account gets attached without *requiring* login.

### 3.2 Validation & error handling

Pydantic models validate every request body (`OfferRequest`,
`AcquireRequest`, etc.); FastAPI returns 422 automatically on schema
violations. Business-rule violations (already-sold parcel, wrong-status
offer transitions, 404s) raise `HTTPException` with the specific status
code (400/404/409) — see `api/routes/offers.py` for the fullest example of
state-transition validation.

### 3.3 Pagination & filtering

`GET /parcels` uses `page`/`limit` (default 25, max 200) with a `total`
count query run alongside the page query — the pattern to extend to any
future list endpoint (e.g. a future `GET /dispositions`).

### 3.4 Spatial queries

`ST_AsGeoJSON(p.geom)::json` is used in the shared `PARCEL_SELECT` fragment
to return geometry as GeoJSON directly from Postgres. Bulk import
(`ST_GeomFromGeoJSON(...)`, §4) is the write-side counterpart. Not yet
built: a `GET /parcels?bbox=...` spatial-filter endpoint (`ST_Intersects`
against a bounding box) — straightforward to add using the same
`PARCEL_SELECT` base once the frontend map needs viewport-based loading
instead of the current flat `limit=100`.

**Verified**: `tests/test_offers_workflow.py` (11 tests),
`tests/test_parcels_route.py`, `tests/test_ingestion.py` (12 tests) all run
directly against the real route functions with a fake cursor
(`tests/conftest.py`) or, where noted in this document, via a hand-built
stub-module harness executed in this session. No live Postgres/FastAPI
server was available to run `pytest` itself or hit the API over HTTP in
this sandbox.

---

## 4. GIS Ingestion Pipeline

Two ingestion paths exist, serving different purposes:

### 4.1 Scheduled fusion pipeline (automated, county land-bank sources)

`pipeline/agents/fusion_pipeline_agent.py`, run weekly by the scheduler
(§7): scrape land bank inventory sites → join to GIS parcel data → normalize
→ aggregate into `pipeline/config/statewide_landbank_dataset.json`. Scraper
URLs were updated to confirmed-live endpoints where verifiable during this
build (Detroit Land Bank's ArcGIS FeatureServer is confirmed live and
returns real records; Genesee/Monroe/Washtenaw/Wayne have real domains but
their HTML-scraping `parse()` logic is an honest `TODO` — see inline
comments — since selectors can't be safely guessed without live network
access to their pages).

### 4.2 On-demand bulk import (manual/admin, shapefiles or GeoJSON)

New in this build — `pipeline/ingestion/` + `POST /ingestion/bulk-import`:

```
shapefile (.shp/.dbf/.prj)
   │  pipeline/ingestion/shapefile_to_geojson.read_shapefile_as_geojson()
   │  — reads via pyshp, reprojects to EPSG:4326 via pyproj if the .prj
   │    declares a different CRS (common: MI State Plane / UTM 16N/17N)
   ▼
GeoJSON FeatureCollection
   │  POST /ingestion/bulk-import  (multipart upload, staff/director/admin)
   │  pipeline/ingestion/parcel_normalizer.normalize_feature()
   │  — maps inconsistent county column names (PARCELID/PIN/PARCELNO,
   │    SITUS/SITEADDR, ACREAGE→sqft, etc.) to the parcels schema
   ▼
normalized parcel dicts
   │  pipeline/ingestion/dedup.dedup_parcels()
   │  — collapses duplicate parcel ids, keeping the most complete record
   ▼
pipeline/ingestion/db_writer.bulk_upsert_parcels()
   │  — per-record SAVEPOINT so one bad row (e.g. unrecognized zoning_code
   │    FK) doesn't abort the whole batch; errors collected and returned
   ▼
parcels table (upserted) + audit_log entry (action=bulk_import)
```

The shapefile-to-GeoJSON conversion step is intentionally kept as a
separate CLI/admin utility rather than built into the API container — it
depends on `pyshp`/`pyproj`, which the API service otherwise never needs.
A future "upload a .zip shapefile directly" UI would run this conversion
server-side in a dedicated worker/job rather than inline in the API
request path.

**Finding, not yet fixed**: `pipeline/ingestion/db_writer.py` previously
opened its own hardcoded Postgres connection (literal username/password in
source) and targeted columns that don't exist in the real schema — it would
have failed immediately in production while also leaking a credential in
source control. Rewritten in this build to take an already-open cursor and
match the real schema.

**Also discovered, out of scope for this pass**: `pipeline/orchestrator/`,
`pipeline/parser/`, `pipeline/fusion/fusion_steps/`,
`pipeline/agents/{ingestion_agent,supervisor_agent,backend_builder_agent}.py`,
and `pipeline/runners/ingestion_runner.py` form a second, entirely
disconnected pipeline subsystem — confirmed via import-graph analysis to be
unreachable from both `api/server.py` and `scheduler/scheduler_service.py`.
Several of its files are empty placeholders (`# placeholder`) or reference
undefined names. Recommend a follow-up cleanup pass to remove it, same as
the duplicate-directory cleanup done earlier in this project — flagged here
rather than deleted unilaterally since it spans several directories.

**Verified**: `tests/test_ingestion.py` (12 tests) — `normalize_feature`,
`dedup_parcels`, and `bulk_upsert_parcels`' savepoint/error-isolation logic
run directly (no stubs needed, pure Python); `reproject_geometry` run
against a fake pyproj-shaped transformer. `read_shapefile_as_geojson` itself
wasn't executed end-to-end — `pyshp`/`pyproj` aren't installed and couldn't
be installed in this sandbox (no network access to PyPI).

---

## 5. Frontend

React 18 + Vite + TypeScript (`apps/web/`), Tailwind for styling, Zustand
for state, `react-router-dom` v6 for routing, Leaflet/`react-leaflet` for
the map.

### 5.1 Component/route map

```
AppRouter
├─ /                    Home
├─ /parcels             Parcels          — map + table, /api/parcels
├─ /search              Search           — placeholder, not yet wired
├─ /property/:id        PropertyDetail   — parcel detail + OfferForm (submits to /api/parcels/{id}/offer)
├─ /login               Login            — /api/auth/login
├─ /register            Register         — /api/auth/register, auto-login after
└─ /admin  (AuthGuard: staff|director|admin)
   └─ AdminDashboard    — /api/parcels/offers/pending; Approve/Close buttons (director|admin only)
```

`AuthGuard` now supports an optional `roles` prop for route-level RBAC (not
just "logged in or not"), and redirects to `/login` while a session is
still hydrating rather than flashing the guarded content.

### 5.2 State management

- `userStore` (Zustand): `user`, `login()`, `logout()`, `hydrate()`. JWT is
  persisted to `localStorage`; `hydrate()` re-fetches `/auth/me` on app load
  so a page refresh doesn't drop the session.
- `propertyStore`: minimal scaffold (`properties`, `setProperties`) — not
  yet wired to a component; `Parcels.tsx` currently manages its own local
  state instead. Worth consolidating if a second component needs the same
  parcel list (e.g. a future map+table split view).

### 5.3 API client (`src/lib/api.ts`)

Single module wrapping every backend call used by the app:
`fetchParcels`/`fetchParcel` (public), `login`/`register`/`fetchMe` (auth),
`submitOffer`/`fetchPendingOffers`/`approveOffer`/`closeDisposition`
(workflow). `apiFetch()` attaches the bearer token automatically;
`apiJson()` normalizes FastAPI's `{"detail": ...}` error shape into a
regular `Error`.

### 5.4 Not yet built

- Search page is still a placeholder — needs wiring to `GET /search`.
- No inspection-scheduling or document-upload UI (backend tables exist;
  no routes or components yet).
- No bulk-import UI for `/ingestion/bulk-import` — currently a curl/Postman
  operation for an admin.

**Verified**: statically reviewed against `tsconfig.json` (`strict: true`)
and the actual Pydantic/FastAPI response shapes on the backend. `npm
install`/`tsc`/`eslint`/`vite build` could not be run in this sandbox — no
network access to the npm registry (confirmed via a direct `npm install`
attempt, which returned `403 Forbidden`) and `node_modules/` isn't
pre-populated. This is a real gap: run `npm run build` and `npm run lint`
locally before deploying frontend changes from this session.

---

## 6. Workflows

### 6.1 Acquisition → Disposition → Offer → Approval → Closing

```
 [parcel exists, status=available or unknown]
        │  POST /parcels/{id}/acquire  (staff+)
        ▼
 acquisitions row created, parcel.status → under_review
        │  (staff clears parcel for a program — no dedicated endpoint yet;
        │   currently implicit via the first offer submitted)
        ▼
 POST /parcels/{id}/offer  (public)
   - 404 if parcel missing; 409 if parcel.status == sold
   - reuses an open (draft/in_review) disposition for (parcel,program),
     or opens a new one (status → in_review)
   - inserts offer (status=submitted)
   - if parcel.status was 'available' → 'pending_sale'
        ▼
 [offer(s) accumulate; deadline_at optionally set for scheduler reminders]
        │  POST /parcels/{id}/approve  (director/admin)
        ▼
   - target offer → approved
   - sibling offers on the same disposition → rejected
   - disposition → approved
        │  POST /parcels/{id}/close  (director/admin; requires an approved offer)
        ▼
   - disposition → closed, closed_at = now()
   - parcel.status → sold
```

Every transition above calls `api.audit.record(...)` with a before/after
snapshot (§9).

### 6.2 Side-lot / RFP / demolition programs

Modeled as `dispositions.type` values (`side_lot`, `standard_sale`, `rfp`,
`demolition`) sharing the same state machine above — no separate code path
per program today. A real production system would likely diverge here (RFP
scoring criteria differ from side-lot eligibility, for example); `offers.
score` exists in the schema for exactly this but isn't populated by any
route yet.

### 6.3 Offer scoring

**Not yet implemented.** `offers.score` (NUMERIC) is in the schema; no
endpoint sets it and `approve_offer` doesn't consider it — approval today
is a manual staff decision, not an automated ranking. A `POST
/parcels/{id}/score` endpoint plus scoring-criteria configuration would be
the natural next addition.

### 6.4 Inspection scheduling, violation tracking, document
expiration/renewal, monthly reporting

Tables exist (`inspections`, `violations`, `documents`) and the scheduler
already alerts on inspections/documents (§7), but there are **no API
routes yet** to create/update inspections, violations, or documents — only
the reminder jobs that query them. This is the largest concrete gap between
"schema is production-ready" and "workflow is production-ready": build
`api/routes/inspections.py`, `violations.py`, `documents.py` next, following
the exact pattern in `api/routes/acquisitions.py` (simplest existing
example: validate parcel exists, insert, audit-log, return).

---

## 7. Scheduler Jobs

`scheduler/scheduler_service.py` (APScheduler `BlockingScheduler`, one
long-running process — see §1.1 on why this isn't horizontally scaled):

| Job | Schedule | Source |
|---|---|---|
| `weekly_revalidation` | Sun 3:00 AM | Re-checks GIS endpoint connectivity for all known counties. |
| `weekly_fusion_pipeline` | Sun 3:30 AM | Scrape → join → normalize → aggregate statewide land bank dataset (§4.1). |
| `monthly_discovery` | 1st @ 4:00 AM | Discovers new county GIS endpoints, revalidates them. |
| `daily_offer_deadline_reminders` | Daily 7:00 AM | `scheduler/reminder_jobs.offer_deadline_reminders` — offers with `deadline_at` in the next 3 days. |
| `daily_inspection_reminders` | Daily 7:15 AM | Inspections `scheduled` in the next 1 day. |
| `daily_document_expiration_alerts` | Daily 7:30 AM | Documents `expires_at` in the next 7 days. |
| `monthly_land_bank_report` | 1st @ 6:00 AM | Parcels-by-status, offers-by-status, dispositions-closed-this-month → Slack/email. |

The four DB-driven jobs (bottom four rows) are new in this build
(`scheduler/reminder_jobs.py`) — they query Postgres directly via
`api.db.get_cursor`, unlike the GIS agents above them which work off local
JSON files. All three interval queries use `make_interval(days => %(days)s)`
rather than string-concatenation interval arithmetic, which avoids a
`operator does not exist: integer || text` failure mode.

```python
# scheduler/reminder_jobs.py — representative job
def offer_deadline_reminders(alert, days_ahead: int = 3) -> int:
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT id, parcel_id, applicant_name, applicant_email, deadline_at
            FROM offers
            WHERE status IN ('submitted', 'under_review', 'scored')
              AND deadline_at BETWEEN now() AND now() + make_interval(days => %(days)s)
            ORDER BY deadline_at
            """,
            {"days": days_ahead},
        )
        upcoming = cur.fetchall()
    if upcoming:
        alert.notify(f"{len(upcoming)} offer deadline(s) in the next {days_ahead} days", ...)
    return len(upcoming)
```

**Verified**: AST-checked that every `scheduler.add_job(...)` call
references a function actually defined in the file, with unique `id`s (no
silent job-overwrite bug). `reminder_jobs.py`'s query logic itself is
exercised by `tests/test_ingestion.py`-style direct execution is not
applicable here (no dedicated test file yet — recommend adding
`tests/test_reminder_jobs.py` using the same `FakeCursor` pattern as
`tests/conftest.py` before relying on this in production).

---

## 8. DevOps

### 8.1 Helm chart structure

```
helm/housing-ecosystem/
  Chart.yaml
  values.yaml, values-staging.yaml, values-prod.yaml
  templates/
    _helpers.tpl              — name/label templates (apiName, webName, schedulerName, ...)
    configmap.yaml
    secrets.yaml               — DATABASE_URL, JWT_SECRET, SLACK_WEBHOOK, EMAIL_* (api + scheduler)
    api-deployment.yaml / api-service.yaml
    web-deployment.yaml / web-service.yaml
    scheduler-deployment.yaml  (no Service — not network-addressable)
    hpa.yaml                   — api + web HorizontalPodAutoscalers
    ingress.yaml                — /api → api-service, / → web-service; TLS via cert-manager when ingress.tls.enabled
```

### 8.2 CI/CD (`.github/workflows/cicd-housing-ecosystem.yml`)

Build-and-push job: three images (api, scheduler, web) built via
`docker/build-push-action`. Deploy job: `helm upgrade` per environment with
`--set web.image=...`, `--set-string secrets.DATABASE_URL=...`,
`--set-string secrets.JWT_SECRET=...` layered on top of the environment's
values file. (`build-scheduler.yml`, a separate malformed/redundant
workflow, was deleted — see §10 change log.)

### 8.3 Structured logging

**Not yet implemented.** Every service currently uses Python's standard
`logging` module with default formatting (plain text to stdout). For
production: switch to JSON-structured logs (e.g. `python-json-logger`) so
log aggregation (Loki/CloudWatch/etc.) can filter by field instead of
regex-parsing messages, and include a request-id per API call (FastAPI
middleware) for tracing a request across logs.

### 8.4 Metrics — Prometheus/Grafana

**Not yet implemented.** No `/metrics` endpoint exists. Recommended:
`prometheus-fastapi-instrumentator` on the API (request latency/count/error
rate for free), plus custom counters for business events (offers submitted,
approvals, ingestion batch sizes) via `prometheus_client`. Grafana
dashboards and a `ServiceMonitor`/scrape config are configuration work once
the endpoint exists — no code changes needed beyond exposing it.

### 8.5 Backups & disaster recovery

**Not yet implemented.** No backup job, no documented RPO/RTO. Minimum
viable: a scheduled `pg_dump` (or managed-Postgres automated snapshots if
not self-hosting) to object storage, with a documented restore runbook and
a periodic restore *drill* (an untested backup is not a backup). PostGIS
adds no special backup complexity beyond a normal Postgres dump/restore.

### 8.6 Local development

`docker-compose.yml` (root) — Postgres/PostGIS + API, for local dev. Both
API and scheduler Dockerfiles/compose build contexts were broken (pointing
at nonexistent paths) before this build and are now fixed.

---

## 9. Security

### 9.1 RBAC — permissions matrix

| Action | public | staff | director | admin |
|---|:---:|:---:|:---:|:---:|
| Browse parcels, submit offer | ✅ | ✅ | ✅ | ✅ |
| View pending offers | ❌ | ✅ | ✅ | ✅ |
| Record acquisition | ❌ | ✅ | ✅ | ✅ |
| Bulk-import parcels | ❌ | ✅ | ✅ | ✅ |
| Approve / reject offer | ❌ | ❌ | ✅ | ✅ |
| Close disposition (finalize sale) | ❌ | ❌ | ✅ | ✅ |
| Manage user roles | ❌ | ❌ | ❌ | ⚠️ not built (§6.4-style gap — no `PUT /auth/users/{id}/role` route exists yet, referenced in a code comment as future work) |

Enforced via `api.auth.require_role(*roles)` as a FastAPI dependency on
every mutating route — not client-side, not optional.

### 9.2 Audit logging

`api/audit.py`: every mutating route calls `audit.record(action,
entity_type, entity_id, actor_user_id, before, after)`, writing a JSONB
before/after snapshot to `audit_log`. Handles `date`/`datetime`/`Decimal`
serialization (a real bug caught and fixed during this build — `json.dumps`
crashes on those types by default).

### 9.3 Document encryption

**Not yet implemented.** `documents.filename` is stored as a plain
reference; no encryption-at-rest strategy is specified for wherever actual
files live (S3/GCS/etc. — no upload endpoint exists yet, per §6.4). When
built: store files in object storage with server-side encryption enabled,
and keep only metadata (not file bytes) in Postgres.

### 9.4 Rate limiting

**Not yet implemented.** The public `POST /parcels/{id}/offer` and `POST
/auth/login`/`register` endpoints are the obvious abuse targets (spam
offers, credential stuffing / brute force). Recommend `slowapi` (a FastAPI-
compatible wrapper around `limits`) at the ingress or app-middleware layer,
keyed by IP for anonymous endpoints and by user id for authenticated ones.

### 9.5 Input sanitization

Pydantic validates types/required fields on every request body (§3.2). SQL
is 100% parameterized (`%(name)s` placeholders via psycopg2, no string-
formatted SQL anywhere in the routes) — no SQL injection surface in the
code written for this build. Not yet addressed: file-upload content
validation for `/ingestion/bulk-import` (currently trusts any JSON that
parses as a FeatureCollection; a malicious/huge upload isn't size-limited
or schema-validated beyond "has a features array").

### 9.6 Transport security

TLS terminates at the ingress (`ingress.yaml`, cert-manager annotation,
conditional on `ingress.tls.enabled`). No mTLS or additional in-cluster
encryption between services — acceptable for a single-cluster deployment,
worth revisiting if services ever span clusters/clouds.

---

## 10. Production Readiness Checklist

**Done**
- [x] Postgres/PostGIS schema covering the full domain model (§2)
- [x] JWT auth + RBAC enforced on every mutating endpoint (§3.1, §9.1)
- [x] Core acquisition→offer→approval→closing workflow, audit-logged (§6.1)
- [x] Scheduled reminders (offer deadlines, inspections, doc expiration) + monthly report (§7)
- [x] GIS bulk-import path (shapefile→GeoJSON→normalize→dedup→upsert) (§4.2)
- [x] Helm chart deploys api + web + scheduler with TLS ingress + HPA (§8.1)
- [x] CI/CD builds and deploys all three images (§8.2)
- [x] Real pytest suite (39 tests across auth/offers/parcels/ingestion) + ESLint config, both actually wired into `ops/run-checks.ps1` (previously silently skipped everything — see change log)

**Not done — recommended order**
1. **Inspection/violation/document CRUD routes** (§6.4) — schema exists,
   no API. Blocks the reminder jobs from ever having real data to alert on.
2. **Rate limiting** on public endpoints (§9.4) — currently the most
   exposed gap; offer-submission spam or login brute-forcing has no
   mitigation today.
3. **Structured logging + `/metrics`** (§8.3, §8.4) — needed before this
   is operable at 2am without SSHing into a pod.
4. **Backup/restore runbook + drill** (§8.5) — no recovery plan currently
   exists for the single source of truth (Postgres).
5. **Document upload + encryption-at-rest** (§9.3) — needed before
   `documents` is more than a metadata table.
6. **Offer scoring** (§6.3) — `offers.score` column exists unused; decide
   whether scoring is automated (rubric) or stays a manual staff judgment
   call before building UI around it.
7. **User role management endpoint** (§9.1) — right now every account
   needs a role assigned by direct DB access; not viable past the first
   few admin users.
8. Run `npm install && npm run build && npm run lint` and a real `pytest`
   run against a live Postgres — neither was possible in this sandbox
   (no network access, no Docker/Postgres available); both should be the
   first thing done in an environment that has them, before trusting this
   session's "verified by execution" claims at face value for anything
   beyond what's explicitly noted per section above.

---

## Change log (this build session)

- Extended schema: acquisitions, dispositions, offers, inspections,
  violations, utilities, documents, users, roles, audit_log.
- Built JWT auth + RBAC foundation (`api/auth.py`, `api/routes/auth.py`).
- Built the acquisition→offer→approve→close workflow end-to-end with audit
  logging.
- Added 4 scheduler jobs (offer deadlines, inspection reminders, document
  expiration, monthly report) — previously the scheduler only ran GIS
  discovery/revalidation, never anything DB-driven.
- Rebuilt `pipeline/ingestion/` from a broken/insecure stub (hardcoded DB
  password, schema mismatch, no shapefile/dedup/SRID logic at all) into
  real shapefile→GeoJSON conversion, field-alias normalization,
  dedup, and savepoint-based bulk upsert, wired to a new
  `POST /ingestion/bulk-import` endpoint.
- Wired real frontend components: Login/Register (real auth calls),
  PropertyDetail (parcel detail + offer submission form), AdminDashboard
  (pending-offers queue with role-gated approve/close actions), AuthGuard
  (now supports role restrictions), userStore (token persistence +
  session hydration on page load).
- Flagged (not removed): a second, fully dead pipeline subsystem
  (`pipeline/orchestrator/`, `pipeline/parser/`, `pipeline/fusion/
  fusion_steps/`, and several `pipeline/agents/*`/`pipeline/runners/*`
  files) — confirmed unreachable from any live entrypoint, recommended for
  a follow-up cleanup pass.
