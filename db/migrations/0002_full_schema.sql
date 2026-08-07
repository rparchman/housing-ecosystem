-- Full Land Bank schema: auth/RBAC, acquisitions, dispositions, offers,
-- inspections, violations, utilities, documents, audit log.
-- Builds on 0001_init_schema.sql (owners, zoning_codes, parcels,
-- landbank_entries, infrastructure).

-- ---------------------------------------------------------------------
-- Auth / RBAC
-- ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS roles (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,   -- public, staff, director, admin
    description TEXT
);

INSERT INTO roles (name, description) VALUES
    ('public',   'Unauthenticated / applicant-level access — can browse parcels and submit offers/applications.'),
    ('staff',    'Land bank staff — can manage parcels, review offers, schedule inspections.'),
    ('director', 'Approves dispositions/offers above staff authority.'),
    ('admin',    'Full access, including user management and bulk import.')
ON CONFLICT (name) DO NOTHING;

CREATE TABLE IF NOT EXISTS users (
    id            SERIAL PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name     TEXT,
    role_id       INTEGER NOT NULL REFERENCES roles(id),
    is_active     BOOLEAN NOT NULL DEFAULT true,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_users_role_id ON users (role_id);

-- ---------------------------------------------------------------------
-- Parcel lifecycle status (replaces the ad hoc landbank_entries.status
-- free-text field with the 7-state model from the product spec — kept as
-- an additional column on parcels rather than a breaking change to
-- landbank_entries, which is left alone).
-- ---------------------------------------------------------------------

DO $$ BEGIN
    CREATE TYPE parcel_status AS ENUM (
        'available',
        'under_review',
        'pending_sale',
        'sold',
        'demolition_candidate',
        'rehab_candidate',
        'side_lot_eligible'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

ALTER TABLE parcels ADD COLUMN IF NOT EXISTS status parcel_status NOT NULL DEFAULT 'available';
CREATE INDEX IF NOT EXISTS idx_parcels_status ON parcels (status);

-- ---------------------------------------------------------------------
-- Acquisitions
-- ---------------------------------------------------------------------

DO $$ BEGIN
    CREATE TYPE acquisition_source AS ENUM ('tax_foreclosure', 'donation', 'purchase');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE TABLE IF NOT EXISTS acquisitions (
    id              SERIAL PRIMARY KEY,
    parcel_id       TEXT NOT NULL REFERENCES parcels(id) ON DELETE CASCADE,
    source          acquisition_source NOT NULL,
    acquired_date   DATE NOT NULL,
    cost            NUMERIC(12, 2),
    notes           TEXT,
    created_by      INTEGER REFERENCES users(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_acquisitions_parcel_id ON acquisitions (parcel_id);

-- ---------------------------------------------------------------------
-- Dispositions (the umbrella case for selling/transferring a parcel —
-- offers below belong to a disposition)
-- ---------------------------------------------------------------------

DO $$ BEGIN
    CREATE TYPE disposition_type AS ENUM ('side_lot', 'standard_sale', 'rfp', 'demolition');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE disposition_status AS ENUM (
        'draft', 'in_review', 'approved', 'closed', 'cancelled'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE TABLE IF NOT EXISTS dispositions (
    id            SERIAL PRIMARY KEY,
    parcel_id     TEXT NOT NULL REFERENCES parcels(id) ON DELETE CASCADE,
    type          disposition_type NOT NULL,
    status        disposition_status NOT NULL DEFAULT 'draft',
    initiated_by  INTEGER REFERENCES users(id),
    approved_by   INTEGER REFERENCES users(id),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    closed_at     TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_dispositions_parcel_id ON dispositions (parcel_id);
CREATE INDEX IF NOT EXISTS idx_dispositions_status ON dispositions (status);

-- ---------------------------------------------------------------------
-- Offers
-- ---------------------------------------------------------------------

DO $$ BEGIN
    CREATE TYPE offer_status AS ENUM (
        'submitted', 'under_review', 'scored', 'approved', 'rejected', 'withdrawn'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE TABLE IF NOT EXISTS offers (
    id                SERIAL PRIMARY KEY,
    parcel_id         TEXT NOT NULL REFERENCES parcels(id) ON DELETE CASCADE,
    disposition_id    INTEGER REFERENCES dispositions(id) ON DELETE SET NULL,
    applicant_user_id INTEGER REFERENCES users(id),
    applicant_name    TEXT NOT NULL,
    applicant_email   TEXT NOT NULL,
    applicant_phone   TEXT,
    offer_amount      NUMERIC(12, 2),
    program           disposition_type NOT NULL,
    status            offer_status NOT NULL DEFAULT 'submitted',
    score             NUMERIC(5, 2),
    submitted_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_at        TIMESTAMPTZ,
    decided_by        INTEGER REFERENCES users(id),
    notes             TEXT,

    -- An offer deadline this parcel/disposition is subject to — used by
    -- the scheduler's offer-deadline reminder job.
    deadline_at       TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_offers_parcel_id ON offers (parcel_id);
CREATE INDEX IF NOT EXISTS idx_offers_disposition_id ON offers (disposition_id);
CREATE INDEX IF NOT EXISTS idx_offers_status ON offers (status);
CREATE INDEX IF NOT EXISTS idx_offers_applicant_user_id ON offers (applicant_user_id);

-- ---------------------------------------------------------------------
-- Inspections
-- ---------------------------------------------------------------------

DO $$ BEGIN
    CREATE TYPE inspection_status AS ENUM ('scheduled', 'completed', 'cancelled', 'missed');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE TABLE IF NOT EXISTS inspections (
    id              SERIAL PRIMARY KEY,
    parcel_id       TEXT NOT NULL REFERENCES parcels(id) ON DELETE CASCADE,
    scheduled_date  TIMESTAMPTZ NOT NULL,
    inspector_name  TEXT,
    status          inspection_status NOT NULL DEFAULT 'scheduled',
    findings        TEXT,
    created_by      INTEGER REFERENCES users(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_inspections_parcel_id ON inspections (parcel_id);
CREATE INDEX IF NOT EXISTS idx_inspections_scheduled_date ON inspections (scheduled_date);

-- ---------------------------------------------------------------------
-- Violations
-- ---------------------------------------------------------------------

DO $$ BEGIN
    CREATE TYPE violation_status AS ENUM ('open', 'resolved');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE TABLE IF NOT EXISTS violations (
    id            SERIAL PRIMARY KEY,
    parcel_id     TEXT NOT NULL REFERENCES parcels(id) ON DELETE CASCADE,
    code          TEXT,
    description   TEXT,
    status        violation_status NOT NULL DEFAULT 'open',
    reported_date DATE NOT NULL DEFAULT CURRENT_DATE,
    resolved_date DATE
);

CREATE INDEX IF NOT EXISTS idx_violations_parcel_id ON violations (parcel_id);
CREATE INDEX IF NOT EXISTS idx_violations_status ON violations (status);

-- ---------------------------------------------------------------------
-- Utilities
-- ---------------------------------------------------------------------

DO $$ BEGIN
    CREATE TYPE utility_type AS ENUM ('water', 'sewer', 'electric', 'gas');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE utility_status AS ENUM ('available', 'unavailable', 'unknown');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE TABLE IF NOT EXISTS utilities (
    id        SERIAL PRIMARY KEY,
    parcel_id TEXT NOT NULL REFERENCES parcels(id) ON DELETE CASCADE,
    type      utility_type NOT NULL,
    status    utility_status NOT NULL DEFAULT 'unknown',
    notes     TEXT,
    UNIQUE (parcel_id, type)
);

CREATE INDEX IF NOT EXISTS idx_utilities_parcel_id ON utilities (parcel_id);

-- ---------------------------------------------------------------------
-- Documents — polymorphic-ish via nullable FKs. A document attaches to
-- exactly one of parcel/offer/acquisition (enforced by the CHECK below);
-- this avoids a generic polymorphic-association table for what's
-- currently only three attachment targets.
-- ---------------------------------------------------------------------

DO $$ BEGIN
    CREATE TYPE document_type AS ENUM (
        'deed', 'title_report', 'inspection_report', 'survey', 'photo', 'other'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE TABLE IF NOT EXISTS documents (
    id             SERIAL PRIMARY KEY,
    parcel_id      TEXT REFERENCES parcels(id) ON DELETE CASCADE,
    offer_id       INTEGER REFERENCES offers(id) ON DELETE CASCADE,
    acquisition_id INTEGER REFERENCES acquisitions(id) ON DELETE CASCADE,
    type           document_type NOT NULL,
    filename       TEXT NOT NULL,
    storage_path   TEXT NOT NULL,  -- e.g. s3://bucket/key or local path
    uploaded_by    INTEGER REFERENCES users(id),
    uploaded_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at     TIMESTAMPTZ,    -- used by the doc-expiration alert job

    CONSTRAINT documents_single_parent CHECK (
        (parcel_id IS NOT NULL)::int
        + (offer_id IS NOT NULL)::int
        + (acquisition_id IS NOT NULL)::int
        = 1
    )
);

CREATE INDEX IF NOT EXISTS idx_documents_parcel_id ON documents (parcel_id);
CREATE INDEX IF NOT EXISTS idx_documents_offer_id ON documents (offer_id);
CREATE INDEX IF NOT EXISTS idx_documents_acquisition_id ON documents (acquisition_id);
CREATE INDEX IF NOT EXISTS idx_documents_expires_at ON documents (expires_at);

-- ---------------------------------------------------------------------
-- Audit log — generic, append-only. Application code is responsible for
-- writing rows here on create/update/delete of anything sensitive
-- (parcels, offers, dispositions, users). before/after store the changed
-- row as JSON so this doesn't need a column per table.
-- ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS audit_log (
    id             BIGSERIAL PRIMARY KEY,
    actor_user_id  INTEGER REFERENCES users(id),
    action         TEXT NOT NULL,       -- create, update, delete, approve, etc.
    entity_type    TEXT NOT NULL,       -- 'parcel', 'offer', 'disposition', ...
    entity_id      TEXT NOT NULL,
    before         JSONB,
    after          JSONB,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_audit_log_entity ON audit_log (entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_audit_log_actor ON audit_log (actor_user_id);
CREATE INDEX IF NOT EXISTS idx_audit_log_created_at ON audit_log (created_at);
