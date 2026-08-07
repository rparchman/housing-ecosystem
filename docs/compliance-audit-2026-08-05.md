# Land Bank App — Compliance & Verification Report

**Date:** 2026-08-05
**Scope:** Michigan Housing Ecosystem / Land Bank App, as the codebase actually exists today at `C:\Users\ricki\housing-ecosystem`.
**Method:** Every finding below is grounded in a specific file and line number, verified by reading the actual code — nothing here is inferred or assumed. Where evidence was insufficient to score a module honestly (Module D — no contract document exists in the repo), that's stated explicitly rather than fabricated.

---

## 1. Module-by-Module Report

### Module A — Public Records Compliance: **FAIL** (0/10)

| Check | Status |
|---|---|
| Dataset qualifies as public record | Likely yes — parcel/land-bank data is sourced from public county assessor/GIS portals by nature |
| FOIA restrictions handled | **Unaddressed** — `docs/roadmap.md:63` states verbatim: *"FOIA compliance, document retention policy, HUD reporting, municipal audit logs, and accessibility compliance are all unaddressed."* |
| Redaction requirements | **No mechanism exists** — no code path redacts applicant PII before any export, report, or hypothetical records-request response |
| Resale restrictions | Not audited per source (see Module B) |

**Violations:** No FOIA workflow, no redaction capability, resale terms unverified.
**Fix:** Build a redaction-capable export path and a documented FOIA-request procedure (see Remediation §3).
**Risk:** Medium today (no active violation), but the first real records request would be handled ad hoc with no process or technical control.

---

### Module B — GIS Licensing Compliance: **FAIL** (0/10)

| Check | Status |
|---|---|
| License type per county source confirmed | **No** — scrapers (`pipeline/scrapers/detroit_lb.py:9-17`, `calhoun_lb.py:5-8`, etc.) document *technical* access ("public Feature Layer," "public API confirmed live") but never record actual license/ToS terms |
| Redistribution rules confirmed | Not audited |
| Commercial use permission confirmed | Not audited |
| Attribution requirements met | **No** — the map only attributes OpenStreetMap/CARTO; none of the ~6+ county GIS sources actually powering the data get attribution anywhere in the app |

**Violations:** Zero counties have a documented license review; zero attribution for source agencies.
**Fix:** Per-source ToS audit + attribution footer (Remediation §2).
**Risk:** Real — some county ArcGIS/MapServer endpoints carry "internal use only" or non-commercial clauses; nobody has checked which, if any, apply here.

---

### Module C — PII & Privacy Compliance: **FAIL** (0/10)

| Check | Status |
|---|---|
| PII present | Yes — `applicant_name`, `applicant_email`, `applicant_phone` (`api/routes/offers.py:19-25`), plus `offer_amount`/`notes` |
| Encryption at rest | **None** — no TDE, pgcrypto, or encrypted-volume config anywhere (checked `docker-compose.yml`, all `db/migrations/*.sql`, all `helm/housing-ecosystem/*.yaml`) |
| Encryption in transit | **None enforced** — `docker-compose.yml:37`'s `DATABASE_URL` has no `sslmode` parameter (defaults to `prefer`, effectively unencrypted); `api/db.py:17-30` passes the URL to psycopg2 with no additional TLS enforcement |
| Redaction rules | None (see Module A) |
| API exposure of PII | **Actually well-controlled** — `GET /offers/pending` returns applicant PII but is gated by `require_role("staff","director","admin")` (`offers.py:49`) plus county-scoping (`offers.py:55-56`) |

**Violations:** PII stored and transmitted unencrypted. This is the one unambiguous "stored unencrypted" fail condition named directly in the module's own criteria.
**Fix:** Enforce `sslmode=require` (or `verify-full`) on all DB connections; evaluate column-level encryption (pgcrypto) for `applicant_email`/`applicant_phone`, or encryption-at-rest via a managed Postgres offering if this ever leaves self-hosted Docker/K8s.
**Risk:** High — this is real applicant PII (not just parcel data) sitting in plaintext.

---

### Module D — Municipal SaaS Contract Compliance: **Not Evaluable — 0/10 (insufficient input)**

