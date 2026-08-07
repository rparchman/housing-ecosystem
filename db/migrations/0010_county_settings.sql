-- Per-county configuration.
--
-- Every land bank in Michigan operates under the same enabling act and then
-- diverges completely in practice: different offer windows, different
-- programs offered, different notification routing, different public contact
-- details. Hardcoding one set of rules means either every county gets
-- Wayne's policy or the codebase grows a county conditional per feature.
--
-- Typed columns rather than a key/value bag. A settings table of
-- (key TEXT, value TEXT) rows cannot express "this must be between 1 and 365
-- days", so every read site has to re-parse and re-validate, and one bad
-- write silently breaks a scheduler job at 7am. Constraints belong in the
-- schema.
--
-- The row is optional: api/county_settings.py supplies the same defaults
-- declared here, so a county with no row behaves identically to a county
-- with an untouched one. That means this migration changes no behaviour on
-- its own.

CREATE TABLE IF NOT EXISTS county_settings (
    county                        TEXT PRIMARY KEY,

    -- Public portal presentation
    contact_name                  TEXT,
    contact_email                 TEXT,
    contact_phone                 TEXT,
    portal_notice                 TEXT,  -- banner shown to applicants, e.g. "Offices closed Dec 24-26"

    -- Disposition workflow policy
    offer_deadline_days           INTEGER NOT NULL DEFAULT 21
        CHECK (offer_deadline_days BETWEEN 1 AND 365),
    require_score_before_approval BOOLEAN NOT NULL DEFAULT false,
    enabled_programs              TEXT[]  NOT NULL
        DEFAULT ARRAY['side_lot', 'standard_sale', 'rfp', 'demolition'],

    -- Scheduler alert thresholds (scheduler/reminder_jobs.py)
    offer_deadline_reminder_days  INTEGER NOT NULL DEFAULT 3
        CHECK (offer_deadline_reminder_days BETWEEN 1 AND 90),
    inspection_reminder_days      INTEGER NOT NULL DEFAULT 1
        CHECK (inspection_reminder_days BETWEEN 1 AND 90),
    document_expiry_warning_days  INTEGER NOT NULL DEFAULT 7
        CHECK (document_expiry_warning_days BETWEEN 1 AND 365),
    alert_email                   TEXT,

    updated_by                    INTEGER REFERENCES users(id),
    updated_at                    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- County names arrive from several sources (scrapers, GIS, hand entry) with
-- inconsistent casing. Everything else in this schema compares county with
-- lower(), so a case-insensitive unique index keeps 'Wayne' and 'wayne' from
-- becoming two configurations that silently disagree.
CREATE UNIQUE INDEX IF NOT EXISTS idx_county_settings_county_lower
    ON county_settings (lower(county));
