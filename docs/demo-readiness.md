# Demo Readiness Audit — Landbank Presentation

---

## VERDICT as of 2026-08-07 (runtime-verified)

Everything below this box was a static read. This box is what was actually
executed and observed.

**Software: ready. Data: not ready for the claim you were planning to make.**

### Verified working at runtime

| Area | Evidence |
|---|---|
| Auth / login | Fixed. Was returning **500 for every user**; see "Login was broken" below |
| Test suite | 191 passing (180 + 11 new settings tests) |
| DB + migrations | All 10 applied, incl. `0010_county_settings` |
| County isolation | Enforced on offers; director in wrong county gets 403 |
| Per-county settings | `GET/PUT /settings` live across 58 counties |
| Policy enforcement | `require_score_before_approval` → confirmed **HTTP 409**, then approve succeeds after scoring |
| Reports | `/reports/inventory`, `/pipeline`, `/activity`, `/aging`, `/compliance` |
| Frontend | `tsc --noEmit` clean; Tailwind emits themed utilities |

### Login was broken until today

`POST /auth/login` returned 500 for **every account**. Cause: passlib 1.7.4
cannot initialise its bcrypt backend against bcrypt ≥ 4 — its startup
self-check hashes a deliberately over-long secret, and modern bcrypt raises
`ValueError` instead of truncating, so every `verify()` raised.

**The suite was 170-green while this was true.** Every route test injects an
already-authenticated `current_user`, so nothing exercised the credential
path. passlib is now removed (bcrypt called directly, same `$2b$` format, no
password resets), and there are 10 tests on hashing/verification.

The lesson generalises: *the code most likely to be untested is the code
every test has to bypass in order to run.*

### The one blocker: data coverage

`SELECT DISTINCT county` returns 58, but the distribution does not support
the word "statewide":

| | |
|---|---|
| Counties with ≥1 parcel | 58 |
| Counties with **real polygon geometry** | **1** (Wayne) |
| Counties with only 1–3 parcels | ~27 (Keweenaw 1, Luce 3, Bay 2…) |

**Do not say "58 counties" in the room.** It invites someone to zoom into
their own county and find one point marker and no boundary. The honest and
still-impressive framing is: *one county deep (Wayne, full parcel geometry)
and 57 counties wide (land bank inventory), on a data model that takes any
county's parcel layer without schema changes.*

Fixable before the demo — see `docs/data-sources.md`. Two free sources are
verified live: **Detroit Land Bank Authority (58,231 properties)** and
**Ottawa County (118,189 parcels with real geometry)**. Ingesting Ottawa
alone would give you a genuine second county. Both need a licence read
first; neither is auto-ingested.

### Known-not-ready, and fine

- **The 8 standalone agent services.** Not part of any demo pillar. Four
  (`marketing`, `procurement`, `risk`, `storage`) have **zero tests**;
  three require a Kubernetes cluster to mean anything. Leave them out of
  the runbook entirely — an unanswerable question about the "risk agent"
  costs more than the feature is worth on a laptop.
- **`docs/roadmap.md` and `README.md`** are still stale.
- **Uploads die on pod restart** (no PVC for `DOCUMENT_STORAGE_DIR`).

### Do before demo day

1. `npm run build` and click through **both themes** — dark mode is new.
2. Re-run `python ops/debug_login.py` on the demo laptop.
3. `pip freeze > ops/frozen-versions.txt` — `requirements.txt` did not match
   the installed venv (it pinned `bcrypt<4.1`; 5.0.0 was installed).
4. Keep the uvicorn console visible. A bare 500 tells you nothing; the
   traceback is there.

---

Scope: what stands between the current repo and a live laptop demo for county
land banks, covering the four things the demo needs to prove — statewide data
coverage, staff disposition workflow, public portal, multi-tenant county
isolation.

**Method caveat, read this first.** This audit is a static read of the source.
No code was executed — no `pytest`, no `npm run build`, no live Postgres, no
running API. Every finding below is "true of the code as written"; none is
"observed at runtime." The runbook (`docs/demo-runbook.md`) is the part that
converts these into confirmed or refuted.

---

## The good news

The repo is materially further along than its own documentation claims (see
D1). Specifically, all four demo pillars have real code behind them:

