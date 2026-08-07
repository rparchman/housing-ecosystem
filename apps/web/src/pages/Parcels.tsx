import React, { useEffect, useState } from 'react';
import { MapContainer, TileLayer, Marker, Tooltip } from 'react-leaflet';
import MarkerClusterGroup from 'react-leaflet-cluster';
import { useSearchParams } from 'react-router-dom';
import { MapPin, DollarSign, Tag } from 'lucide-react';
import {
  fetchParcels,
  fetchParcelMapPoints,
  fetchPrograms,
  fetchZoningCodes,
  fetchLandbankStatuses,
  Parcel,
} from '../lib/api';
import { Input } from '../components/ui/Input';
import { MICHIGAN_COUNTIES } from '../lib/michiganCounties';
import { LoadingState } from '../components/ui/Spinner';
import { createClusterPillIcon } from '../components/map/ClusterPillIcon';
import { createParcelDivIcon } from '../components/map/parcelIcons';
import { categorizeParcel } from '../lib/parcelType';
import { useParcelPanelStore } from '../state/parcelPanelStore';
import { FilterCard } from '../components/filters/FilterCard';
import { IconField } from '../components/filters/IconField';
import { AdvancedFiltersPanel, AdvancedFilterValues } from '../components/filters/AdvancedFiltersPanel';
import { ParcelTable } from '../components/parcels/ParcelTable';
import { MapLegendPanel } from '../components/map/MapLegendPanel';

/**
 * Map-pin position for a parcel, as Leaflet's [lat, lng].
 *
 * Prefers the server-computed `centroid` (ST_PointOnSurface — always a Point,
 * always inside the parcel). Falls back to `geometry` only when it's a Point,
 * which covers parcels that haven't been GIS-backfilled yet and any cached
 * API response predating the centroid field.
 *
 * Returns null rather than guessing when neither is usable: a marker at
 * [undefined, undefined] throws inside Leaflet and takes the whole map with
 * it, so an unplottable parcel is dropped from the map (it still appears in
 * the table).
 */
function parcelLatLng(p: Parcel): [number, number] | null {
  const c = p.centroid?.coordinates;
  if (Array.isArray(c) && typeof c[0] === 'number' && typeof c[1] === 'number') {
    return [c[1], c[0]]; // GeoJSON is [lng, lat]; Leaflet wants [lat, lng]
  }
  if (p.geometry?.type === 'Point') {
    const g = p.geometry.coordinates as unknown;
    if (Array.isArray(g) && typeof g[0] === 'number' && typeof g[1] === 'number') {
      return [g[1], g[0]];
    }
  }
  return null;
}

const SORT_OPTIONS = [
  { value: '', label: 'Default' },
  { value: 'price_asc', label: 'Price: Low to High' },
  { value: 'price_desc', label: 'Price: High to Low' },
  { value: 'county_asc', label: 'County (A–Z)' },
  { value: 'address_asc', label: 'Address (A–Z)' },
];

