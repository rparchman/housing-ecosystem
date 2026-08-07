import React, { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Search as SearchIcon } from 'lucide-react';
import { searchParcels, Parcel } from '../lib/api';
import { LoadingState } from '../components/ui/Spinner';
import { ParcelTable } from '../components/parcels/ParcelTable';

// Mirrors ParcelTable's own sort-key contract (see
// components/parcels/ParcelTable.tsx) so the same header-click sorting
// UI works here — but applied CLIENT-SIDE to the already-fetched result
// array, since GET /api/search (api/routes/search.py) has no sort param
// of its own (it's a single ILIKE query capped at LIMIT 100, not a
// paginated/sortable listing like /api/parcels). That cap is also why
// client-side sorting is a reasonable choice here and wouldn't be for
// the full Parcels table — 100 rows is a fine amount to sort in the
// browser.
function sortResults(results: Parcel[], sort: string): Parcel[] {
  const sorted = [...results];
  switch (sort) {
    case 'price_asc':
      return sorted.sort((a, b) => (a.assessed_value ?? Infinity) - (b.assessed_value ?? Infinity));
    case 'price_desc':
      return sorted.sort((a, b) => (b.assessed_value ?? -Infinity) - (a.assessed_value ?? -Infinity));
    case 'county_asc':
      return sorted.sort((a, b) => a.county.localeCompare(b.county));
    case 'address_asc':
      return sorted.sort((a, b) => (a.address || '').localeCompare(b.address || ''));
    default:
      return sorted;
  }
}

/**
 * Dedicated full-page search — previously a bare stub (just a heading,
 * no actual search) even though Home.tsx's "Search" button links here
 * and a working search already existed elsewhere (GlobalSearch, in the
 * topbar). This reuses that same searchParcels() call (lib/api.ts,
 * GET /api/search) and ParcelTable (the same result-row/zoning-badge/
 * "View parcel" rendering used on /parcels), rather than building a
 * third, different-looking way to show a list of parcels.
 */
export const Search: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const [queryInput, setQueryInput] = useState(searchParams.get('q') || '');
  const [query, setQuery] = useState(searchParams.get('q') || '');
  const [results, setResults] = useState<Parcel[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sort, setSort] = useState('');

  // Debounce typing into an actual search, same 300ms convention
  // GlobalSearch uses.
  useEffect(() => {
    const id = setTimeout(() => setQuery(queryInput.trim()), 300);
    return () => clearTimeout(id);
  }, [queryInput]);

  useEffect(() => {
    const next = new URLSearchParams();
    if (query) next.set('q', query);
    setSearchParams(next, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query]);

  useEffect(() => {
    if (query.length < 2) {
      setResults([]);
      setTotal(null);
      setError(null);
      return;
    }
    let ignore = false;
    setLoading(true);
    setError(null);
    searchParcels(query)
      .then((res) => {
        if (ignore) return;
        setResults(res.results);
        setTotal(res.count);
      })
      .catch((err) => {
        if (!ignore) setError(err.message);
      })
      .finally(() => {
        if (!ignore) setLoading(false);
      });
    return () => {
      ignore = true;
    };
  }, [query]);

  const visibleResults = sortResults(results, sort);

  return (
    <div className="p-4 max-w-4xl mx-auto">
      <h1 className="text-2xl font-bold mb-1">Search</h1>
      <p className="text-ink-muted mb-4">Search parcels by ID, address, owner, or land bank program/status.</p>

      <div className="relative mb-6">
        <SearchIcon size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-subtle pointer-events-none" aria-hidden="true" />
        <input
          type="text"
          value={queryInput}
          onChange={(e) => setQueryInput(e.target.value)}
          placeholder="e.g. 17-125-859-381, Grand Rapids, foreclosure..."
          aria-label="Search parcels"
          autoFocus
          className="w-full pl-9 pr-3 py-2.5 border border-surface-200 rounded-lg text-base transition-colors duration-150 focus:border-brand-500"
        />
      </div>

      {loading && <LoadingState />}
      {error && <div className="text-red-600 mb-4">Error: {error}</div>}

      {!loading && !error && query.length >= 1 && query.length < 2 && (
        <div className="text-sm text-ink-muted">Keep typing — at least 2 characters to search.</div>
      )}

      {!loading && !error && query.length >= 2 && total !== null && (
        <>
          <div className="text-sm text-ink-muted mb-3">
            {total} result{total === 1 ? '' : 's'} for &ldquo;{query}&rdquo;
            {total === 100 && ' (capped at 100 — try narrowing your search)'}
          </div>
          {visibleResults.length === 0 ? (
            <div className="text-center text-ink-muted py-12 border rounded">No parcels match &ldquo;{query}&rdquo;.</div>
          ) : (
            <ParcelTable parcels={visibleResults} sort={sort} onSortChange={setSort} />
          )}
        </>
      )}

      {!loading && query.length === 0 && (
        <div className="text-center text-ink-subtle py-12">Start typing to search.</div>
      )}
    </div>
  );
};
