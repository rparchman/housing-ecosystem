import React, { useEffect, useRef, useState } from 'react';
import { X } from 'lucide-react';
import { fetchParcel, Parcel } from '../../lib/api';
import { useParcelPanelStore } from '../../state/parcelPanelStore';
import { LoadingState } from '../ui/Spinner';
import { CameraIcon } from '../icons/CameraIcon';
import { ZoningBadge } from './ZoningBadge';
import { OfferForm } from './OfferForm';

type TabKey = 'overview' | 'history' | 'workflow' | 'attachments';

const TABS: { key: TabKey; label: string }[] = [
  { key: 'overview', label: 'Overview' },
  { key: 'history', label: 'History' },
  { key: 'workflow', label: 'Workflow' },
  { key: 'attachments', label: 'Attachments' },
];

/**
 * Slide-out replacement for the routed PropertyDetail page
 * (docs/modern-ui-specification.md GROUP 6). The routed /property/:id
 * page (pages/PropertyDetail.tsx) is deliberately NOT deleted — the land
 * bank listing_url deep-links built earlier this project point straight
 * at that route, and it's the only thing that works for someone arriving
 * from an external link with no client-side app state yet. Inside the
 * app itself (map markers, GlobalSearch, the parcel table's "View
 * parcel" action), this panel is now what actually opens — see
 * ParcelTable.tsx and Parcels.tsx's map markers, both call
 * useParcelPanelStore().open() instead of navigating.
 *
 * Mounted once in AppShell.tsx (not per-page) so it's reachable from
 * every in-app route without each page needing to know about it.
 */