- **Real data, not synthetic, and genuinely statewide.** 3,989 real land bank
  parcels scraped from the ePropertyPlus portals — real parcel numbers,
  addresses, cities, ZIPs, assessed values, lat/lon, and photo URLs.
  Verified at runtime via `/parcels/map-points`, the coverage spans **20+
  Michigan counties** — *superseded: the real figure is 58 counties, but see
  the VERDICT box above for why that number is misleading and should not be
  quoted* — not the six scraper names suggest: Wayne, Saginaw,
  Genesee, Kalamazoo, Jackson, Washtenaw, St. Clair, St. Joseph, Monroe,
  Ottawa, Iosco, Ogemaw, Ontonagon, Osceola, Oscoda, Mecosta, Gladwin,
  Roscommon, Kalkaska, Van Buren, Berrien, Lenawee, Bay — including the UP.
  The state land bank scraper (`state_landbank_lb` / `public-mlb`) is what
  pulls in the long tail of rural counties.

  This is the single most valuable demo asset in the repo: an attendee from
  most Michigan counties can search their own inventory and find it.

  **Photo coverage is uneven by source, and it follows the portal.** Wayne
  (`public-wclb`) parcels have real photos with descriptive filenames.
  Saginaw (`public-sclb`) is overwhelmingly
  `defaultPhotoNotAvailable.jpg` — a placeholder, so it renders as a
  neutral empty state rather than a broken image, but it's not compelling.
  Kalamazoo is mixed. **Demo the parcel detail page on a Wayne parcel.**
- **Staff workflow is fully implemented server-side.** `api/routes/offers.py`
  has submit → approve (with automatic sibling rejection) → close, with real
  state-transition guards (409 on already-sold, 409 on re-approving a decided
  offer) and audit logging on every transition.
- **Public portal is real.** `Search.tsx`, `PropertyDetail.tsx`, `OfferForm.tsx`,
  `Parcels.tsx` (Leaflet map + table), `ParcelDetailPanel`, filters, and a
  global search are all built — not stubs.
- **County isolation has a data model.** Migration `0006_user_county_access.sql`
  plus `auth.user_has_county_access()` and admin endpoints to grant counties.

---

## Blockers, ranked by demo risk

### B1 — Nothing seeds the workflow. The staff demo starts empty. ✅ FIXED

**Resolved** by `db/seed_demo.py`, verified: 21 offers seeded across Wayne,
Mecosta, and Saginaw including 3 completed sales, plus three demo accounts
(`admin@`/`director@`/`staff@example.invalid`, password `demo1234`). Original
finding retained below for context.

---


`db/seed.py` loads owners, zoning codes, parcels, and landbank entries. It does
**not** create users, offers, dispositions, or acquisitions. Confirmed by
search: the only `INSERT INTO offers|users|dispositions|acquisitions` statements
in the repo are inside API route handlers.

Consequences on a fresh laptop database:

- There is **no account to log in as.** Self-registration always assigns role
  `public` (by design), so the admin dashboard is unreachable until you run
  `db/promote_user.py` manually against the DB.
- The Admin Dashboard offer queue renders **empty**. The approve/close buttons
  have nothing to act on. The disposition workflow — one of your four pillars —
  has literally nothing to show.
- The County Dashboard shows a real parcel count and an offer count of `0`.

This is the difference between a demo that lands and one that doesn't. You
chose "real parcels, synthetic workflow state" — the real parcels exist, the
synthetic workflow state does not exist yet and must be built.

**Fix:** a `db/seed_demo.py` that creates a known cast (admin, a Wayne
director, a Genesee director, 2–3 applicants with fixed passwords) and seeds
offers across several counties in every status — submitted, under_review,
approved, closed — attached to real parcels from the dataset. Idempotent, same
pattern as `seed.py`. Estimated ~150 lines.

### B2 — County isolation is not actually enforced on the endpoints that matter. ✅ FIXED

**Resolved** in `api/routes/offers.py` via `_assert_parcel_county_access()` on
approve/close and a granted-counties fallback on the pending-offers list, with
`user_granted_counties()` added to `api/auth.py`. Four new tests in
`tests/test_offers_workflow.py` pin the behaviour; 15/15 pass. Original finding
retained below.

---


This is the finding most likely to blow up in the room, because "can Genesee
staff see or touch Wayne's parcels?" is a standard procurement question and
you've chosen to demo isolation directly.

Three specific holes in `api/routes/offers.py`:

| Line | Endpoint | Problem |
|---|---|---|
| 55 | `GET /parcels/offers/pending` | The access check is `if county and not user_has_county_access(...)`. With **no** `county` query param, the check never runs and the query returns **every county's offers**. A Wayne-only staff account gets the full statewide queue by omitting one parameter. |
| 178 | `POST /parcels/{id}/approve` | `require_role("director","admin")` only. **No county check.** A Genesee director can approve an offer on a Wayne parcel. |
| 247 | `POST /parcels/{id}/close` | Same — no county check. A Genesee director can mark a Wayne parcel sold. |

The UI hides this: `CountyDashboard.tsx` always passes a county for non-admin
users, so you won't hit it by clicking around. It's reachable with a single
`curl`, which is exactly what a skeptical county IT director will do during
evaluation.

`user_has_county_access()` itself is correct and admin-aware — it's called in
exactly one place and needs to be called in three more (plus made the default
rather than conditional on a parameter being present).

