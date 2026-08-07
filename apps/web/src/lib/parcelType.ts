import { Parcel } from './api';

export type ParcelType = 'residential' | 'commercial' | 'landbank' | 'distressed';

// Matches apps/web/tailwind.config.cjs's `parcel.*` color tokens exactly
// — the single source of truth both ClusterPillIcon and ZoningBadge pull
// from, so the map and table can never show a parcel in two different
// colors.
export const PARCEL_TYPE_COLORS: Record<ParcelType, string> = {
  residential: '#378ADD',
  commercial: '#7F77DD',
  landbank: '#639922',
  distressed: '#BA7517',
};

export const PARCEL_TYPE_LABELS: Record<ParcelType, string> = {
  residential: 'Residential vacant',
  commercial: 'Commercial vacant',
  landbank: 'Land bank inventory',
  distressed: 'Distressed / tax-reverted',
};

// v1 derivation rule (docs/modern-ui-specification.md section 9 / GROUP
// 7.2 of the implementation plan) — APPROXIMATE, not an authoritative tax
// record. `parcels.tax_status` (added by db/migrations — see
// db/migrations/0008_parcel_tax_status.sql) is not yet populated from a
// real county tax-reversion feed, so this still infers "distressed" from
// existing landbank/assessed_value fields rather than from tax_status
// directly. Once a real tax_status value is populated for a parcel,
// prefer that over this heuristic (see the tax_status check below, which
// takes priority when available and not "unknown").
const DISTRESSED_VALUE_THRESHOLD = 5000;

export function categorizeParcel(parcel: Parcel): ParcelType {
  const status = parcel.tax_status;
  if (status === 'distressed') return 'distressed';

  const landbankStatus = parcel.landbank?.status?.toLowerCase();
  const landbankProgram = parcel.landbank?.program?.toLowerCase();

  if (
    landbankStatus === 'tax-reverted' ||
    landbankProgram === 'foreclosure' ||
    (parcel.assessed_value != null && parcel.assessed_value < DISTRESSED_VALUE_THRESHOLD)
  ) {
    return 'distressed';
  }

  if (parcel.landbank) return 'landbank';

  const zoning = (parcel.zoning_code || '').toUpperCase();
  if (zoning.startsWith('C') || zoning.includes('COM')) return 'commercial';

  return 'residential';
}

/** Dominant category among a group of parcels (e.g. a map cluster) — most frequent category wins, ties broken by the fixed priority order below. */
export function dominantParcelType(parcels: Parcel[]): ParcelType {
  const counts: Record<ParcelType, number> = { residential: 0, commercial: 0, landbank: 0, distressed: 0 };
  for (const p of parcels) counts[categorizeParcel(p)] += 1;

  const priority: ParcelType[] = ['distressed', 'landbank', 'commercial', 'residential'];
  let best: ParcelType = 'residential';
  let bestCount = -1;
  for (const type of priority) {
    if (counts[type] > bestCount) {
      best = type;
      bestCount = counts[type];
    }
  }
  return best;
}
