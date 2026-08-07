-- Backs the Marketing & Outreach Agent (marketing_agent/). Nothing in the
-- schema before this represented outreach to OTHER counties considering
-- adopting this land bank platform — every existing table (parcels,
-- landbank_entries, offers, dispositions, ...) is about operating a
-- SINGLE land bank's own inventory, not sales/marketing to prospective
-- county customers. This is a genuinely new, small CRM: contacts at
-- prospective counties, and a timestamped engagement log per contact
-- (segment/tier is a plain text field the agent sets — no fixed enum,
-- since segmentation rules are expected to evolve without a migration
-- each time).

CREATE TABLE IF NOT EXISTS county_outreach_contacts (
    id            SERIAL PRIMARY KEY,
    county        TEXT NOT NULL,
    contact_name  TEXT,
    contact_email TEXT,
    contact_phone TEXT,
    segment       TEXT,               -- e.g. 'high_parcel_count', 'no_landbank_software', 'cold'
    notes         TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (county, contact_email)
);

CREATE INDEX IF NOT EXISTS idx_county_outreach_contacts_county ON county_outreach_contacts (county);
CREATE INDEX IF NOT EXISTS idx_county_outreach_contacts_segment ON county_outreach_contacts (segment);

DO $$ BEGIN
    CREATE TYPE outreach_event_type AS ENUM (
        'email_sent', 'email_opened', 'demo_scheduled', 'demo_completed', 'follow_up_sent', 'note'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE TABLE IF NOT EXISTS county_outreach_events (
    id          SERIAL PRIMARY KEY,
    contact_id  INTEGER NOT NULL REFERENCES county_outreach_contacts(id) ON DELETE CASCADE,
    event_type  outreach_event_type NOT NULL,
    detail      TEXT,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_county_outreach_events_contact_id ON county_outreach_events (contact_id);
CREATE INDEX IF NOT EXISTS idx_county_outreach_events_type ON county_outreach_events (event_type);
