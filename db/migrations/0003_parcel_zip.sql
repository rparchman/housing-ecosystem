-- Adds a ZIP code column to parcels so listings can be filtered by postal
-- code. Not populated by earlier migrations/seed data — address was stored
-- as a single free-text string with no separate zip field. Real ingestion
-- (pipeline/ingestion/parcel_normalizer.py) now maps common ZIP column
-- aliases (ZIP/ZIPCODE/POSTAL/POSTALCODE) from source data going forward;
-- existing rows will have NULL zip until re-imported or backfilled.

ALTER TABLE parcels ADD COLUMN IF NOT EXISTS zip TEXT;

CREATE INDEX IF NOT EXISTS idx_parcels_zip ON parcels (zip);