**Fix:** make the pending-offers query scope to the caller's granted counties
when no explicit county is passed, and add a parcel-county check to approve and
close. Roughly 30 lines across one file. Worth doing before the demo *even if
you never show it*, because a live-demo audience member may probe it.

### B3 — Root `requirements.txt` will not install a working API. 🟠

`requirements.txt` contains only 11 transitive packages — `anyio`, `click`,
`colorama`, `h11`, `httptools`, `idna`, `python-dotenv`, `PyYAML`, `uvicorn`,
`watchfiles`, `websockets`. **No `fastapi`, no `psycopg2`, no `passlib`, no
`python-jose`.** It looks like a `pip freeze` from a partial environment.

The correct file is `requirements-dev.txt`, which has all of them, and the
README does point there. But anyone (including you, in a hurry on demo
morning, or a landbank's own engineer trying the repo) who runs
`pip install -r requirements.txt` gets an environment where `uvicorn
api.server:app` dies on `import fastapi`.

Your existing `.venv` already has fastapi, psycopg2, passlib, and playwright
installed, so this won't bite *your* laptop — it bites the backup laptop, or
the evaluator.

**Fix:** either delete root `requirements.txt` or make it match
`requirements-dev.txt`.

### B4 — The repo's own docs actively contradict the code. 🟠

`docs/roadmap.md` and `README.md` describe a much earlier build. Direct
quotes that are now false:

- README: *"Frontend pages are mostly stubs (`Search`, `PropertyDetail`,
  `AdminDashboard`, `Login`, `Register` render placeholder text only)."* — All
  five are fully implemented.
- README: *"No auth enforced ... there's no backend authentication/authorization
  at all."* — `api/auth.py` has bcrypt + JWT + `require_role`, enforced across
  the routes.
- README: *"60 synthetic sample records."* — The dataset is now thousands of
  real records.
- `roadmap.md`: *"`AdminDashboard.tsx` is a placeholder `<div>`"*, *"No
  `offers`, `acquisitions`, or `dispositions` concept exists"* — both false.

`docs/architecture.md` (dated 2026-08-04) is the accurate document.

Why this matters for a demo: land banks that are interested will ask for repo
access or send it to a technical advisor. Documentation that undersells the
product by two months of work is a self-inflicted credibility wound. It also
means *you* may misremember what's built when answering a live question.

**Fix:** rewrite README's "Known gaps" section; add a header to `roadmap.md`
marking it superseded, or delete it.

### B5 — First-admin bootstrap is a manual DB step. 🟡

To get an admin account you must (1) register through the UI, (2) run
`DATABASE_URL=... python db/promote_user.py you@example.com admin` against the
database. This is a deliberate, defensible design — but it's a step you do not
want to be performing at 9:05am with a room waiting. Folding it into the B1
demo seed removes it from demo day entirely.

### B6 — `JWT_SECRET=change-me` in `.env`. 🟡

Fine for a laptop demo, and `api/auth.py` correctly refuses to start when the
value is absent. Two reasons to change it anyway: if you ever screen-share the
`.env` or the terminal, and if this laptop config is ever the basis for a
staging deploy. One-line fix.

---

## Things I could not verify without a sandbox

These are unknowns, not findings. The runbook resolves each:

1. **Does the migration chain apply cleanly 0001→0009 on an empty database?**
   Read statically; never executed. Migration 0002 retrofits an enum onto
   `parcels`, which is the kind of thing that works or fails loudly.
2. **Does `db/seed.py` complete against the real dataset?** The dataset uses
   `zoning`/`sqft` while parcels expects `zoning_code`/`area_sqft`; the seeder
   handles both, but only a real run proves it. Note the seeder issues a
   `DELETE FROM parcels WHERE NOT (id = ANY(...))` — safe by design, but it
   *will* delete any parcel not in the dataset.
3. **Does the frontend build?** `npm run build` and `npm run lint` have never
   been run in any session that touched this code. `node_modules` is populated,
   so this should be quick to check.
4. **Do the 39 tests pass?** `pytest` has not been run against a live database.
5. **Do the ePropertyPlus photo URLs still resolve?** Every parcel photo in the
   demo is hot-linked to `public-*.epropertyplus.com`. If those hosts block
   hot-linking, rate-limit, or are down, your parcel detail pages show broken
   images in front of the room. **Check this on the demo network specifically** —
   and consider caching a handful of images locally for the parcels in your
   script.

---

## Recommended order

1. Run the runbook end-to-end (resolves all five unknowns above). ~45 min.
2. Fix B2 — county isolation enforcement. Security-relevant regardless of demo.
3. Build B1 — `db/seed_demo.py`. This is what makes the workflow demo exist.
4. Fix B3 and B6. Two minutes each.
5. Fix B4 — docs. Do it before anyone asks for repo access.
6. Rehearse twice on the actual demo machine, once on the venue network.
