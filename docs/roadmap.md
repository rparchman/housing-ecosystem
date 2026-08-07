# Housing Ecosystem — Production Readiness Gap Analysis & Roadmap

Compares the full Land Bank production spec against what's actually in this repo today. Status legend: **Done** (built and wired up), **Partial** (something exists but is incomplete, stubbed, or disconnected), **Missing** (nothing exists).

## Where things stand right now

A working slice, not a working system: FastAPI backend on Postgres/PostGIS with 4 read-only-ish resource routers (`parcels`, `landbank`, `search`, `analytics`), a React SPA where exactly one page (`/parcels`) actually does anything, an APScheduler service that runs two GIS scraping jobs, and a CI/CD pipeline that builds and deploys the API + scheduler via Helm. There are 60 synthetic parcel records for local dev. There is no authentication, no document handling, no acquisition/disposition/offer workflow, and no admin or public portal beyond the parcel map. Everything below section 1.1–1.2 (basic inventory) is closer to a prototype than a product; everything from 1.3 onward (disposition workflows, portals, compliance) hasn't been started.

## 1. Core Functional Requirements

| Area | Status | Notes |
|---|---|---|
| 1.1 Parcel acquisition & inventory | **Partial** | Parcels can be listed/filtered/queried. No import-from-GIS pipeline that produces usable data (see §4), no acquisition source/date/cost/legal-doc tracking, no status enum beyond the ad hoc `landbank.status` field (`available`/`pending`/`sold` — not the 7-state list the spec wants). |
| 1.2 Parcel management (detail page, docs, ownership history, environmental flags, violations, utilities, notes, relationships) | **Missing** | `/parcels` page shows a map + table only. No detail page, no photo/document attachment, no ownership history, no violations/utilities/environmental data model at all. |
| 1.3 Disposition workflows (side-lot, standard sale, RFP, offers, approval chain, closing) | **Missing** | No `offers`, `acquisitions`, or `dispositions` concept exists in the DB or API. |
| 1.4 Public portal (map, filters, detail, offer/application submission, doc upload, email) | **Partial** | Map + filtered list exist. Everything else (offer submission, doc upload, notifications, application status) is missing. |
| 1.5 Staff/admin portal (dashboard, queues, bulk edit, import, reporting, user mgmt, RBAC) | **Missing** | `AdminDashboard.tsx` is a placeholder `<div>`. No backend support for any of this either. |

## 2. Backend Requirements

**2.1 Database.** Current schema: `owners`, `zoning_codes`, `parcels` (with `geom` inline, not a separate `parcel_geometry` table), `landbank_entries`, and an unused `infrastructure` stub. **Missing entirely:** `acquisitions`, `dispositions`, `offers`, `inspections`, `violations`, `utilities`, `documents`, `users`, `roles`, `audit_log`. GIST index on `geom` and B-tree indexes on `county`/`zoning_code`/`owner_id` exist; no index on a dedicated `parcel_id` (it's the primary key, which is already indexed) or on the tables that don't exist yet.

**2.2 API endpoints.** Have: `GET /parcels`, `GET /parcels/:id`, `GET /parcels/county/:county`, `GET /landbank/available`, `GET /landbank/program/:program`, `GET /search`, `GET /analytics/*`. **Missing:** `POST/PUT/DELETE /parcels`, `GET /parcels/nearby` (no proximity/spatial query beyond exact county match despite having PostGIS), all four workflow endpoints (`acquire`/`offer`/`approve`/`close`), both document endpoints, and all auth endpoints.

**2.3 Business logic.** **Missing entirely** — no acquisition validation, offer scoring, side-lot eligibility rules, status transition rules, notifications, or compliance checks anywhere in the codebase.

**2.4 Scheduler.** APScheduler is wired up in `scheduler/scheduler_service.py` and deployed via Helm/CI. Currently runs exactly 2 of the ~5 jobs the spec wants (weekly GIS revalidation, monthly GIS discovery — both from `pipeline/agents/`). **Missing:** expiring-document alerts, offer deadline reminders, inspection reminders, monthly reporting job — all depend on tables (`documents`, `offers`, `inspections`) that don't exist yet.

## 3. Frontend Requirements

**3.1 Public portal.** Map (Leaflet) + list exist on `/parcels`. Parcel detail view, offer submission form, document upload, login, and application status tracking are all either missing or placeholder stubs (`Login.tsx`, `Register.tsx`, `PropertyDetail.tsx` render nothing functional).

**3.2 Staff/admin portal.** **Missing entirely.** `AdminDashboard.tsx` exists as a route behind `AuthGuard`, but `AuthGuard` only checks client-side Zustand state with no real login flow behind it — there's no backend auth to gate against.

**3.3 UI/UX.** Tailwind is configured and used for basic styling. No accessibility work, no toast/notification system, no consistent loading-state or error-handling pattern beyond what's on `/parcels` (a plain "Loading..." string and a red error line).

## 4. Data Ingestion & ETL Requirements

This is the biggest hidden gap. `pipeline/agents/` has real-looking scraper/discovery/normalization agents (GIS discovery, county normalization, parcel join, statewide aggregation), and they're what the deployed scheduler actually runs — but the data they've produced so far is empty: `data/listings.db` has 260,006 rows with every field (address, price, status) null, and `pipeline/config/statewide_landbank_dataset.json` was a literal placeholder until this session, when it was replaced with 60 synthetic records for local dev only.

A separate, more complete scraping toolkit (`tools/`, ~30 scripts using Playwright/Selenium against county ArcGIS/MapServer endpoints) existed but was deleted in the last cleanup pass as unreferenced by the live scheduler — worth knowing if you want to mine it for scraping techniques before it's gone from history (it's still recoverable from git history if needed).

