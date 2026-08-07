import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv

# BEFORE any api.* import. Several modules read configuration at import time
# (api.auth captures JWT_SECRET, api.db reads DATABASE_URL), so loading .env
# after those imports means they capture None and the failure surfaces later
# as a 500 from an unrelated-looking endpoint. DATABASE_URL masked this
# because ops/dev-shell.ps1 exports it into the real environment; JWT_SECRET
# lives only in .env, so login was the endpoint that broke.
load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes import (
    parcels, landbank, search, analytics, auth, acquisitions, offers, ingestion,
    inspections, violations, documents, health, reports, settings,
)
from api.observability import RequestContextMiddleware, configure_logging
# `auth` alone would collide with api.routes.auth imported above.
from api import auth as auth_core, db

# Before anything else logs, so startup messages are structured too.
configure_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Fail at startup, not at the first login. A missing JWT_SECRET makes the
    # API unusable, so it should refuse to come up rather than serve traffic
    # that 500s on authentication - the same misconfiguration is far cheaper
    # to diagnose from a startup crash than from an opaque 500.
    auth_core.check_auth_config()
    db.init_pool()
    try:
        yield
    finally:
        db.close_pool()


app = FastAPI(
    title="Michigan Housing Ecosystem API",
    version="1.0.0",
    description="Statewide parcel + land bank intelligence API",
    lifespan=lifespan,
)

# CORS: explicit allow-list rather than relying on FastAPI's default
# (which is "no CORS headers at all," i.e. every cross-origin browser
# request silently fails preflight). In production the Helm ingress
# serves the web app and the API from the same host under /api (see
# helm/housing-ecosystem/templates/ingress.yaml), so this middleware
# never actually fires there — same-origin requests skip CORS entirely.
# It matters locally, where the Vite dev server (localhost:5173) calls
# the API on a different port (localhost:8000), and it matters for any
# future deployment that does split web/API onto separate origins.
#
# ALLOWED_ORIGINS is a comma-separated list; unset it defaults to the
# local dev origins only — nothing is allowed by accident.
_default_origins = "http://localhost:5173,http://localhost:3000"
allowed_origins = [
    origin.strip()
    for origin in os.environ.get("ALLOWED_ORIGINS", _default_origins).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Added after CORS, which means it runs OUTSIDE it: Starlette applies
# middleware in reverse registration order, so this wraps the CORS layer and
# therefore times and logs the complete request, including preflight
# handling. Registering it first would leave OPTIONS requests unmeasured.
app.add_middleware(RequestContextMiddleware)

# Register routes
# Ops endpoints at the root, no prefix: probe URLs shouldn't move when the
# API's routing changes, and /metrics is where every scraper expects it.
app.include_router(health.router)
app.include_router(auth.router, prefix="/auth", tags=["Auth"])
app.include_router(parcels.router, prefix="/parcels", tags=["Parcels"])
app.include_router(acquisitions.router, prefix="/parcels", tags=["Acquisitions"])
app.include_router(offers.router, prefix="/parcels", tags=["Offers / Disposition Workflow"])
app.include_router(landbank.router, prefix="/landbank", tags=["Land Bank"])
app.include_router(search.router, prefix="/search", tags=["Search"])
app.include_router(analytics.router, prefix="/analytics", tags=["Analytics"])
app.include_router(ingestion.router, prefix="/ingestion", tags=["GIS Ingestion"])
# Parcel-lifecycle resources. Mounted at their own top-level prefixes rather
# than under /parcels/{id}/... so they never compete with GET /parcels/{id}
# for a path segment, and so a listing can span parcels (an inspector's whole
# week, every open violation in a county) without inventing a second route.
app.include_router(inspections.router, prefix="/inspections", tags=["Inspections"])
app.include_router(violations.router, prefix="/violations", tags=["Violations"])
app.include_router(documents.router, prefix="/documents", tags=["Documents"])
app.include_router(reports.router, prefix="/reports", tags=["Reports"])
app.include_router(settings.router, prefix="/settings", tags=["Settings"])
