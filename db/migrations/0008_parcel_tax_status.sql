-- Backs the frontend's categorizeParcel()/tax-status display work
-- (apps/web/src/lib/parcelType.ts, ParcelDetailPanel.tsx's Overview tab)
-- — both were built against this column ahead of the migration actually
-- existing (documented as a known gap at the time in lib/api.ts's
-- comment on Parcel.tax_status). This is that migration, filling in the
-- gap those comments already pointed at.
--
-- Nullable and additive, same pattern as content_hash
-- (0007_parcel_content_hash.sql) — existing rows backfill to 'unknown'
-- rather than NULL, since 'unknown' is itself a valid, meaningful value
-- in the allowed set below (distinct from "this column doesn't apply"),
-- and the frontend's TaxStatus type already treats missing/'unknown' the
-- same way either way.
--
-- No real county tax-reversion feed populates this yet — every existing
-- row backfills to 'unknown', and nothing in county_agent's ingestion
-- pipeline sets a different value on write today. categorizeParcel()'s
-- distressed heuristic therefore still falls through to its
-- landbank-status/assessed-value inference for every parcel currently in
-- the database; this column only starts actually driving that
-- classification once something writes a real 'current'/'delinquent'/
-- 'distressed' value to it.

DO $$ BEGIN
    CREATE TYPE parcel_tax_status AS ENUM ('current', 'delinquent', 'distressed', 'unknown');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

ALTER TABLE parcels ADD COLUMN IF NOT EXISTS tax_status parcel_tax_status NOT NULL DEFAULT 'unknown';

COMMENT ON COLUMN parcels.tax_status IS
    'Tax reversion/delinquency status. Defaults to ''unknown'' — not yet populated from a real county tax feed by any ingestion path (county_agent or otherwise). Drives apps/web/src/lib/parcelType.ts:categorizeParcel() once populated.';
