-- Backs the County Update Automation Agent's delta detection
-- (county_agent/delta.py). Nothing in the codebase before this hashed a
-- parcel's geometry/attributes to detect real change between ingestion
-- runs — db/seed.py's "stale row" cleanup only checks set membership
-- (is this id still in the current dataset at all), and
-- pipeline/ingestion/dedup.py only collapses duplicate ids within a
-- single batch. Neither tells you whether a specific parcel's data
-- actually changed since the last run, which is what content_hash is for:
-- the agent computes a sha256 over each normalized record's
-- geometry + attribute fields, compares it to the stored value, and only
-- writes (and counts as "updated") rows whose hash actually differs.
--
-- Nullable and additive — existing rows backfill as NULL (meaning
-- "unknown/never hashed yet"), which county_agent.delta treats as
-- "changed" on first encounter so every row gets a real hash on its next
-- ingestion pass. This does not change any existing read path.

ALTER TABLE parcels ADD COLUMN IF NOT EXISTS content_hash TEXT;

COMMENT ON COLUMN parcels.content_hash IS
    'sha256 of the normalized geometry+attributes as of the last county_agent write, used for delta detection. NULL means never hashed by county_agent (e.g. rows written by db/seed.py or POST /ingestion/bulk-import instead).';
