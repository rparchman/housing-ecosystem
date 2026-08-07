import React, { useState } from 'react';
import { ChevronDown, ChevronUp } from 'lucide-react';
import { PARCEL_TYPE_COLORS, PARCEL_TYPE_LABELS, ParcelType } from '../../lib/parcelType';

/**
 * Floating collapsible legend, styled after the "Property Types" reference
 * panel the user shared (blue header bar, chevron toggle, colored-dot rows
 * under a "Properties by classification" subheading). Deliberately keeps
 * our real 4 categories (Residential/Commercial/Land bank/Distressed) from
 * categorizeParcel() rather than the reference's 10-category vacant/
 * improved x residential/commercial/industrial/agricultural breakdown —
 * we don't have vacant-vs-improved or industrial/agricultural data on any
 * parcel, so faking those categories would be worse than not having them.
 * Positioned absolutely inside the map's relative wrapper (Parcels.tsx),
 * with a z-index high enough to sit above Leaflet's own panes.
 */
export const MapLegendPanel: React.FC = () => {
  const [open, setOpen] = useState(true);

  return (
    <div className="absolute top-3 right-3 z-[1000] w-56 rounded-lg shadow-lg overflow-hidden border border-surface-200 bg-card">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="w-full flex items-center justify-between px-3 py-2.5 bg-brand-600 text-white text-sm font-semibold transition-colors duration-150 hover:bg-brand-500"
      >
        Property Types
        {open ? <ChevronUp size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}
      </button>
      {open && (
        <div className="p-3">
          <div className="text-[11px] font-medium text-ink-muted uppercase tracking-wide mb-2">
            Properties by classification
          </div>
          <ul className="flex flex-col gap-2">
            {(Object.keys(PARCEL_TYPE_LABELS) as ParcelType[]).map((type) => (
              <li key={type} className="flex items-center gap-2 text-sm text-ink">
                <span
                  className="w-3.5 h-3.5 rounded-full inline-block flex-shrink-0"
                  style={{ background: PARCEL_TYPE_COLORS[type] }}
                  aria-hidden="true"
                />
                {PARCEL_TYPE_LABELS[type]}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
};
