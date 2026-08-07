import React, { useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { PARCEL_TYPE_LABELS, ParcelType } from '../../lib/parcelType';

export interface AdvancedFilterValues {
  zoningCode: string;
  landbankStatus: string;
  parcelType: string;
}

/**
 * Collapsible advanced-filters section (docs/modern-ui-specification.md
 * section 5 / GROUP 4.3). Zoning and land bank status are real backend
 * filters (api/routes/parcels.py's `zoning_code` param already existed;
 * `landbank_status` was added alongside this). Parcel type is NOT sent to
 * the backend — it's the frontend-only categorizeParcel() heuristic
 * (lib/parcelType.ts), so it's applied client-side to whatever page of
 * results the backend returns, same as every other derived-not-stored
 * value in this app.
 */
export const AdvancedFiltersPanel: React.FC<{
  values: AdvancedFilterValues;
  onChange: (values: AdvancedFilterValues) => void;
  zoningOptions: string[];
  landbankStatusOptions: string[];
}> = ({ values, onChange, zoningOptions, landbankStatusOptions }) => {
  const [open, setOpen] = useState(false);

  return (
    <div className="mt-2 border-t border-surface-200 pt-2">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex items-center gap-1.5 text-sm font-medium text-ink hover:text-brand-500 transition-colors duration-150"
      >
        <ChevronDown size={14} className={`transition-transform duration-150 ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
        Advanced filters
      </button>

      {open && (
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 mt-2">
          <div>
            <label className="block text-xs font-medium text-ink-muted mb-1">Zoning</label>
            <select
              className="border border-surface-200 rounded-lg px-2 py-1.5 w-full transition-colors duration-150 focus:border-brand-500"
              value={values.zoningCode}
              onChange={(e) => onChange({ ...values, zoningCode: e.target.value })}
            >
              <option value="">All</option>
              {zoningOptions.map((z) => (
                <option key={z} value={z}>{z}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-ink-muted mb-1">Land bank status</label>
            <select
              className="border border-surface-200 rounded-lg px-2 py-1.5 w-full transition-colors duration-150 focus:border-brand-500"
              value={values.landbankStatus}
              onChange={(e) => onChange({ ...values, landbankStatus: e.target.value })}
            >
              <option value="">All</option>
              {landbankStatusOptions.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-ink-muted mb-1">Parcel type</label>
            <select
              className="border border-surface-200 rounded-lg px-2 py-1.5 w-full transition-colors duration-150 focus:border-brand-500"
              value={values.parcelType}
              onChange={(e) => onChange({ ...values, parcelType: e.target.value })}
            >
              <option value="">All</option>
              {(Object.keys(PARCEL_TYPE_LABELS) as ParcelType[]).map((t) => (
                <option key={t} value={t}>{PARCEL_TYPE_LABELS[t]}</option>
              ))}
            </select>
          </div>
        </div>
      )}
    </div>
  );
};
