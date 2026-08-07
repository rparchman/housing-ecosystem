# Master Improvement & Roadmap List — Michigan Housing Ecosystem

**Role framing:** GovTech product architecture + full-stack engineering + UX strategy + municipal workflow + GIS engineering + DevOps + product design, combined.
**Grounding:** every item below is checked against the app as it actually exists today (FastAPI + PostgreSQL/PostGIS backend, React 18 + Vite + TypeScript + Tailwind + Zustand frontend, JWT/RBAC auth, APScheduler automation, Helm/K8s deployment) rather than written as generic GovTech boilerplate. Where something is already built, it's marked **Exists** instead of re-listed as a gap. Companion documents: `docs/architecture.md` (system architecture), `docs/county-dashboard-design.md` (County Dashboard UI spec).
**Revision note:** this edition extends the original 23-section list with five additional modules explicitly scoped on request — Section 8/HCV, Rehab Program, Blight Remediation, dedicated Multi-County Support, and dedicated Multi-Portal Integration (§24–28) — plus additional rows in Security, Performance, and Business Adoption. Sections 1–23 are unchanged from the prior edition; nothing that was already accurate has been rewritten.

**Priority key:** 🔴 Major (blocks production-readiness or county trust) · 🟡 Minor (real value, not blocking) · 🔵 Advanced (differentiator, do after the basics are solid).

---

## 0. Current-State Snapshot

Read this before the rest of the document — it's the baseline everything else is measured against.

**Already solid:** JWT auth with 4 roles (public/staff/director/admin) + a real per-county access-rights layer on top of it; parcel CRUD with filter/sort/pagination/URL-sync; offer submission → approval → close workflow; 6 live, verified public land-bank data sources on the ePropertyPlus platform (Wayne, Ingham, Kalamazoo, Saginaw, Calhoun, Michigan State Land Bank) plus Detroit (ArcGIS); a real PostGIS-backed parcel schema with acquisitions/dispositions/offers/inspections/violations/utilities/documents/audit_log tables; 7 scheduled automation jobs; Helm charts with HPA/TLS; a real test suite.

**Biggest gaps (repeated across sections below, so noted once here):** `inspections`, `violations`, `utilities`, and `documents` all have real DB tables but **zero API routes** — nothing in the app can read or write them yet. There is no `work_orders`/`contractors` schema at all. There's no MFA, no rate limiting, no monitoring/alerting stack, no object storage wiring for file uploads, and no automated backup verification. None of these are surprises for a project at this stage — they're exactly what a systematic pre-production review should surface.

---