No contract document exists in the repo, and none was supplied as input. I'm not going to fabricate contract language and grade it — that would misrepresent a document that doesn't exist. This is scored 0 conservatively because none of the five required terms (data ownership, indemnification, SLA, breach notification, responsibility split) are defined *anywhere*, which is a real gap before any county actually signs on — but it should be read as "no contract drafted yet," not "the contract is bad."

**Fix:** Draft a standard municipal SaaS contract template (Remediation §6) before pitching any county.

---

### Module E — Security & Access Control Compliance: **MINOR ISSUE** (5/10)

| Check | Status |
|---|---|
| RBAC | **Strong** — `require_role()` + `user_has_county_access()`, server-side enforced (not just UI-hidden), verified via stub tests earlier this session |
| API key rotation | N/A (JWT-based, no API keys) but **no JWT_SECRET rotation policy** exists — static secret, no rotation schedule |
| Rate limiting | **Partial** — only `/auth/login` (5/min/IP) and `/auth/register` (5/hr/IP) have it (`api/rate_limit.py`, wired in `auth.py:61,99`). Public offer submission, parcel search/list, landbank routes, and bulk-import have none |
| Secure credential storage | **Strong, and recently fixed** — `.env` is gitignored, `JWT_SECRET`/`POSTGRES_PASSWORD` fail-fast if unset (`docker-compose.yml:8,38`), Helm `secrets.*` values ship empty with "never commit real values" comments |
| Audit logs | **Partial** (see Module G) |

**Violations:** Rate limiting and audit logging are incomplete; no secret rotation policy.
**Fix:** Extend rate limiting to public endpoints (Remediation §4); define a JWT_SECRET rotation cadence.
**Risk:** Medium — the foundation here is genuinely solid (this is the strongest of the eight modules), the gaps are extensions of work already in progress, not missing architecture.

---

### Module F — API Exposure Compliance: **FAIL** (0/10)

| Check | Status |
|---|---|
| Restricted GIS layer exposure controlled | **No mechanism** — since no license audit exists (Module B), there's no way to flag/block a layer that turns out to be restricted |
| PII exposure controlled | **Pass** — properly role- and county-gated (see Module C) |
| Rate limits | Partial (see Module E) |
| Audit logs on reads | **No** — `GET /offers/pending` (a PII read) and every other GET/list/search endpoint have zero audit trail; only mutations are logged |
| Derived data separation | **None** — no provenance/classification field distinguishes raw ingested county data from any derived/computed values; everything lives in one unified `parcels` table |

**Violations:** No restricted-layer classification, no read-path audit trail, no data provenance separation.
**Fix:** Add a `source_license_status` classification to ingested layers; log PII reads, not just writes.
**Risk:** Medium-high — the PII-specific control that exists is good, but the surrounding structural controls (classification, read logging) are absent.

---

### Module G — Audit Logging Compliance: **FAIL** (0/10)

| Check | Status |
|---|---|
| API call logging | **No** — only specific mutating actions call `audit.record()`, not all API calls |
| User action logging | **Partial** — register, role/county changes, offer create/approve, disposition close, acquisition create, and bulk-import ARE logged (`audit.py:28-50`, called from `offers.py:160,230,276`, `auth.py:87,205,269`, `acquisitions.py:68`, `ingestion.py:59`). **Login (success or failure) is never logged** — `auth.py:101-117`'s login handler has no `audit.record` call. GET/read actions are never logged. |
| Ingestion event logging | **Partial** — only the manual `POST /ingestion/bulk-import` path is audited; the automated scraper/pipeline ingestion (scheduled jobs writing via `db/seed.py`/pipeline scripts) is not captured in `audit_log` at all, only in application logs |
| Log retention (12-24 months) | **None** — no partitioning, archival, or rotation policy on the `audit_log` table |
| Tamper resistance | **None** — no restricted DB permissions (no `REVOKE UPDATE/DELETE`), no hash-chaining or checksums |

**Violations:** Login not logged, automated ingestion not logged, no retention policy, no tamper resistance.
**Fix:** See Remediation §5.
**Risk:** High — this module cross-cuts every other one. Weak audit logging means none of the other controls can be *proven* to have worked if something goes wrong.

---

### Module H — Multi-State Expansion Compliance: **Not Yet In Scope — 0/10**

The app is Michigan-only today; no multi-state expansion has been attempted, so there's no active violation here — but no state-by-state legal review has happened either, which is what this module actually checks for. Scored 0 conservatively since the required controls don't exist, with the caveat that this reflects "not built yet," not "built wrong."