export const Parcels: React.FC = () => {
  // Filters/sort/page live in the URL (via useSearchParams) as the source
  // of truth on first load, so a filtered view can be refreshed, bookmarked,
  // or shared with someone else and still show the same results.
  const [searchParams, setSearchParams] = useSearchParams();
  const openParcelPanel = useParcelPanelStore((s) => s.open);

  const [parcels, setParcels] = useState<Parcel[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // The map is fed separately from the table. The table paginates (100 at a
  // time); the map plots every parcel matching the current filters, so it
  // shows real statewide coverage instead of whichever page happens to be
  // open. Map failures are deliberately NOT surfaced through `error` — a
  // map that didn't load shouldn't blank out a working table.
  const [mapParcels, setMapParcels] = useState<Parcel[]>([]);
  const [mapTruncated, setMapTruncated] = useState(false);

  const [county, setCounty] = useState(searchParams.get('county') || '');
  const [program, setProgram] = useState(searchParams.get('program') || '');
  const [sort, setSort] = useState(searchParams.get('sort') || '');

  // ZIP and cost inputs are debounced separately from county/program/sort:
  // those are `<select>`s where every change is a deliberate, discrete
  // pick, but zip/min/max are free-text fields where every keystroke would
  // otherwise fire a fresh request against a dataset that's now thousands
  // of rows. `zipInput`/`minCostInput`/`maxCostInput` track what's shown in
  // the boxes so typing feels instant; `zip`/`minCost`/`maxCost` only catch
  // up ~400ms after typing pauses, and it's those debounced values that
  // actually trigger a fetch.
  const [zipInput, setZipInput] = useState(searchParams.get('zip') || '');
  const [minCostInput, setMinCostInput] = useState(searchParams.get('min_cost') || '');
  const [maxCostInput, setMaxCostInput] = useState(searchParams.get('max_cost') || '');
  const [zip, setZip] = useState(searchParams.get('zip') || '');
  const [minCost, setMinCost] = useState(searchParams.get('min_cost') || '');
  const [maxCost, setMaxCost] = useState(searchParams.get('max_cost') || '');

  const initialPage = Number(searchParams.get('page'));
  const [page, setPage] = useState(initialPage > 0 ? initialPage : 1);
  const limit = 100;

  const [programs, setPrograms] = useState<string[]>([]);

  // Advanced filters (GROUP 4.3). Zoning + land bank status are real
  // backend filters; parcel type is applied client-side below since it's
  // the derived categorizeParcel() heuristic, not a stored column.
  const [advanced, setAdvanced] = useState<AdvancedFilterValues>({
    zoningCode: searchParams.get('zoning_code') || '',
    landbankStatus: searchParams.get('landbank_status') || '',
    parcelType: searchParams.get('parcel_type') || '',
  });
  const [zoningOptions, setZoningOptions] = useState<string[]>([]);
  const [landbankStatusOptions, setLandbankStatusOptions] = useState<string[]>([]);

  // Program dropdown options are pulled from whatever land bank programs
  // actually exist in the DB, so it only ever shows real values. The
  // county dropdown, on the other hand, lists every Michigan county
  // (MICHIGAN_COUNTIES, static reference data) so it's browsable even for
  // counties that don't have any data ingested yet.
  useEffect(() => {
    fetchPrograms()
      .then(setPrograms)
      .catch(() => setPrograms([]));
    fetchZoningCodes()
      .then(setZoningOptions)
      .catch(() => setZoningOptions([]));
    fetchLandbankStatuses()
      .then(setLandbankStatusOptions)
      .catch(() => setLandbankStatusOptions([]));
  }, []);

  useEffect(() => {
    const id = setTimeout(() => {
      setZip(zipInput);
      setMinCost(minCostInput);
      setMaxCost(maxCostInput);
    }, 400);
    return () => clearTimeout(id);
  }, [zipInput, minCostInput, maxCostInput]);

  // Any filter/sort change should jump back to page 1 — staying on, say,
  // page 5 of a narrower result set would otherwise silently show an empty
  // page.
  useEffect(() => {
    setPage(1);
  }, [county, zip, program, minCost, maxCost, sort, advanced.zoningCode, advanced.landbankStatus, advanced.parcelType]);

  // Keep the URL in sync with current filters/sort/page. Uses `replace` so
  // adjusting filters doesn't flood browser history with an entry per
  // keystroke/click — the back button takes you to wherever you were
  // before landing on this page, not through every filter tweak.
  useEffect(() => {
    const next = new URLSearchParams();
    if (county) next.set('county', county);
    if (zip) next.set('zip', zip);
    if (program) next.set('program', program);
    if (minCost) next.set('min_cost', minCost);
    if (maxCost) next.set('max_cost', maxCost);
    if (sort) next.set('sort', sort);
    if (advanced.zoningCode) next.set('zoning_code', advanced.zoningCode);
    if (advanced.landbankStatus) next.set('landbank_status', advanced.landbankStatus);
    if (advanced.parcelType) next.set('parcel_type', advanced.parcelType);
    if (page > 1) next.set('page', String(page));
    setSearchParams(next, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [county, zip, program, minCost, maxCost, sort, advanced, page]);

  useEffect(() => {
    // Guards against a slow earlier request resolving after a newer one
    // and clobbering fresher results — e.g. flipping between two counties
    // quickly, where the first county's response comes back last.
    let ignore = false;

    setLoading(true);
    setError(null);
    const params: Record<string, string | number> = { limit, page };
    if (county) params.county = county;
    if (zip) params.zip = zip;
    if (program) params.program = program;
    if (minCost) params.min_cost = minCost;
    if (maxCost) params.max_cost = maxCost;
    if (sort) params.sort = sort;
    if (advanced.zoningCode) params.zoning_code = advanced.zoningCode;
    if (advanced.landbankStatus) params.landbank_status = advanced.landbankStatus;

    fetchParcels(params)
      .then((res) => {
        if (ignore) return;
        setParcels(res.results);
        setTotal(res.total);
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
  }, [county, zip, program, minCost, maxCost, sort, advanced.zoningCode, advanced.landbankStatus, page]);

  // Map data: same filters as the table, but no page/sort/limit — those are
  // table concerns. Note `page` is absent from the dependency list on
  // purpose: paging the table must not refetch or move the map.
  useEffect(() => {
    let ignore = false;

    const params: Record<string, string | number> = {};
    if (county) params.county = county;
    if (zip) params.zip = zip;
    if (program) params.program = program;
    if (minCost) params.min_cost = minCost;
    if (maxCost) params.max_cost = maxCost;
    if (advanced.zoningCode) params.zoning_code = advanced.zoningCode;
    if (advanced.landbankStatus) params.landbank_status = advanced.landbankStatus;

    fetchParcelMapPoints(params)
      .then((res) => {
        if (ignore) return;
        setMapParcels(res.results);
        setMapTruncated(res.truncated);
      })
      .catch(() => {
        if (!ignore) {
          setMapParcels([]);
          setMapTruncated(false);
        }
      });

    return () => {
      ignore = true;
    };
  }, [county, zip, program, minCost, maxCost, advanced.zoningCode, advanced.landbankStatus]);

  const clearFilters = () => {
    setCounty('');
    setZipInput('');
    setMinCostInput('');
    setMaxCostInput('');
    setProgram('');
    setSort('');
    setAdvanced({ zoningCode: '', landbankStatus: '', parcelType: '' });
  };

  const hasFilters =
    county || zip || program || minCost || maxCost || sort ||
    advanced.zoningCode || advanced.landbankStatus || advanced.parcelType;
  const totalPages = Math.max(1, Math.ceil(total / limit));

  // Parcel type isn't a stored column, so unlike every other filter above
  // it can't be pushed to the backend — it's applied client-side to
  // whatever page of results came back, using the same categorizeParcel()
  // heuristic that colors the map. Table/map below render `visibleParcels`,
  // not `parcels`, whenever this filter is active.
  const visibleParcels = advanced.parcelType
    ? parcels.filter((p) => categorizeParcel(p) === advanced.parcelType)
    : parcels;

  // Same client-side parcel-type filter applied to the map's own dataset.
  const visibleMapParcels = advanced.parcelType
    ? mapParcels.filter((p) => categorizeParcel(p) === advanced.parcelType)
    : mapParcels;

  // Pre-resolve positions once: parcels with no plottable point are dropped
  // here rather than producing broken markers below.
  const mapPins = visibleMapParcels
    .map((p) => ({ parcel: p, pos: parcelLatLng(p) }))
    .filter((m): m is { parcel: Parcel; pos: [number, number] } => m.pos !== null);

  // Centre on the full map dataset, not the current table page — otherwise
  // clicking "Next" would jump the map to wherever page 2 happens to start.
  // Falls back to mid-Michigan when nothing is plottable.
  const center: [number, number] = mapPins.length > 0 ? mapPins[0].pos : [43.3, -84.5];

  return (
    <div className="p-4">
      <h1 className="text-2xl font-bold mb-2">Parcels</h1>

      {/* Filtering is instant — every change here re-fetches immediately
          (via the debounced/plain state above feeding the fetch effect).
          There is deliberately no "Apply filters" button
          (docs/modern-ui-specification.md GROUP 4.2). */}
      <FilterCard>
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-7 gap-2 items-end">
          <div>
            <label className="block text-xs font-medium text-ink-muted mb-1">County</label>
            <select
              className="border border-surface-200 rounded-lg px-2 py-1.5 w-full transition-colors duration-150 focus:border-brand-500"
              value={county}
              onChange={(e) => setCounty(e.target.value)}
            >
              <option value="">All</option>
              {MICHIGAN_COUNTIES.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>
          <IconField label="ZIP code" icon={MapPin}>
            <Input
              type="text"
              placeholder="e.g. 48201"
              value={zipInput}
              onChange={(e) => setZipInput(e.target.value)}
            />
          </IconField>
          <IconField label="Description" icon={Tag}>
            <select
              className="border border-surface-200 rounded-lg px-2 py-1.5 w-full transition-colors duration-150 focus:border-brand-500"
              value={program}
              onChange={(e) => setProgram(e.target.value)}
            >
              <option value="">All</option>
              {programs.map((p) => (
                <option key={p} value={p}>{p}</option>
              ))}
            </select>
          </IconField>
          <IconField label="Min cost" icon={DollarSign}>
            <Input
              type="number"
              min="0"
              placeholder="0"
              value={minCostInput}
              onChange={(e) => setMinCostInput(e.target.value)}
            />
          </IconField>
          <IconField label="Max cost" icon={DollarSign}>
            <Input
              type="number"
              min="0"
              placeholder="No max"
              value={maxCostInput}
              onChange={(e) => setMaxCostInput(e.target.value)}
            />
          </IconField>
          <div>
            <label className="block text-xs font-medium text-ink-muted mb-1">Sort by</label>
            <select
              className="border border-surface-200 rounded-lg px-2 py-1.5 w-full transition-colors duration-150 focus:border-brand-500"
              value={sort}
              onChange={(e) => setSort(e.target.value)}
            >
              {SORT_OPTIONS.map((s) => (
                <option key={s.value} value={s.value}>{s.label}</option>
              ))}
            </select>
          </div>
          <div className="flex items-center gap-3">
            {hasFilters && (
              <button onClick={clearFilters} className="text-sm text-brand-500 underline">
                Clear filters
              </button>
            )}
            {/* role=status + aria-live=polite: changing a filter rewrites
                this count with no other cue, so a screen-reader user
                previously had no way to know whether their filter did
                anything. "polite" queues the announcement behind whatever
                is being read rather than interrupting mid-word. */}
            <span
              role="status"
              aria-live="polite"
              aria-atomic="true"
              className="text-sm text-ink-muted whitespace-nowrap"
            >
              {visibleMapParcels.length > 0
                ? `${visibleMapParcels.length.toLocaleString()} parcels mapped`
                : `${visibleParcels.length} of ${total} parcels`}
            </span>
          </div>
        </div>

        <AdvancedFiltersPanel
          values={advanced}
          onChange={setAdvanced}
          zoningOptions={zoningOptions}
          landbankStatusOptions={landbankStatusOptions}
        />
      </FilterCard>

      {/* role=alert interrupts, unlike the polite count above - a failed
          load is worth cutting in for, because everything below it is
          stale or empty. */}
      {error && (
        <div role="alert" className="text-danger mb-4">
          Error: {error}
        </div>
      )}
      {loading && <LoadingState />}

      {mapTruncated && (
        <div className="mb-2 text-xs text-warning">
          Map is showing the first {visibleMapParcels.length.toLocaleString()} matching parcels. Narrow the filters to see the rest.
        </div>
      )}

      <div className="relative mb-6 rounded-xl overflow-hidden border border-surface-200" style={{ height: 400 }}>
        <MapLegendPanel />
        <MapContainer center={center} zoom={7} style={{ height: '100%', width: '100%' }}>
          {/* CARTO Voyager — light basemap with labeled streets, highway
              shields, parks/water shading, and place labels, matching the
              reference the user shared (which is a Google Maps screenshot).
              Reverted from the earlier Dark Matter variant per direct
              feedback. Still free/keyless CARTO tiles — no billing setup
              needed. NOTE: Google Maps-style branded POI landmark icons
              (Costco/Meijer logos, the zoo paw icon) are not something this
              swap gets us — those are specific to Google's own Maps
              rendering/POI dataset. Matching those exactly would mean
              switching off Leaflet+raster-tiles entirely to Google's Maps
              JavaScript API, which needs a Google Cloud project + billable
              API key (real cost, real setup) — a bigger change than a tile
              URL swap, and not done here without being asked for it. */}
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>'
            url="https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png"
            maxZoom={20}
          />
          {/* Clustering keeps a page of 100 nearby parcels (e.g. an entire
              foreclosed block) from turning into an unreadable pile of
              overlapping pins — nearby markers collapse into a single
              pill bubble, colored by the cluster's dominant parcel type
              (ClusterPillIcon.tsx), until you zoom in. */}
          <MarkerClusterGroup chunkedLoading iconCreateFunction={createClusterPillIcon}>
            {mapPins.map(({ parcel: p, pos }) => {
              const parcelType = categorizeParcel(p);
              return (
                <Marker
                  key={p.parcel_id}
                  position={pos}
                  icon={createParcelDivIcon(parcelType)}
                  eventHandlers={{ click: () => openParcelPanel(p.parcel_id) }}
                >
                  {/* Sticky Tooltip (hover, no click required) replaces the
                      previous click-to-open Popup — shows the four fields
                      requested in docs/modern-ui-specification.md section 4.
                      Clicking the marker itself opens the full slide-out
                      detail panel (ParcelDetailPanel) instead. */}
                  <Tooltip direction="top" offset={[0, -8]} sticky opacity={1}>
                    <div className="text-xs">
                      <div className="font-semibold">{p.parcel_id}</div>
                      <div>{p.address}</div>
                      <div>Zoning: {p.zoning_code || '—'}</div>
                      <div>Assessed: {p.assessed_value != null ? `$${p.assessed_value.toLocaleString()}` : '—'}</div>
                    </div>
                  </Tooltip>
                </Marker>
              );
            })}
          </MarkerClusterGroup>
        </MapContainer>
      </div>

      {!loading && !error && visibleParcels.length === 0 ? (
        <div className="text-center text-ink-muted py-12 border border-line rounded-xl bg-card">
          No parcels match these filters.
          {hasFilters && (
            <>
              {' '}
              <button onClick={clearFilters} className="text-brand-500 underline">
                Clear filters
              </button>
              {' '}to see all parcels.
            </>
          )}
        </div>
      ) : (
        <ParcelTable parcels={visibleParcels} sort={sort} onSortChange={setSort} />
      )}

      {totalPages > 1 && (
        <div className="flex items-center justify-center gap-4 mt-4">
          <button
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            disabled={page <= 1}
            className="px-3 py-1 border rounded text-sm disabled:opacity-40 disabled:cursor-not-allowed"
          >
            Previous
          </button>
          <span className="text-sm text-ink-muted">
            Page {page} of {totalPages}
          </span>
          <button
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            disabled={page >= totalPages}
            className="px-3 py-1 border rounded text-sm disabled:opacity-40 disabled:cursor-not-allowed"
          >
            Next
          </button>
        </div>
      )}
    </div>
  );
};