**4.1 Import tools** — no shapefile→GeoJSON converter or bulk import UI exists today; the closest thing was in the now-removed `tools/`.
**4.2 Data cleaning** — `pipeline/agents/county_normalization_agent.py` and `pipeline/joiners/` (address/fuzzy/parcel matchers, also removed with the nested duplicate cleanup — check git history if these had substance beyond placeholders) suggest intent here, but nothing currently produces normalized, non-null output.
**4.3 Error handling** — no bad-geometry detection, duplicate detection, or ingestion error reporting currently wired to anything that runs.

## 5. DevOps & Infrastructure Requirements

**5.1 Kubernetes / Helm.** API and scheduler deployments exist and are live-deployed via CI. **Missing:** a frontend deployment (no `web-deployment.yaml` in the Helm chart — `apps/web` isn't containerized or deployed anywhere), document storage (no S3/MinIO), TLS certificates (the ingress template has no `tls:` block or cert-manager annotation — it's plain HTTP), and horizontal pod autoscaling (no `hpa.yaml` in the chart).

**5.2 CI/CD.** Three workflows exist. `cicd-housing-ecosystem.yml` (build + push images, Helm deploy) is solid. `run-checks.yml` runs `ops/run-checks.ps1`, which conditionally runs pytest/npm test/eslint/flake8/helm lint/docker build *if* the relevant files exist — right now there's no `tests/` directory and no ESLint config in `apps/web`, so in practice most of those checks silently skip rather than actually validating anything. `build-scheduler.yml` has a structural YAML bug (job steps are defined before the `on:` trigger block), which likely means it doesn't run as intended — worth fixing or replacing, since `cicd-housing-ecosystem.yml` already builds the scheduler image anyway, making this workflow redundant even once fixed. Secrets management for the app itself doesn't exist yet — the Helm `secrets.yaml` only covers Slack/email alert credentials, not `DATABASE_URL` or a JWT signing secret.

**5.3 Logging & monitoring.** **Missing.** No Sentry, no Prometheus/Grafana, no structured logging (the API and scheduler both just print/use default logging).

**5.4 Backups.** **Missing.** No DB backup job, no document storage (so nothing to back up yet either), no documented disaster recovery plan.

## 6. Security Requirements

RBAC, audit logging, document encryption, secure upload handling, and rate limiting are all **missing**. Input sanitization is limited to whatever FastAPI/Pydantic validate by default on query params — there's no validation layer beyond that. HTTPS depends on the ingress, which currently has no TLS configured (see §5.1).

## 7. Compliance Requirements

**Missing entirely** — FOIA compliance, document retention policy, HUD reporting, municipal audit logs, and accessibility compliance are all unaddressed. These mostly depend on features (documents, audit_log, RBAC) that don't exist yet, so this section is blocked on §2.1/§6 more than it is its own workstream.

## 8. Documentation Requirements

**8.1 Developer docs.** `README.md` now covers local setup, run instructions, and a known-gaps list — reasonably solid for onboarding. **Missing:** OpenAPI docs beyond FastAPI's auto-generated `/docs` (fine for now, but not published/versioned anywhere), architecture diagram, and data model diagram.
**8.2 Staff docs** — **missing** (parcel management, offer review, import, reporting guides — all depend on features that don't exist yet).
**8.3 Public docs** — **missing** (how to apply, eligibility rules, FAQs).

## 9. Production Readiness Checklist

| Item | Status |
|---|---|
| Fully functional backend | ✗ Partial — read-heavy CRUD only, no workflows |
| Fully functional frontend | ✗ One page works |
| GIS ingestion pipeline | ✗ Code exists, output is empty/null |
| Offer submission workflow | ✗ Missing |
| Staff admin portal | ✗ Missing |
| Document storage | ✗ Missing |
| Authentication + roles | ✗ Missing |
| Scheduler jobs | ~ 2 of ~5 jobs implemented |
| CI/CD pipeline | ~ Working for build/deploy; test gate is effectively a no-op; one workflow is broken |
| K8s deployment | ~ API + scheduler only, no frontend, no TLS, no HPA |
| Monitoring + logging | ✗ Missing |
| Backups | ✗ Missing |
| Security hardening | ✗ Missing |
| Documentation | ~ Dev setup docs solid, everything else missing |
| Load testing | ✗ Missing |
| ADA compliance | ✗ Missing |
| Legal compliance | ✗ Missing |

**Bottom line: not close to launch-ready.** This is realistically a multi-month build from here, not a punch list.

## Suggested build order

Rough phases, each roughly buildable/demoable on its own, in priority order:

1. **Data model & auth foundation** — add `users`, `roles`, `documents`, `acquisitions`, `dispositions`, `offers` tables + migrations; wire up JWT auth and RBAC on the API. Nothing else in the spec is reachable without this.
2. **Core workflows** — the four workflow endpoints (`acquire`/`offer`/`approve`/`close`), status-transition rules, document upload/storage (start with local disk or a single S3/MinIO bucket, not full infra).
3. **Staff portal MVP** — dashboard, parcel detail page (real one, not the stub), offer review UI, bulk import UI. This is what makes the system usable day-to-day for land bank staff.
4. **Public portal MVP** — parcel detail + offer submission + doc upload on the public side, application status tracking.
5. **Ingestion hardening** — get `pipeline/agents/` actually producing non-null parcel data for at least one county end-to-end, add geometry validation/SRID normalization/dedup before scaling to more counties.
6. **Production hardening** — TLS on ingress, frontend deployment + HPA, structured logging + Sentry + Prometheus/Grafana, DB backups, rate limiting, audit log.
7. **Compliance & docs** — FOIA/retention policy work, accessibility pass, staff/public documentation, load testing.

Sections 1–3 are where the actual product gets built; 4–5 make the data real; 6–7 make it launchable.
