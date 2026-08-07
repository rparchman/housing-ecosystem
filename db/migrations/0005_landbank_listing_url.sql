-- Public search-page URL for the land bank source a listing came from
-- (e.g. https://public-wclb.epropertyplus.com/properties). Used as a
-- fallback link to the original listing on the land bank's own site when
-- there's no photo_url to display -- see pipeline/scrapers/
-- epropertyplus_base.py for where this is populated.

ALTER TABLE landbank_entries ADD COLUMN IF NOT EXISTS listing_url TEXT;
