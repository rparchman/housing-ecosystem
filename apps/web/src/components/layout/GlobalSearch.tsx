import React, { useEffect, useRef, useState } from 'react';
import { Search, Loader2 } from 'lucide-react';
import { searchParcels, Parcel } from '../../lib/api';
import { useParcelPanelStore } from '../../state/parcelPanelStore';

/**
 * Topbar "jump to a parcel by ID/address" search (docs/modern-ui-specification.md
 * section 3, GlobalSearch component). Deliberately scoped narrower than
 * the full /search page — this opens the slide-out detail panel directly
 * for a match, it doesn't reproduce a full results list/filter experience.
 * Reuses the existing GET /api/search endpoint (lib/api.ts:searchParcels)
 * rather than adding a new one.
 */
export const GlobalSearch: React.FC = () => {
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<Parcel[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const openParcel = useParcelPanelStore((s) => s.open);

  useEffect(() => {
    const trimmed = query.trim();
    if (trimmed.length < 2) {
      setResults([]);
      setLoading(false);
      setError(null);
      return;
    }
    let ignore = false;
    setLoading(true);
    setError(null);
    const id = setTimeout(() => {
      searchParcels(trimmed)
        .then((res) => {
          if (!ignore) setResults(res.results.slice(0, 8));
        })
        .catch((err) => {
          // Previously: this branch never opened the dropdown, so a
          // failed request (wrong route, network error, backend down)
          // looked identical to "did nothing" — no error, no "no
          // matches" message, nothing. Always opening below (in
          // finally) after any completed attempt, success or failure,
          // fixes that: a real failure now shows a real message instead
          // of silence.
          if (!ignore) {
            setResults([]);
            setError((err as Error).message || 'Search failed');
          }
        })
        .finally(() => {
          if (!ignore) {
            setLoading(false);
            setOpen(true);
          }
        });
    }, 300);
    return () => {
      ignore = true;
      clearTimeout(id);
    };
  }, [query]);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const handleSelect = (parcel: Parcel) => {
    openParcel(parcel.parcel_id);
    setOpen(false);
    setQuery('');
  };

  return (
    <div ref={containerRef} className="relative w-56">
      <div className="flex items-center gap-2 bg-surface-100 rounded-lg px-3 py-1.5">
        <Search size={14} className="text-ink-subtle flex-shrink-0" aria-hidden="true" />
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onFocus={() => results.length > 0 && setOpen(true)}
          placeholder="Search parcels, owners..."
          aria-label="Search parcels, owners, or addresses"
          className="bg-transparent text-sm w-full outline-none placeholder:text-ink-subtle"
        />
        {loading && <Loader2 size={14} className="animate-spin text-ink-subtle flex-shrink-0" aria-hidden="true" />}
      </div>

      {open && results.length > 0 && (
        <ul
          className="absolute z-20 mt-1 w-80 max-h-72 overflow-y-auto bg-card border border-surface-200 rounded-xl shadow-sm py-1"
          role="listbox"
        >
          {results.map((p) => (
            <li key={p.parcel_id}>
              <button
                type="button"
                role="option"
                aria-selected={false}
                onClick={() => handleSelect(p)}
                className="w-full text-left px-3 py-2 text-sm hover:bg-surface-100 transition-colors duration-150"
              >
                <div className="font-medium">{p.address || p.parcel_id}</div>
                <div className="text-xs text-ink-muted">{p.parcel_id} &middot; {p.county} County</div>
              </button>
            </li>
          ))}
        </ul>
      )}

      {open && !loading && error && (
        <div className="absolute z-20 mt-1 w-80 bg-card border border-danger-border rounded-xl shadow-sm px-3 py-2 text-sm text-danger">
          Search failed: {error}
        </div>
      )}

      {open && !loading && !error && query.trim().length >= 2 && results.length === 0 && (
        <div className="absolute z-20 mt-1 w-80 bg-card border border-surface-200 rounded-xl shadow-sm px-3 py-2 text-sm text-ink-muted">
          No matches for "{query}".
        </div>
      )}
    </div>
  );
};
