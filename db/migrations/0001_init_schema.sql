-- Initial schema for Housing Ecosystem
-- Owners, zoning, parcels (spatial), landbank entries, infrastructure.

CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS owners (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    email       TEXT,
    phone       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS zoning_codes (
    code        TEXT PRIMARY KEY,
    description TEXT
);

CREATE TABLE IF NOT EXISTS parcels (
    id              TEXT PRIMARY KEY,              -- parcel_id, e.g. "17-125-859-381"
    county          TEXT NOT NULL,
    address         TEXT,
    owner_id        INTEGER REFERENCES owners(id) ON DELETE SET NULL,
    zoning_code     TEXT REFERENCES zoning_codes(code) ON DELETE SET NULL,
    area_sqft       NUMERIC,
    assessed_value  NUMERIC,
    geom            geometry(Geometry, 4326),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_parcels_geom ON parcels USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_parcels_county ON parcels (county);
CREATE INDEX IF NOT EXISTS idx_parcels_zoning_code ON parcels (zoning_code);
CREATE INDEX IF NOT EXISTS idx_parcels_owner_id ON parcels (owner_id);

CREATE TABLE IF NOT EXISTS landbank_entries (
    id          SERIAL PRIMARY KEY,
    parcel_id   TEXT NOT NULL UNIQUE REFERENCES parcels(id) ON DELETE CASCADE,
    program     TEXT NOT NULL,   -- e.g. demo, rehab, auction
    status      TEXT NOT NULL,   -- e.g. available, pending, sold
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_landbank_program ON landbank_entries (program);
CREATE INDEX IF NOT EXISTS idx_landbank_status ON landbank_entries (status);

-- Infrastructure layer (roads, water/sewer mains, etc.) — not yet wired to
-- any API endpoint; schema exists so ingestion can target it later.
CREATE TABLE IF NOT EXISTS infrastructure (
    id          SERIAL PRIMARY KEY,
    type        TEXT NOT NULL,
    name        TEXT,
    county      TEXT,
    geom        geometry(Geometry, 4326),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_infrastructure_geom ON infrastructure USING GIST (geom);