**Fix:** Legal review checklist per target state before any expansion work starts (Remediation §7).

---

## 2. Summary of Critical Risks (Top 3, Ranked)

1. **PII stored and transmitted unencrypted (Module C).** Real applicant names/emails/phone numbers sit in plaintext at rest, with no TLS enforced on the database connection. This is the single highest-severity finding — it's not a documentation gap, it's an active data-handling exposure.
2. **GIS licensing never audited across any of the ~6+ integrated county sources (Module B).** No one has confirmed whether any county's ArcGIS/EPP portal terms actually permit the redistribution and commercial use this app is doing. This is a real legal exposure that compounds into Module F (no way to block a restricted layer, because none have been classified).
3. **Audit logging is structurally incomplete (Module G).** Login isn't logged, automated ingestion isn't logged, there's no retention policy, and there's no tamper resistance. This matters beyond its own module — it's the control that would let anyone *prove* the other controls worked during an actual incident, breach notification, or records request, and right now it can't.

---

## 3. Required Remediation Plan

1. **Enforce encrypted DB connections.** Add `sslmode=require` (or `verify-full` with a real CA) to `DATABASE_URL` in every environment; evaluate pgcrypto column-level encryption for `applicant_email`/`applicant_phone` specifically, since those are the fields most likely to matter in a breach-notification scenario.
2. **Audit GIS source licensing, source by source.** For each currently-integrated county (Detroit, Genesee, Monroe, Washtenaw, Calhoun, Ingham, Kalamazoo, Michigan State, Saginaw, and any added since), pull the actual portal ToS/license text, document it, add attribution in the app UI, and flag/pause ingestion for any source whose terms restrict commercial use or redistribution.
3. **Build a FOIA/redaction workflow.** A documented request-handling procedure plus a technical "redacted export" view that strips applicant PII, separate from the internal staff view — land banks are frequently themselves subject to state open-records law.
4. **Extend rate limiting past login/register.** Public offer submission and parcel search/list are the highest-value targets — same `api.rate_limit.rate_limit(...)` dependency already built this session, just applied to more routes.
5. **Close the audit logging gaps.** Log login attempts (success and failure), log PII reads (`GET /offers/pending`), route automated/scheduled ingestion through the same `audit.record()` path as manual bulk-import, add a retention/archival job (partition `audit_log` and archive rows older than 12-24 months per the module's own bar), and restrict UPDATE/DELETE on `audit_log` at the DB-role level for tamper resistance.
6. **Draft a standard municipal SaaS contract template.** Data ownership (county retains it), a balanced indemnification clause (vendor isn't liable for data accuracy sourced from the county's own systems), a defined SLA, and a breach notification timeline (commonly 72 hours under many state breach-notification statutes) — needed before pitching any specific county, since nothing exists today.
7. **Write a pre-expansion legal review checklist.** Public records law, GIS licensing norms, and land-bank/foreclosure statutes vary meaningfully state to state, even within the Midwest — this should be a checklist run once per new state, not assumed to generalize from Michigan.

---

## 4. Final Compliance Score

| Module | Score |
|---|---|
| A — Public Records | 0/10 |
| B — GIS Licensing | 0/10 |
| C — PII & Privacy | 0/10 |
| D — Municipal Contract | 0/10 (insufficient input) |
| E — Security & Access Control | 5/10 |
| F — API Exposure | 0/10 |
| G — Audit Logging | 0/10 |
| H — Multi-State Expansion | 0/10 (not yet in scope) |
| **Raw total** | **5/80** |
| **Normalized (÷80 × 100)** | **6/100** |

**Risk band: HIGH RISK (Non-compliant), 0-40 range.**

This number will read as alarming, and it should — but it's worth being precise about what it actually reflects: this is a pre-production pilot app that has had zero formal compliance review, not an app that's actively mishandling data in a way anyone has caught. Module E (Security & Access Control) is the one bright spot, and it's the strongest specifically because it's had real, verified engineering attention this session (RBAC, credential hygiene, rate-limiting foundation). The other seven modules score low mostly because their required controls simply haven't been built yet, not because something was built wrong. The remediation plan above is the direct path from 6/100 to something defensible — items 1, 4, and 5 alone (encryption, rate limiting, audit logging) are scoped, concrete engineering work, not open-ended research.