## 1. Land Bank App / Parcel Management

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Parcel status workflow enforcement | 🔴 | Server-side state machine for `parcel_status` transitions (e.g. can't go `sold`→`available` without going through a reversal workflow) | Right now any code path can set any status; no invariant protection | Prevents silent data corruption county staff would have to manually detect | Counties trust the data only if it can't get quietly wrong | `parcels.status` is already an enum (`db/migrations/0002_full_schema.sql`); add a transition-table check in the update path |
| Bulk parcel operations | 🔴 | Multi-select in Parcel Inventory → bulk status change, bulk export, bulk tag | Staff managing hundreds of parcels one-at-a-time is the #1 efficiency complaint in land bank software generally | Turns hours of clicking into minutes | Directly drives "this saves me time" adoption signal | Spec'd in `docs/county-dashboard-design.md` §9 |
| Parcel notes/history | 🔴 | Free-text notes + full audit trail per parcel, visible in one tab | Staff currently have no way to leave context for each other on a parcel | Removes "call the last person who touched this" friction | High — this is a daily-use feature | `audit_log` already captures structured changes; notes need a small new table or reuse pattern |
| Ownership history tab | 🟡 | Track prior owners/transfers per parcel, not just current | Needed for title research and dispute resolution | Saves staff a trip to the register of deeds for basic lookups | Moderate | Needs `owner_history` table or derive from `audit_log` |
| Duplicate/merge parcel detection | 🟡 | Flag likely-duplicate parcel records (same address, overlapping geometry) from multi-source ingestion | With 6+ live data sources feeding one table, duplicates are a real risk | Prevents staff confusion over "why are there two listings for this house" | Data trust | PostGIS `ST_Equals`/`ST_Overlaps` against `parcels.geom` |
| Parcel favoriting/watchlist per staff user | 🟡 | Let a staff member bookmark parcels they're actively working | Common request in every land bank system reviewed | Small daily convenience | Low but real | New `user_id`/`parcel_id` join table |
| Custom parcel tags | 🔵 | Free-form or admin-defined tags beyond the fixed status enum (e.g. "priority demo", "historic") | Counties have local categorization needs the fixed enum can't capture | Flexibility without a full custom-status migration | County-specific customization request, common | Simpler than the full custom-status Settings work flagged in the design doc |
| Parcel comparison view | 🔵 | Side-by-side comparison of 2–4 parcels (value, zoning, size, program) | Useful for RFP/bulk-disposition decisions | Nice-to-have for directors | Low | Pure frontend feature against existing data |

---

## 2. Offers & Applications

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Explicit offer rejection (not just "approve the winner") | 🔴 | Today rejecting a losing offer only happens as a side effect of approving a competitor (`api/routes/offers.py`'s `approve_offer`); there's no way to reject a single offer with a reason | Applicants and directors both need a real "denied, here's why" path | Removes a confusing gap in the current flow | Directors specifically will hit this fast | New `POST /parcels/{id}/offers/{offer_id}/reject` + `rejection_reason` |
| Offer scoring | 🔴 | `offers.score` column exists but nothing ever writes to it — no scoring rubric or UI | RFP/competitive programs need a defensible, auditable scoring process | Makes decisions feel fair and documented | Directors specifically care about defensibility | Needs a scoring-criteria config + `POST .../score` |
| Auto-generated decision letters | 🔴 | Template-driven PDF generation on approve/reject | Every land bank currently does this by hand in Word | Saves real staff time every single week | High — direct time savings | Ties into Settings' document-template management (§11) |
| Document requests on an offer | 🟡 | "Request more documents" action with applicant-facing notification | Applications routinely need follow-up docs; no current mechanism | Removes email-chasing | Moderate | Needs the `documents` API (currently missing, §9) + email notification |
| Competing-offer comparison view | 🟡 | Side-by-side view of all offers on the same disposition | Directors approving offers today see one at a time | Faster, more confident decisions | Moderate | Pure frontend, data already joined by `disposition_id` |
| Applicant-facing status tracking | 🟡 | A logged-in applicant can see their own offer's status/history | Public applicants currently have no way to check status except calling | Reduces "what's happening with my application" calls to staff | High for public trust | `offers.applicant_user_id` already links to `users`; needs a `/my-offers` route |
| Offer deadline auto-extension rules | 🔵 | Configurable grace periods / auto-extend if no competing offers | Reduces manual deadline management | Minor convenience | Low | Extends existing `daily_offer_deadline_reminders` job |

---

## 3. Side-Lot Program

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Automated adjacent-owner matching | 🔴 | PostGIS `ST_Touches`/`ST_DWithin` query to find neighboring parcels + their owners automatically | Today this is entirely manual staff research | Turns a 15-minute lookup into an instant result | This is the single highest-leverage side-lot improvement | Schema already supports it (`parcels.geom` exists); just an unwritten query |
| Eligibility auto-flagging | 🟡 | Automatically mark parcels `side_lot_eligible` based on size/zoning/vacancy rules rather than manual tagging | Reduces staff triage time | Moderate | Moderate | Rule engine against existing `parcels` columns |
| Deed template generation | 🟡 | Same templating engine as offer decision letters (§2), applied to side-lot deeds | Legal document consistency | Time savings | Moderate | Shared with §11 Settings work |
| Side-lot program dashboard | 🟡 | Purpose-built view (already spec'd in `docs/county-dashboard-design.md` §11) — eligible parcels + application tracking in one place | Currently no dedicated view exists; side-lot data is buried in the general offers table | Program-specific staff get a focused tool | Program-level adoption | Mostly frontend, filtered view of existing data |

---

## 4. Inspections

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Inspections API | 🔴 | `inspections` table exists (`scheduled_date`, `inspector_name`, `status`, `findings`) with **zero routes** — nothing can create, read, or update an inspection today | This is a complete functional gap, not a refinement | Blocks the entire inspections workflow | Blocking for any county that inspects properties (most do) | `api/routes/inspections.py` needs to be built, following `acquisitions.py`'s pattern exactly |
| Mobile inspection flow | 🔴 | One-thumb-reachable pass/fail buttons, camera-capture photo upload, large touch targets | Inspectors work from a phone in the field, not a desktop | This is the single most field-tested UX requirement in the whole app | Inspector adoption lives or dies here | Spec'd in `docs/county-dashboard-design.md` §12; needs `capture="environment"` file input |
| Auto-schedule reinspection on failure | 🟡 | Failed inspection automatically creates a follow-up scheduled job | Currently would rely on a person remembering | Removes a common miss | Moderate | The scheduler infrastructure (`daily_inspection_reminders`) already exists to extend |
| Inspector assignment + calendar view | 🟡 | Calendar UI, assign by staff user | Coordinating multiple inspectors is currently untooled | Moderate | Moderate | Needs the inspections API first |
| Inspection photo requirements/checklist | 🔵 | Configurable required-photo checklist per inspection type | Standardizes documentation quality | Low-moderate | County-specific customization | Depends on Documents API (§9) |

---

## 5. Contractor Work Orders

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Work orders + contractors schema | 🔴 | **No schema exists at all** — needs a new migration (`contractors`, `work_orders` tables) | This entire module is a from-scratch build, not an extension | N/A until built | Blocking for counties that outsource demo/mowing/boarding (most do) | Full `CREATE TABLE` spec already drafted in `docs/county-dashboard-design.md` §13 |
| SLA tracking + overdue alerts | 🔴 | Countdown/overdue badges per work order, tied into the scheduler | Contractors missing deadlines is a recurring county pain point | Immediate visibility into what's late | High — directly addresses a known complaint | New scheduler job once the schema exists |
| Contractor portal (external login) | 🔵 | A separate, scoped login for contractors to see their own assigned work orders and upload completion photos, without full staff access | Currently contractors would need staff to relay everything | Removes a communication bottleneck | High long-term, but a real net-new portal + auth scope | New role tier or a separate lightweight auth flow scoped to `work_orders.contractor_id` |
| Invoice approval workflow | 🟡 | Director-level invoice approval before marking paid | Financial control | Moderate | Moderate | `director`/`admin` gate, same pattern as offer approval |
| Cost tracking + reporting rollup | 🟡 | Aggregate work-order spend by contractor/type/period | Budget visibility | Moderate | Moderate | Feeds the Reports module (§6) |

---

## 6. Reporting & Analytics

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Trend/aggregate report endpoints | 🔴 | `api/routes/analytics.py` today only has `/counts` and `/summary` — no time-series, no revenue, no compliance, no contractor-performance endpoints | Reporting is the thing directors and county boards actually ask for monthly | Every stat card in the Overview/Reports design depends on this | High — this is what gets shown to elected officials | Straightforward `GROUP BY` SQL against existing tables (acquisitions/dispositions/offers), genuinely new for inspection-compliance/contractor-performance |
| PDF/Excel export | 🔴 | Every report exportable, not just viewable | Boards and grant reporting need attachable documents, not screenshots | Removes a manual reformatting step | High for compliance reporting | This environment already has PDF/xlsx generation tooling available — just needs wiring |
| Scheduled/emailed reports | 🟡 | Monthly report auto-emailed to directors, not just generated server-side | `monthly_land_bank_report` job already exists and runs — confirm it actually emails/delivers somewhere, not just logs | Removes a manual "did the report run" check | Moderate | Verify the existing job's delivery mechanism, not just its execution |
| Custom report builder | 🔵 | Let admins define ad hoc filtered reports (date range + county + program + metric) | Every county has slightly different board reporting needs | High value for power users | Differentiator vs. fixed-report competitors | Bigger lift — query builder UI + parameterized backend |
| Neighborhood-level improvement metrics | 🔵 | Violations-resolved, vacancy-reduced trend by neighborhood | Demonstrates program impact for grant applications | High strategic value | Grant/funding narrative support | Depends on the Violations API (§9) existing first |

---

## 7. Automation (Scheduler)

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Automation run history + status UI | 🔴 | 7 jobs already run (`scheduler/scheduler_service.py`) but there's no visibility into whether they succeeded, when they last ran, or any error | Right now automation failures would be silent | Staff can't currently trust or verify automation is working | Trust in the system's reliability | Needs a small `automation_runs` table the scheduler writes to |
| Admin on/off toggle per job | 🟡 | Some counties may not want every automation active (e.g. a county with no side-lot program doesn't need those reminders) | Flexibility without code changes | Moderate | County-specific configurability | APScheduler doesn't persist pause state by default — needs either a Postgres jobstore or a config-table gate |
| Failure alerting (not just logging) | 🔴 | Job failures should notify an admin (email/Slack/etc.), not just sit in logs nobody checks | A silently-broken document-expiration job means expired documents nobody caught | Prevents "we didn't know it stopped working" incidents | Reliability trust | Ties into monitoring stack (§18) |
| GIS sync monitoring | 🟡 | Specific visibility into `weekly_fusion_pipeline`/`weekly_revalidation`/`monthly_discovery` — record counts in/out, new sources found, errors per source | These jobs are the data lifeline for the whole app; a silent failure means stale parcel data statewide | Confidence the "live" data claim is actually true | Data trust is the whole product's credibility | Extend existing scheduler jobs to log structured results |

---

## 8. GIS Ingestion + Statewide Parcel Mapping

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Expand verified land bank sources | 🔴 | 6 EPP sources + Detroit (ArcGIS) confirmed live; Oakland and Muskegon run their own ArcGIS viewers (not yet scraped); Genesee/Monroe/Washtenaw confirmed **not** on EPP, need dedicated scrapers or manual data-sharing agreements | Coverage gaps directly undercut the "statewide" pitch | More counties = more usefulness per county | Directly drives which counties can be pitched at all | Each new source is its own verified scraper, following `pipeline/scrapers/epropertyplus_base.py`'s pattern where applicable |
| Stale-data cleanup on every ingestion run | 🔴 (recently fixed for seed, verify for live pipeline) | `db/seed.py` now deletes parcels no longer in the source dataset; confirm the *live* scheduled ingestion path (`weekly_fusion_pipeline`) does the same, not just the manual seed script | Silently orphaned parcels erode trust in data accuracy | Prevents exactly the "phantom parcel with no photo link" bug found and fixed this session | Data trust | Audit `pipeline/agents/*` for the same cleanup logic |
| Parcel geometry validation | 🟡 | Reject/flag ingested records with invalid or wildly-out-of-bounds geometry before they hit the map | Bad source data currently could silently place a pin in the wrong state | Prevents visibly broken map pins | Trust | `ST_IsValid`/bounding-box sanity check in the ingestion pipeline |
| Deep-linked listing URLs for every source | 🔴 (recently fixed for EPP) | Just implemented for EPP sources (parcel-specific search deep link instead of homepage) — extend the same principle to Detroit's ArcGIS source and any future non-EPP source | Generic homepage links were a real, user-reported gap | Direct UX improvement, already validated by user feedback this session | High — was explicitly requested | Detroit's ArcGIS-based scraper needs its own deep-link strategy, different URL shape than EPP |
| Automated coordinate/CRS normalization audit | 🟡 | Spot-check that every source's lat/long actually lands inside Michigan bounds post-ingestion | Multi-source data increases CRS-mismatch risk | Prevents pins in the ocean | Data trust | Bounding-box check against Michigan's real extent |

---

## 9. Document Management

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Documents API | 🔴 | `documents` table exists (parcel/offer/acquisition-linked, with `expires_at` for the expiration-alert job) — **zero routes**. The document-expiration scheduler job (`daily_document_expiration_alerts`) is running against a table nothing can currently populate | This is actively broken in a specific way: the automation exists but has no data to alert on | Blocking | High — deeds/titles/inspection reports are core county workflow | `api/routes/documents.py`, following `acquisitions.py`'s pattern |
| Object storage wiring | 🔴 | `documents.storage_path` anticipates `s3://bucket/key`-style paths but no actual upload/storage integration exists yet | Can't store real files without this | Blocking for any file upload feature (offers, inspections, work orders all need it) | Foundational | Needs an S3-compatible bucket (or equivalent) + presigned-upload flow |
| Document expiration alerts (verify end-to-end) | 🟡 | Once the API + storage exist, confirm the existing scheduler job actually surfaces alerts somewhere staff see them | Currently the job runs against an empty table | Closes the loop on an existing automation | Moderate | Depends on the two items above |
| Template management (Settings) | 🟡 | Upload/edit templates for decision letters, deeds, notices | Referenced by §2 and §3's auto-generation features | Enables those features | Moderate | Simple CRUD + template-variable substitution |
| Document version history | 🔵 | Track re-uploads/revisions of the same logical document | Legal document trails matter | Low-moderate | Compliance-minded counties will ask for this | Extends the Documents API with a parent/version relationship |

---

## 10. User & Role Management

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Per-county access rights | ✅ **Exists** | Just built this session — `user_county_access` table, admin-assignable, server-side enforced (not just UI-hidden) | Multi-county deployments need this to not be a free-for-all | — | Was explicitly requested and delivered | `db/migrations/0006_user_county_access.sql`, `PUT /auth/users/{id}/counties` |
| Admin-initiated user invites | 🔴 | Today the only way to create an account is public self-registration (always `public` role) then admin promotion; there's no "invite a new staff member directly" flow | Awkward onboarding for a new hire | Confusing first-day experience | Onboarding friction directly affects adoption | Needs an invite-token + email flow |
| MFA for staff/director/admin | 🔴 | No multi-factor auth exists anywhere in the app | Government systems handling PII (owner names, addresses, financials) without MFA is a real security gap, and increasingly an audit/compliance expectation | Adds one login step | **Directly affects whether IT security review approves county adoption** | TOTP via `pyotp` or similar, gated behind role |
| Session/token management UI | 🟡 | "Log out all other sessions", visible active-session list | Security hygiene | Low | Security-conscious counties will ask | JWT is currently stateless with no revocation list — would need one |
| Configurable/custom permissions matrix | 🔵 | Beyond the 4 fixed roles, let admins define custom permission sets | Some counties will have workflows the 4-role model doesn't fit | High for those specific counties | Differentiator, but real complexity | Flagged as Settings Phase 2 in the design doc — genuinely bigger scope, don't build reflexively |
| Full audit-log UI | 🟡 | `audit_log` table already captures everything (created this session's role/county changes included); needs a real searchable/filterable admin UI, not just raw rows | "Who changed what when" is a standard compliance ask | Moderate | Compliance/trust | `GET /auth/audit-log` (or similar) + a filterable table UI |

---

## 11. Settings & Customization

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Program on/off configuration | 🟡 | Toggle which of `side_lot`/`standard_sale`/`rfp`/`demolition` are currently accepting applications | Not every county runs every program | Low-moderate | County-specific configurability | `offers.py`'s `VALID_PROGRAMS` becomes DB-driven instead of hardcoded |
| Document template management | 🔴 | Covered in §9 — required for decision letters/deeds | — | — | — | — |
| Custom parcel statuses | 🔵 | Move `parcel_status` off a fixed Postgres `ENUM` to an admin-editable table | Genuinely bigger architectural change — every literal `status = 'available'` comparison in the codebase needs auditing first | High if needed, but scope carefully | Only pursue if a real county workflow can't fit the fixed 7 statuses | Explicitly flagged as Phase 2 in the design doc — resist building speculatively |
| Custom approval chains | 🔵 | Configurable multi-step approval instead of the fixed director/admin gate | Same caveat as above — workflow-engine-shaped problem | High if needed | Same as above | Same as above — evaluate real need before building |
| White-label branding per county | 🔵 | County logo/color theme on their portal view | Matters more once multiple counties are live simultaneously | Moderate | Multi-tenant "this feels like our system" perception | Needs a per-county config layer that doesn't exist yet |

---

## 12. Public Portal

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Parcel browsing, filters, sort, map, offer submission | ✅ **Exists** | Built and iterated on extensively this session | — | Already solid | — | `apps/web/src/pages/Parcels.tsx`, `PropertyDetail.tsx` |
| Applicant self-service status tracking | 🔴 | Covered in §2 — a logged-in applicant should see their own offer history | Reduces support-call volume | High | High | — |
| Saved searches / email alerts for new matching parcels | 🟡 | "Notify me when a parcel matching my filters appears" | Common public-facing land bank feature request | Moderate-high engagement driver | Public adoption/return visits | Needs a saved-filter + notification-matching job |
| Public-facing FAQ / program explainer content | 🟡 | Side-lot/demolition/RFP programs are not self-explanatory to the public | Reduces confused applications | Moderate | Reduces staff time answering basic questions | Pure content, no new infra |
| Multi-language support | 🔵 | Spanish (and others per county demographics) for the public portal specifically | Equity/access consideration for public-facing government services | High for non-English-speaking residents | Meaningful for specific counties | i18n framework not currently present |

---

## 13. Staff Portal

Covered extensively across §1–§11 (Parcel Inventory, Offers, Side-Lot, Inspections, Work Orders, Reports, Automation, Users, Settings) — this section is the aggregate of those, not a separate build. The one staff-portal-specific cross-cutting item:

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Unified staff notification center | 🟡 | One place to see "offers awaiting you", "inspections due", "documents expiring" instead of visiting each section | Currently these are scattered across pages | Meaningfully reduces the "did I miss something" anxiety | High for daily-use adoption | Aggregates existing endpoints once §4/§9 APIs exist |

---

## 14. Inspector Portal

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Mobile-first inspection flow | 🔴 | Covered in depth in §4 | — | — | Inspector adoption is make-or-break here | — |
| Offline-tolerant photo capture | 🟡 | Queue photo uploads locally if a field connection drops, sync when back online | Rural county parcels frequently have poor cell coverage | Prevents lost work in the field | Meaningful for rural counties specifically | Needs a service-worker/local-queue pattern — real added complexity, worth it for this specific user |
| Route optimization for daily inspection list | 🔵 | Order today's inspections by geographic proximity | Saves inspector drive time | Nice-to-have | Low-moderate | Needs a routing algorithm against parcel coordinates |

---

## 15. Contractor Portal

Covered in §5. This is the biggest **net-new portal concept** in the whole list — no scaffolding exists yet (no schema, no auth scoping, no UI). Treat it as its own project phase once Work Orders (§5) ships, not a quick add-on.

## 16. Landlord Portal

🔵 **Advanced / future.** Not currently represented anywhere in the schema or app. Before building: clarify what this actually means for a land bank specifically — is it (a) rental-property compliance tracking for landlords who bought land bank properties, (b) a general county rental-registration portal unrelated to the land bank's own inventory, or (c) something else? This is exactly the kind of scope question worth nailing down before any schema work starts, since (a) and (b) imply very different data models.

## 17. Voucher Holder Portal (Section 8 / HCV)

🔵 **Advanced / future.** Also not represented in the current schema. This would most plausibly connect to the Public Portal's parcel search (filter by voucher-eligible properties) rather than being a fully separate system — but like Landlord Portal, the actual use case needs to be defined with a specific county partner before scoping the build. Flagging it here as a real, distinct future direction rather than guessing at a data model prematurely.

---

## 18. DevOps (Kubernetes, Helm, CI/CD)

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Monitoring/alerting stack | 🔴 | No Prometheus/Grafana/equivalent currently wired up — Helm charts exist (`helm/housing-ecosystem/`) but no observability layer | Flying blind on production health | N/A (infra) | Directly affects whether IT will approve production deployment | Standard Helm-based Prometheus stack, or a managed equivalent |
| Centralized logging | 🔴 | No log aggregation (ELK/Loki/equivalent) — currently `docker compose logs`/`kubectl logs` only | Debugging production issues without this is materially harder | N/A (infra) | Same as above | — |
| Automated backup + restore verification | 🔴 | No evidence of scheduled Postgres backups or, critically, *tested restores* | Losing county parcel/offer/financial data is not a "we'll fix it later" risk | N/A (infra) | This is a hard requirement for any government IT sign-off | pg_dump/WAL-archiving + a periodic actual-restore drill, not just backup-exists |
| Secrets management upgrade | 🟡 | `helm/housing-ecosystem/templates/secrets.yaml` exists but confirm it's backed by a real secrets manager (Vault/Sealed Secrets/cloud KMS) in production values, not plaintext-in-repo-adjacent values files | Credentials handling is a standard security review item | N/A (infra) | Security review blocker if not addressed | Check `values-prod.yaml` specifically |
| Staging environment parity | 🟡 | `values-staging.yaml` exists — confirm it's actually kept in sync and used for pre-prod validation, not just present | Prevents "worked in staging, broke in prod" surprises | N/A (infra) | Reliability | Process/discipline item as much as technical |
| CI/CD test-gate enforcement | 🟡 | Confirm `cicd-housing-ecosystem.yml` actually blocks merge on test failure, not just runs tests informationally | A real test suite exists — make sure it's load-bearing | N/A (infra) | Prevents regressions like the ones found and fixed this session from ever reaching production | Check branch protection rules, not just workflow file content |
| Database migration safety | 🟡 | The hand-rolled `db/migrate.py` runner has no rollback mechanism — confirm this is an accepted tradeoff, not an oversight | Forward-only migrations are fine as a deliberate choice, risky as an accident | N/A (infra) | Operational risk | Document the deliberate no-rollback convention if it's intentional |

---

## 19. Security & Compliance

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| MFA | 🔴 | Covered in §10 | — | — | — | — |
| Rate limiting on `/auth/login` + `/auth/register` | ✅ **Done** | `api/rate_limit.py` — in-memory sliding window, 5 attempts/min/IP on login, 5/hr/IP on register, honors `X-Forwarded-For` from the ingress | Closes the "brute-force a password with unlimited attempts" gap | Invisible to legitimate users at these limits | Removes an obvious pen-test/security-review finding | Per-worker (gunicorn runs 4), not cluster-exact — see file docstring for the Redis-backed upgrade path if an exact limit is ever required |
| Rate limiting on other public endpoints | 🔴 | The public offer-submission endpoint and parcel search still have no rate limiting — only `/auth/login` and `/auth/register` are covered so far | Public, unauthenticated write endpoints without rate limiting are an abuse vector | N/A (invisible when working) | Security review item | Reuse `api.rate_limit.rate_limit(...)` — same dependency, different bucket/limits |
| CORS policy | ✅ **Done** | `api/server.py` — explicit `CORSMiddleware` with an `ALLOWED_ORIGINS` allow-list (env-driven), replacing FastAPI's previous default of no CORS headers at all | Previously undefined/fragile — worked only by accident because prod happens to be same-origin behind the ingress | N/A (infra) | Removes a "how is CORS handled?" security-review question | Wired through `docker-compose.yml`, `.env.example`, and the Helm ConfigMap (`ALLOWED_ORIGINS` derived from `ingress.host`) |
| Default database credentials | ✅ **Done** | `docker-compose.yml` previously fell back to `POSTGRES_PASSWORD=housing` if `.env` was missing — now uses the same `:?` fail-fast guard as `JWT_SECRET`, so compose refuses to start without a real password set | A guessable default password is a real risk the moment a compose file like this is ever run somewhere reachable, not just on localhost | N/A (infra) | Removes an easy security-review finding | `.env.example` now ships an obvious `CHANGE_ME_before_running` placeholder instead of a working default |
| Full permissions matrix documentation | 🔴 | `docs/county-dashboard-design.md` §16 proposes generating this from the actual `require_role()` calls rather than hand-maintaining it | A matrix that can drift from actual enforcement is worse than no matrix | N/A (admin-facing) | Compliance/audit requirement | Introspect route decorators rather than hand-write |
| Encryption at rest confirmation | 🔴 | Confirm the production Postgres instance has encryption at rest enabled (this is often a managed-DB setting, not app code) | Standard requirement for PII-bearing government data | N/A (infra) | Hard requirement for many county IT policies | Infra-level, verify with hosting provider settings |
| PII handling audit | 🟡 | Formal review of what PII is stored (owner names/addresses, applicant emails/phones) and whether it's minimized/retained appropriately | Government data-handling policies often have specific retention rules | N/A | Compliance | Policy + `documents.expires_at`-style retention patterns extended to PII generally |
| Dependency vulnerability scanning | 🟡 | Automated `pip`/`npm` audit in CI, not just manual awareness | The passlib/bcrypt version-compatibility bug found this session is exactly the kind of issue automated scanning catches before it ships | N/A | Reduces production incidents | `pip-audit`/`npm audit` in CI pipeline |
| Security headers / CSP | 🟡 | Confirm standard headers (CSP, HSTS, X-Frame-Options) are set on the frontend | Baseline web security hygiene | N/A | Security review item | Vite/nginx config or a reverse-proxy layer |
| Per-portal activity logs | 🟡 | Distinct from the admin-facing `audit_log` (§10) — a user-facing "your recent activity" view scoped to each portal (staff sees their own actions, a future contractor sees their own work-order updates) | Different from system-wide compliance audit trail; this is self-service transparency for the person using the portal | Builds trust that actions were actually recorded | Moderate | Filtered view of `audit_log` by `actor_user_id`, no new storage needed |

---

## 20. Performance & Scalability

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Database indexing audit | 🔴 | Most tables have sensible indexes already (`idx_parcels_status`, `idx_offers_status`, etc. — confirmed present in `0002_full_schema.sql`); audit new query patterns from this session (county filters, sort options) for missing indexes | A missing index on `parcels.county` combined with the new county-rights filtering could slow down at scale | Slow filters directly hurt UX | Perceived performance = perceived quality | Check `EXPLAIN ANALYZE` on the county-filtered offers/parcels queries added this session |
| Map rendering at scale | 🟡 (partially addressed) | Marker clustering was added this session for the public Parcels page — confirm the same treatment is needed (and applied) everywhere a map renders many points, including future County Dashboard/Overview map | Thousands of un-clustered pins will visibly lag | Direct, visible UX impact | High — this is the kind of thing users notice immediately | `react-leaflet-cluster`, already integrated in `Parcels.tsx` |
| Search/filter response caching | 🟡 | Common filter combinations (e.g. "Wayne County, available") could be cached briefly | Reduces repeated identical DB load | Faster perceived response | Moderate | Simple TTL cache layer, not premature until real usage data shows need |
| Pagination on every list endpoint | ✅ **Mostly exists** | Parcels already paginated; confirm Offers, Users, and future Inspections/Work Orders lists are too before they grow large | Avoids "return everything" endpoints becoming slow at scale | Prevents future slowdown | Preventive | Follow the existing `page`/`limit` pattern consistently |
| Load testing before multi-county rollout | 🔴 | No evidence of load testing against realistic multi-county concurrent usage | Statewide ambition needs statewide-scale validation before it's live | N/A until it fails | Prevents a bad first impression during a real county's go-live | k6/Locust against a staging environment sized like production |
| API response-time SLOs + monitoring | 🟡 | Define target p50/p95 response times per endpoint class (list/search vs. write) and actually measure against them, not just "it feels fast in dev" | Dev-environment performance with 4,000 parcels doesn't predict production performance with 80,000 across every county | Slow responses are the most common silent adoption-killer | Ties directly into the monitoring stack (§18) — response-time metrics are meaningless without somewhere to see them |

---

## 21. Accessibility (ADA)

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Full WCAG 2.1 AA audit | 🔴 | The County Dashboard design spec builds this in from the start (§19 of that doc); the *existing* public-facing pages should get the same audit retroactively | Government-facing software has real legal accessibility obligations, not just best-practice ones | Directly affects whether residents with disabilities can use the public portal at all | Can be a hard legal requirement for county adoption, not optional | Automated (axe-core) + manual screen-reader pass |
| Color-independent status indicators | 🟡 (spec'd, not yet retrofitted) | The design spec requires icon+text alongside every color-coded status; confirm the *existing* status displays (parcel status, offer status badges already in the app) follow this today | Colorblind users currently may not be able to distinguish status by color alone in the shipped app | Real accessibility gap if not yet applied | Compliance | Audit `Parcels.tsx`/`AdminDashboard.tsx`'s current status text rendering |
| Keyboard navigation audit | 🟡 | Confirm every interactive element (including the new CountySelector dropdown, county-rights checkbox panel) is fully keyboard-operable | New features built quickly can miss this | Real accessibility gap if missed | Compliance | Manual tab-order test pass |
| Screen reader testing on core workflows | 🟡 | Actual NVDA/VoiceOver pass on parcel search, offer submission, and (once built) inspection flows | Automated tools miss real usability issues screen reader users hit | Direct accessibility validation | Compliance + genuine usability | Manual QA, not automatable |

---

## 22. Mobile Experience

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Responsive nav + tables | ✅ **Exists** | Topbar hamburger collapse and table horizontal-scroll wrappers added this session | — | Already solid | — | `Topbar.tsx`, overflow-x-auto wrappers |
| Inspector mobile flow | 🔴 | Covered in depth in §4/§14 — this is the highest-priority mobile work remaining | — | — | Inspector adoption depends on this specifically | — |
| Touch target sizing audit | 🟡 | Confirm 44×44px minimum touch targets across mobile views, especially the new county-rights checkbox list and dropdowns | Small controls are the most common mobile usability complaint | Direct usability | Moderate | Manual audit + Tailwind sizing pass |
| PWA / add-to-homescreen support | 🔵 | Manifest + service worker so field staff can install it like an app | Nice-to-have polish for frequent mobile users | Moderate | Low-moderate | Standard Vite PWA plugin |

---

## 23. Business & Adoption Improvements

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| County onboarding checklist/wizard | 🔴 | A structured "here's what a new county needs to configure" flow (seed their counties, assign their first admin via `db/promote_user.py`, configure programs) rather than requiring hand-holding through docs | Every new county today needs a developer to bootstrap them manually | N/A directly, but reduces time-to-value | This is the difference between "one county as a favor" and "repeatable product" | Turn the manual bootstrap steps from this session into a guided setup flow |
| Staff training materials | 🔴 | Short role-specific guides (staff/director/admin) — the app has no in-app help or onboarding tour currently | New staff currently have to be walked through it live | Reduces onboarding friction | Directly affects staff adoption speed | Could start as simple docs, grow into an in-app tour |
| Pilot program structure | 🟡 | Formal pilot framework: success metrics, feedback loop cadence, defined pilot-to-production graduation criteria | Differentiates "we tried it once" from "we have a repeatable go-to-market" | N/A | Strategic — affects how confidently this can be pitched to a second/third county | Business process, not code |
| Support workflow | 🟡 | Defined path for a county staff member to report a bug/request a feature (currently informal) | Without this, every issue becomes an ad hoc conversation | Affects trust in ongoing support | Retention driver | Could be as simple as a dedicated intake form/email + triage process |
| Per-county customization without code changes | 🟡 | Program on/off (§11), branding (§11), county-specific document templates (§9) — bundled together, this is what makes the product feel tailored per county rather than one-size-fits-all | Counties want to feel like the system was built for them, not shoehorned | Perceived fit | Meaningful differentiator vs. generic statewide tooling | Aggregate of several items already listed above |
| Reference/case-study material | 🔵 | Once one county is live, structured before/after metrics (time-to-disposition, staff hours saved, public engagement) for pitching the next county | Concrete numbers sell better than feature lists | N/A | Directly drives multi-county expansion | Depends on Reports module (§6) actually being live to generate these numbers |
| County-specific dashboards | 🔴 | The County Dashboard (`/admin/county-dashboard`, built this session) is the seed of this — each county's staff should land on a view scoped to *their* parcels/offers/inspections by default, not a statewide firehose | Directly ties to §27 Multi-County Support below | Makes the tool feel built for that specific county, not a shared statewide system they're a guest in | This is a genuine differentiator for the sales pitch specifically | Already has real plumbing: `user_county_access`, `CountySelector`, county-filtered `/parcels`, `/parcels/offers/pending` |
| Sales enablement materials | 🟡 | A structured pitch deck / one-pager / live-demo script built from what's *actually* working today (verified live data sources, real workflows), not aspirational feature lists | Selling vague potential is a much harder pitch than selling verified, running functionality | N/A directly | This is what actually gets the second and third county signed | Should be regenerated whenever a major module in this document ships, so it never goes stale |

---

## 24. Section 8 / Housing Choice Voucher (HCV) Module

Distinct from §17's resident-facing Voucher Holder Portal — this is the **administrative** side: land bank staff tracking which of their properties are voucher-eligible and managing HUD-specific compliance, not a resident search experience.

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Voucher-eligibility flag on parcels | 🔵 | A parcel-level flag/field for HCV eligibility, distinct from the general `parcel_status` enum | Needed before anything else in this module can exist | Low until built | Only relevant to counties running or partnering on HCV | Simple new column; low schema risk |
| HQS (Housing Quality Standards) inspection tracking | 🔵 | HUD's Housing Quality Standards are a distinct, stricter checklist than a general property inspection — needs its own inspection *type*, not a bolt-on to §4's general Inspections module | Conflating general and HQS inspections would corrupt both compliance records | N/A until built | Compliance-critical for counties running HCV programs | Extends the Inspections API (§4) with a `type` discriminator and HQS-specific checklist fields, once that API exists at all |
| PHA (Public Housing Authority) coordination workflow | 🔵 | Structured handoff/communication tracking between land bank and the local PHA | HCV administration usually involves a separate PHA, not the land bank alone | N/A | Relevant only to counties with an active HCV partnership | Likely needs an external-party contact/workflow model similar to §5's contractor concept |
| Payment standard reference data | 🔵 | Reference table of current HUD payment standards by area, surfaced when evaluating a voucher-eligible property | Informational aid for staff evaluating eligibility | Low | Low-moderate | Static reference data (like `MICHIGAN_COUNTIES`), refreshed periodically from HUD published figures |

**Scoping note:** this entire module should not be built speculatively — confirm a specific county actually administers HCV through the land bank (many don't; that's usually the separate PHA's job entirely) before investing here.

---

## 25. Rehab Program Module

Tracking rehabilitation projects on acquired parcels — distinct from Side-Lot (§3, disposal of vacant land) and general Work Orders (§5, discrete contracted tasks like mowing/demo). Rehab is a multi-step, multi-month project with its own lifecycle.

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Rehab project schema | 🔴 (if program exists) | New `rehab_projects` table: parcel, scope of work, funding source, budget, status (planning/in-progress/complete/for-sale), target completion date | No current schema represents a multi-month rehab project as a first-class entity | N/A until built | Blocking for any county running an active rehab program | Similar shape to `dispositions`/`acquisitions` — same conventions apply |
| Funding source tracking | 🔴 (if program exists) | CDBG, HOME, ARPA, or local funds tagged per rehab project, with spend tracking against budget | Grant compliance requires tracking which funding source paid for what | N/A directly | Grant compliance is often a hard requirement, not optional | Ties into Reports (§6) for grant-reporting rollups |
| Before/after documentation | 🟡 | Structured before/during/after photo documentation per project | Standard grant-reporting and public-accountability requirement | Moderate | Demonstrates program impact concretely | Depends on the Documents API (§9) and object storage (§9) |
| Contractor assignment integration | 🟡 | Rehab projects assign contractors the same way Work Orders (§5) do, but scoped to a multi-task project rather than one discrete order | Avoids building a second, incompatible contractor-assignment model | Consistency | Moderate | Reuse §5's `contractors` table once it exists, don't duplicate it |
| Post-rehab disposition handoff | 🟡 | Clean handoff from "rehab complete" into the normal Offers/Dispositions workflow (§2) for resale | Rehab projects end in a sale — that shouldn't require re-entering data into a separate system | Removes duplicate data entry | Moderate | `rehab_projects.parcel_id` should feed directly into `dispositions` on completion |

**Scoping note:** like §16/§17/§24, confirm this is a real, currently-run program for a specific county before building — this list flags it as a plausible module, not a confirmed requirement.

---

## 26. Blight Remediation Module

Distinct programmatic framing from both Violations (§9-adjacent, code-enforcement-triggered) and Work Orders (§5, contracted task execution) — blight remediation is typically its own grant-funded program with its own designation, decision, and outcome-tracking lifecycle (often tied to Michigan's own blight elimination funding programs).

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Blight designation tracking | 🔴 (if program exists) | Formal blight designation status per parcel, with the determination date/criteria/documentation that justified it | Grant funding for blight elimination typically requires a documented designation process, not just "we decided it's blighted" | N/A until built | Compliance requirement for grant-funded blight programs | New field/table on `parcels`, similar pattern to the existing `violations` table |
| Remediation decision workflow | 🔴 (if program exists) | Structured demo-vs-rehab decision tracking per blighted parcel, with the rationale recorded | Demonstrates a defensible, non-arbitrary decision process | N/A | Grant compliance + public accountability | Could route through the existing Work Orders (§5, demo) or Rehab (§25) modules depending on the decision |
| Grant funding linkage | 🟡 | Tag remediation work against specific blight-elimination grant sources, mirroring §25's funding-source tracking | Grant reporting requirements | N/A | Grant compliance | Shared pattern with §25 — consider a single shared `funding_sources` table both modules reference, rather than two separate ones |
| Outcome/impact metrics | 🟡 | Track vacancy reduction, neighboring property value impact, before/after visual documentation at the *program* level, not just per-parcel | This is what actually gets cited in grant renewal applications and county board presentations | N/A | High strategic value for continued grant funding | Feeds directly into §6's Neighborhood-level improvement metrics and §23's reference/case-study material |

**Scoping note:** same caveat as §24/§25 — this is architecturally similar enough to existing Violations/Work Orders concepts that it's worth first confirming whether a county actually needs a *separate* formal program, or whether tagging existing Work Orders/Violations records with a "blight program" flag would suffice without a whole new module.

---

## 27. Multi-County Support (Dedicated)

§10 already delivered the core mechanism this session (`user_county_access`, server-side-enforced county rights). This section covers what's still needed to call multi-county support *complete*, beyond who-can-see-what.

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Per-county access rights | ✅ **Exists** | Built this session — see §10 | — | — | — | `db/migrations/0006_user_county_access.sql` |
| Data isolation guarantee audit | 🔴 | Systematically confirm *every* staff-facing endpoint (not just the one — `GET /parcels/offers/pending` — that got county-scoping this session) respects county rights, not just the ones touched so far | A partial rollout of county-scoping is worse than none — it creates a false sense of isolation | N/A directly | **This is the difference between a real multi-tenant guarantee and a UI convenience** | Audit `acquisitions.py`, and the future `inspections.py`/`work_orders.py`/`documents.py` routes as they're built, for the same `user_has_county_access()` check pattern established this session |
| Per-county configuration | 🟡 | Program on/off, branding, templates — covered in §11 but explicitly a multi-county requirement, not a general nice-to-have | Two counties will legitimately want different program configurations running simultaneously | Moderate | Directly enables running >1 county in production at the same time | — |
| Cross-county reporting rollups (admin only) | 🟡 | A statewide admin should be able to see aggregate metrics *across* counties, distinct from any single county's scoped view | The organization operating this platform statewide needs its own aggregate view, separate from what any one county sees | N/A (admin-only) | Needed for the platform operator's own oversight, not for counties themselves | `GET /analytics/reports/*` (§6) needs an explicit "no county filter, admin only" mode, already naturally supported by making `county` optional |
| Data partitioning strategy at scale | 🔵 | If the platform reaches dozens of counties with heavy concurrent usage, evaluate table partitioning by county on the largest tables (`parcels`, `offers`) | Not a near-term need at current scale, but worth deciding deliberately rather than discovering the need under load | N/A | Long-term scalability | Postgres native partitioning; premature at today's data volume, worth revisiting if/when load testing (§20) shows a specific bottleneck |

---

## 28. Multi-Portal Integration

As more portals ship (Inspector, Contractor, and potentially Landlord/Voucher/Section 8), how they share identity and stay consistent with each other becomes its own concern, not something that falls out automatically from building each portal individually.

| Improvement | Priority | Description | Why it matters | UX impact | Adoption impact | Technical notes |
|---|---|---|---|---|---|---|
| Single identity system across all portals | ✅ **Exists, extend deliberately** | The existing JWT/role/county-rights system (§10) should remain the *one* identity system every new portal plugs into, rather than each new portal (Contractor, Inspector-specific login, etc.) inventing its own auth | Fragmented auth across portals is a recurring anti-pattern in exactly this kind of multi-audience system | Consistent login experience regardless of which portal | Security review will specifically flag multiple parallel auth systems | New portals should add roles/scopes to the existing model (e.g. a `contractor` role or a `contractor_id` scope), not a parallel login system |
| Cross-portal data consistency | 🔴 | An inspection marked complete (Inspector Portal) should be immediately reflected in what Staff Portal and Public Portal see for that parcel's status — no separate/stale copies of the same fact | Data desync between portals is exactly the kind of bug that quietly erodes trust over months | Users in different portals seeing different "truth" about the same parcel is a serious credibility problem | High — this is foundational, not cosmetic | All portals should read from the same underlying tables via the same API, never portal-specific denormalized copies |
| Unified notification system | 🟡 | One notification infrastructure (email/in-app) that every portal's automations plug into, rather than each portal inventing its own | §13's "unified staff notification center" is the staff-side instance of this same underlying need | Consistency of experience | Moderate | Should be built once, generically, when the first cross-portal notification need arises (likely offer-deadline or inspection-reminder emails) |
| Admin cross-portal search | 🟡 | An admin should be able to search across parcels/offers/inspections/work-orders/users in one place, regardless of which portal originated the record | As portal count grows, admins need a unified view, not five separate search boxes | Moderate | Admin efficiency at scale | Could extend the existing `/search` route rather than building a new one |
| API versioning strategy | 🔵 | As more portals (and potentially third-party integrations) consume the API, a deliberate versioning convention (e.g. `/v1/`) prevents a breaking change in one portal's feature from silently breaking another | Not urgent at today's single-frontend scale, but genuinely necessary once multiple independent portal frontends exist | N/A (infra) | Prevents future breaking-change incidents as the ecosystem grows | Currently no versioning prefix exists in any route (`api/server.py`) — worth adopting before, not after, a second independent frontend consumes the same API |

---

## How to Use This Document

This is intentionally organized so each section can become its own sprint or phase rather than needing to be tackled all at once. Suggested sequencing, given what's already built vs. genuinely missing:

1. **Close the "automation running against nothing" gaps first** (§4, §7, §9) — the Inspections/Documents/Violations/Utilities APIs are the highest-leverage missing pieces because scheduler jobs and schema already assume they exist.
2. **Security/DevOps baseline before any second county goes live** (§18, §19) — MFA, rate limiting, monitoring, and verified backups are the items most likely to block an actual government IT security review, independent of feature completeness.
3. **Work Orders (§5) and the Contractor Portal (§15)** are the largest genuinely-new build in this list — schema, API, and UI from scratch — and should be scoped as their own phase rather than squeezed alongside other work.
4. **Landlord/Voucher Holder portals (§16, §17)** need a real use-case conversation with a specific county before any schema work starts — resist the temptation to guess at a data model for these.
5. **Section 8/HCV, Rehab, and Blight Remediation (§24–26)** carry the same caveat as point 4, even more strongly — each is flagged throughout as "if program exists" because none has a confirmed county requirement yet. Don't build schema speculatively; confirm the specific program with a specific county first. §27 (Multi-County) and §28 (Multi-Portal), by contrast, are not speculative — they extend infrastructure (`user_county_access`, the shared auth system) that's already live, so the data-isolation audit and cross-portal consistency items in those sections are worth prioritizing alongside point 2's security baseline, not deferred like §24–26.
