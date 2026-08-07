import React from 'react';
import { ChevronUp, ChevronDown, ChevronsUpDown } from 'lucide-react';
import { Parcel } from '../../lib/api';
import { CameraIcon } from '../icons/CameraIcon';
import { ZoningBadge } from './ZoningBadge';
import { useParcelPanelStore } from '../../state/parcelPanelStore';

type SortableColumn = 'price' | 'county' | 'address';

const COLUMN_SORT_VALUES: Record<SortableColumn, { asc: string; desc?: string }> = {
  price: { asc: 'price_asc', desc: 'price_desc' },
  county: { asc: 'county_asc' },
  address: { asc: 'address_asc' },
};

/**
 * Extracted from Parcels.tsx (docs/modern-ui-specification.md GROUP 5).
 * Only price/county/address are sortable via header click — these are the
 * only three the backend's SORT_OPTIONS allow-list actually supports
 * (api/routes/parcels.py); every other column stays a plain header.
 */
export const ParcelTable: React.FC<{
  parcels: Parcel[];
  sort: string;
  onSortChange: (sort: string) => void;
}> = ({ parcels, sort, onSortChange }) => {
  const openParcelPanel = useParcelPanelStore((s) => s.open);

  const toggleSort = (column: SortableColumn) => {
    const { asc, desc } = COLUMN_SORT_VALUES[column];
    if (sort === asc) {
      onSortChange(desc ?? '');
    } else if (desc && sort === desc) {
      onSortChange('');
    } else {
      onSortChange(asc);
    }
  };

  const SortHeader: React.FC<{ column: SortableColumn; label: string }> = ({ column, label }) => {
    const { asc, desc } = COLUMN_SORT_VALUES[column];
    const isAsc = sort === asc;
    const isDesc = desc != null && sort === desc;
    return (
      // aria-sort belongs on the column header, NOT on the button inside it.
      // It is only valid on an element with role columnheader/rowheader, so
      // on the <button> it was silently ignored and sort state was never
      // announced. Moving it up one element is the whole fix.
      <th className="p-2" scope="col" aria-sort={isAsc ? 'ascending' : isDesc ? 'descending' : 'none'}>
        <button
          type="button"
          onClick={() => toggleSort(column)}
          className="flex items-center gap-1 font-semibold hover:text-brand-500 transition-colors duration-150"
        >
          {label}
          {isAsc ? (
            <ChevronUp size={14} aria-hidden="true" />
          ) : isDesc ? (
            <ChevronDown size={14} aria-hidden="true" />
          ) : (
            <ChevronsUpDown size={14} className="text-ink-subtle" aria-hidden="true" />
          )}
        </button>
      </th>
    );
  };

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm border-collapse">
        <thead>
          <tr className="text-left border-b border-surface-200">
            <th className="p-2">Photos</th>
            <th className="p-2">Parcel ID</th>
            <SortHeader column="county" label="County" />
            <SortHeader column="address" label="Address" />
            <th className="p-2">ZIP</th>
            <th className="p-2">Zoning</th>
            <th className="p-2">Description</th>
            <SortHeader column="price" label="Assessed Value" />
            <th className="p-2" />
          </tr>
        </thead>
        <tbody>
          {parcels.map((p, i) => (
            <tr
              key={p.parcel_id}
              className={`border-b border-surface-200 hover:bg-brand-50 transition-colors duration-150 ${
                i % 2 === 1 ? 'bg-surface-100' : 'bg-card'
              }`}
            >
              <td className="p-2">
                {p.landbank?.listing_url ? (
                  <a
                    href={p.landbank.listing_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="w-16 h-16 bg-canvas rounded flex flex-col items-center justify-center gap-0.5 text-xs text-brand-500 underline text-center leading-tight p-1"
                  >
                    <CameraIcon className="w-4 h-4" />
                    View photos
                  </a>
                ) : (
                  <div className="w-16 h-16 bg-canvas rounded flex items-center justify-center text-xs text-ink-subtle">
                    N/A
                  </div>
                )}
              </td>
              <td className="p-2">{p.parcel_id}</td>
              <td className="p-2">{p.county}</td>
              <td className="p-2">{p.address}</td>
              <td className="p-2">{p.zip || '—'}</td>
              <td className="p-2">
                <ZoningBadge parcel={p} />
              </td>
              <td className="p-2">{p.landbank?.program || '—'}</td>
              <td className="p-2">{p.assessed_value != null ? `$${p.assessed_value.toLocaleString()}` : '—'}</td>
              <td className="p-2">
                {/* Opens ParcelDetailPanel (mounted in AppShell.tsx)
                    instead of navigating to the routed PropertyDetail
                    page — see ParcelDetailPanel.tsx's module docstring
                    on why the route itself stays intact for deep links. */}
                <button
                  type="button"
                  onClick={() => openParcelPanel(p.parcel_id)}
                  className="text-brand-500 hover:text-brand-600 font-medium whitespace-nowrap transition-colors duration-150"
                >
                  View parcel &rarr;
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};
