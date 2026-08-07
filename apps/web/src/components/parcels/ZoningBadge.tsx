import React from 'react';
import { Parcel } from '../../lib/api';
import { categorizeParcel, PARCEL_TYPE_COLORS, PARCEL_TYPE_LABELS } from '../../lib/parcelType';

/**
 * Colors the zoning cell using the same categorizeParcel() heuristic that
 * drives the map dots/cluster pills (docs/modern-ui-specification.md
 * GROUP 5.3: "matching map cluster colors") — one source of truth for
 * what color a parcel is, rather than a second zoning-code-specific
 * color mapping that could drift out of sync with the map.
 */
export const ZoningBadge: React.FC<{ parcel: Parcel }> = ({ parcel }) => {
  const type = categorizeParcel(parcel);
  const color = PARCEL_TYPE_COLORS[type];

  return (
    <span
      className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs font-medium"
      style={{ backgroundColor: `${color}1A`, color }}
      title={PARCEL_TYPE_LABELS[type]}
    >
      <span className="w-1.5 h-1.5 rounded-full inline-block" style={{ background: color }} aria-hidden="true" />
      {parcel.zoning_code || '—'}
    </span>
  );
};
