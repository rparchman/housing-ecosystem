-- Adds a photo URL to land bank entries. Several Michigan land banks run
-- on ePropertyPlus, which publishes a public listing photo per property
-- (pipeline/scrapers/epropertyplus_base.py resolves the public-safe URL).
-- We store the URL only (hotlinking the land bank's own publicly-served
-- image), not the image bytes -- no object storage exists in this app yet.

ALTER TABLE landbank_entries ADD COLUMN IF NOT EXISTS photo_url TEXT;