export const ParcelDetailPanel: React.FC = () => {
  const selectedParcelId = useParcelPanelStore((s) => s.selectedParcelId);
  const close = useParcelPanelStore((s) => s.close);

  const [parcel, setParcel] = useState<Parcel | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<TabKey>('overview');

  const open = selectedParcelId != null;

  useEffect(() => {
    if (!selectedParcelId) return;
    setTab('overview');
    setLoading(true);
    setError(null);
    setParcel(null);
    fetchParcel(selectedParcelId)
      .then(setParcel)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [selectedParcelId]);

  // Esc closes the panel, matching standard drawer/dialog behavior.
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, close]);

  const panelRef = useRef<HTMLElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const returnFocusRef = useRef<Element | null>(null);

  /**
   * The panel stays mounted at all times so it can slide in and out, which
   * creates two problems that `aria-modal` alone does not solve:
   *
   * 1. While closed it sits off-screen at translate-x-full, but its buttons
   *    and links are still in the tab order. A keyboard user tabbing through
   *    the parcel table would land inside an invisible panel with no way to
   *    tell where focus went.
   * 2. `aria-modal="true"` on a permanently-present element tells screen
   *    readers to ignore the rest of the page - even when the panel is
   *    closed.
   *
   * `inert` fixes both: it removes the subtree from the tab order AND the
   * accessibility tree. Set imperatively because React 18 has no typed
   * `inert` prop.
   */
  useEffect(() => {
    panelRef.current?.toggleAttribute('inert', !open);
  }, [open]);

  // Move focus in on open, and put it back where it was on close. Without
  // the restore, closing the panel drops focus to <body> and the next Tab
  // starts from the top of the page - which, in a 100-row table, means
  // finding your place again by hand.
  useEffect(() => {
    if (open) {
      returnFocusRef.current = document.activeElement;
      // After the mount/transition tick, or focus lands on a hidden element.
      const id = window.setTimeout(() => closeButtonRef.current?.focus(), 50);
      return () => window.clearTimeout(id);
    }
    const previous = returnFocusRef.current;
    if (previous instanceof HTMLElement && document.contains(previous)) {
      previous.focus();
    }
    returnFocusRef.current = null;
  }, [open]);

  return (
    <>
      {/* Backdrop — click to close, same as the mobile nav drawer pattern
          in AppShell.tsx. Fades with the panel via opacity transition. */}
      <div
        className={`fixed inset-0 bg-black/30 z-[1999] transition-opacity duration-300 ${
          open ? 'opacity-100' : 'opacity-0 pointer-events-none'
        }`}
        onClick={close}
        aria-hidden="true"
      />

      <aside
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label={parcel ? `Parcel ${parcel.parcel_id} details` : 'Parcel details'}
        className={`fixed inset-y-0 right-0 z-[2000] w-full sm:w-[440px] bg-card shadow-2xl flex flex-col transition-transform duration-300 ease-out ${
          open ? 'translate-x-0' : 'translate-x-full'
        }`}
      >
        <div className="flex items-center justify-between px-4 py-3 border-b border-surface-200">
          <h2 className="font-semibold text-ink truncate">
            {parcel ? parcel.address || parcel.parcel_id : 'Parcel details'}
          </h2>
          <button
            ref={closeButtonRef}
            type="button"
            onClick={close}
            aria-label="Close parcel details"
            className="p-1.5 rounded-lg text-ink-muted hover:bg-surface-100 hover:text-ink transition-colors duration-150"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        {open && (
          <>
            <div className="flex border-b border-surface-200 px-2">
              {TABS.map((t) => (
                <button
                  key={t.key}
                  type="button"
                  onClick={() => setTab(t.key)}
                  className={`px-3 py-2 text-sm font-medium border-b-2 -mb-px transition-colors duration-150 ${
                    tab === t.key
                      ? 'border-brand-500 text-brand-600'
                      : 'border-transparent text-ink-muted hover:text-ink'
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>

            <div className="flex-1 overflow-y-auto p-4">
              {loading && <LoadingState />}
              {error && <div className="text-red-600 text-sm">Error: {error}</div>}

              {!loading && !error && parcel && (
                <>
                  {tab === 'overview' && <OverviewTab parcel={parcel} />}
                  {tab === 'history' && <PlaceholderTab text="History coming soon." />}
                  {tab === 'workflow' && <OfferForm parcelId={parcel.parcel_id} />}
                  {tab === 'attachments' && <PlaceholderTab text="Attachments coming soon." />}
                </>
              )}
            </div>
          </>
        )}
      </aside>
    </>
  );
};

const OverviewTab: React.FC<{ parcel: Parcel }> = ({ parcel }) => (
  <div className="flex flex-col gap-4">
    {parcel.landbank?.listing_url && (
      <a
        href={parcel.landbank.listing_url}
        target="_blank"
        rel="noopener noreferrer"
        className="flex items-center justify-center gap-2 w-full py-5 border border-surface-200 rounded-xl bg-surface-100 text-brand-500 hover:text-brand-600 transition-colors duration-150"
      >
        <CameraIcon />
        View photos on the land bank&apos;s site
      </a>
    )}

    <div className="flex items-center gap-2">
      <ZoningBadge parcel={parcel} />
      <span className="text-xs text-ink-muted">Zoning: {parcel.zoning_code || '—'}</span>
    </div>

    <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
      <dt className="text-ink-muted">Parcel ID</dt>
      <dd>{parcel.parcel_id}</dd>
      <dt className="text-ink-muted">County</dt>
      <dd>{parcel.county}</dd>
      <dt className="text-ink-muted">Owner</dt>
      <dd>{parcel.owner || '—'}</dd>
      <dt className="text-ink-muted">Area (sq ft)</dt>
      <dd>{parcel.area_sqft?.toLocaleString() ?? '—'}</dd>
      <dt className="text-ink-muted">Assessed value</dt>
      <dd>{parcel.assessed_value != null ? `$${parcel.assessed_value.toLocaleString()}` : '—'}</dd>
      {/* tax_status is optional on the Parcel type (backend column not yet
          populated from a real feed — see lib/api.ts's comment on it) —
          "Tax status unavailable" is the explicit placeholder called for
          by docs/modern-ui-specification.md GROUP 6.3 rather than
          silently hiding the field or showing a blank. */}
      <dt className="text-ink-muted">Tax status</dt>
      <dd className="capitalize">{parcel.tax_status ?? <span className="text-ink-subtle normal-case">Tax status unavailable</span>}</dd>
      {parcel.landbank && (
        <>
          <dt className="text-ink-muted">Land bank program</dt>
          <dd>{parcel.landbank.program} ({parcel.landbank.status})</dd>
        </>
      )}
    </dl>
  </div>
);

const PlaceholderTab: React.FC<{ text: string }> = ({ text }) => (
  <div className="text-sm text-ink-subtle text-center py-12">{text}</div>
);
