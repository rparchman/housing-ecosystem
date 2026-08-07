# Housing Ecosystem

Statewide parcel + land bank intelligence app (Michigan). Backend API + React map/list frontend, backed by Postgres/PostGIS.

## Current architecture (as of this commit)

- **Backend**: `api/` — FastAPI app (`api/server.py`), routers in `api/routes/` (`parcels`, `landbank`, `search`, `analytics`). Queries Postgres/PostGIS via `api/db.py` (psycopg2 connection pool).
- **Database**: Postgres + PostGIS. Schema in `db/migrations/`, applied with `db/migrate.py` (a minimal migration runner — no Alembic dependency). Seed data loaded with `db/seed.py`.
- **Frontend**: `apps/web/` — Vite + React + TypeScript SPA. Pages under `src/pages/`, routes in `src/router/AppRouter.tsx`.
- Root `App.jsx` + root `package.json` are a separate, legitimate React Native mobile app — not part of the web app, left as-is.
- The repo went through three rounds of cleanup to remove leftover duplicate/dead code from earlier automation runs: parallel API/frontend attempts (`apps/landbank/`, `apps/api/`, `src/`, `tools/`), backup snapshots (`backend.orig_*/`, `services.orig_*/`, `scripts.orig_*/`, `tests.orig_*/`, `backups/`), a fully duplicated nested repo copy, three 236MB zip/tar/7z archives, duplicate infra-as-code (`infra/`, `k8s/`, `deployment/k8s/`, `deployment/.github/`), decoy Dockerfiles, and various one-off scripts/logs/empty stub files. `helm/` and `ops/` were kept — both are referenced by the live CI workflows in `.github/workflows/`.

## Run locally

### 1. Database

```bash
cd housing-ecosystem
cp .env.example .env          # adjust if needed
docker compose up -d db
```

This starts a `postgis/postgis:16-3.4` container on `localhost:5432` (credentials from `.env`, default `housing`/`housing`/`housing`).

Then apply the schema and load sample data:

```bash
export DATABASE_URL=postgresql://housing:housing@localhost:5432/housing
python3 db/migrate.py
python3 db/seed.py
```

`db/migrate.py` runs every `.sql` file in `db/migrations/` that hasn't already been applied (tracked in a `schema_migrations` table), so it's safe to re-run. `db/seed.py` upserts from `pipeline/config/statewide_landbank_dataset.json`, so re-running it is also safe.

Schema: `owners`, `zoning_codes`, `parcels` (geometry column + GIST spatial index, FKs to owners/zoning), `landbank_entries` (1:1 with parcels), and a not-yet-used `infrastructure` table for future road/utility layers.

### 2. Backend

```bash
python3 -m venv .venv-linux
source .venv-linux/bin/activate
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql://housing:housing@localhost:5432/housing
uvicorn api.server:app --reload --port 8000
```

Or run the whole backend + db via `docker compose up` (builds `api` from `deployment/api/Dockerfile`, waits for `db` to be healthy, port `8000`).

Endpoints:
- `GET /parcels?page=1&limit=25&county=Wayne&zoning_code=R1` — paginated, filterable parcel list
- `GET /parcels/{parcel_id}` — single parcel
- `GET /parcels/county/{county}` — parcels by county
- `GET /landbank/available`, `/landbank/program/{program}`
- `GET /search/?q=...` — matches parcel id, address, owner, land bank program/status
- `GET /analytics/counts`, `/analytics/summary`

### 3. Frontend

```bash
cd apps/web
npm install
npm run dev
```

Visit `http://localhost:5173/parcels` — fetches from the backend via the Vite dev proxy (`/api/* → http://localhost:8000`).

## Known gaps / next steps

1. **No real parcel data.** `pipeline/config/statewide_landbank_dataset.json` was a placeholder (`# placeholder`, not valid JSON) and has been replaced with **60 synthetic sample records** for local dev only, seeded as Point geometries (not real parcel polygons). The scraper pipeline in `pipeline/agents/` and `data/listings.db` (260k rows) never captured real address/price/status data — all scraped fields are null. Real ingestion needs to be fixed before this data is usable, and real parcel boundaries (polygons, not points) should replace the synthetic points.
2. **No full-stack `docker compose up`.** The root `docker-compose.yml` covers `db` + `api`; there's no frontend container or reverse proxy yet, so `apps/web` still runs via `npm run dev` separately. `deployment/docker-compose.yml`'s broken build context has been fixed, but it's a separate (production-style) compose file, not meant for local dev.
3. **Frontend pages are mostly stubs** (`Search`, `PropertyDetail`, `AdminDashboard`, `Login`, `Register` render placeholder text only). Only `/parcels` actually fetches and displays data, with a Leaflet map + table.
4. **No auth enforced** — `AuthGuard` exists and gates `/admin` client-side only; there's no backend authentication/authorization at all, and no `owners`/`users` distinction yet.
5. **`infrastructure` table exists but is unused** — no ingestion or endpoints target it yet.
6. **Not verified against a live database.** This backend/DB rewrite was done in a network-isolated environment without Docker or Postgres access, so it's been validated by static review (syntax, schema references, query logic) but not by actually running migrations + seed + queries end to end. Worth a first-run sanity check before relying on it.
