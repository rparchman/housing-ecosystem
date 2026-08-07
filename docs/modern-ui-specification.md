# Modern UI Specification — Michigan Housing Ecosystem (Land Bank App)

Status: draft specification, not yet implemented. Written against the real codebase at `apps/web/` (React 18, Vite, TypeScript, Tailwind CSS 3, Zustand, react-leaflet 4 + react-leaflet-cluster) so every recommendation below states what exists today and what specifically changes, rather than describing a generic redesign.

A rendered mockup of the target dashboard shell (sidebar, topbar, map, filter bar, table, detail panel) accompanies this document in the conversation it was produced in.

## 1. Current state baseline

Before specifying changes, this is what the app actually looks like today, confirmed by reading the live source:

- No sidebar. Navigation is a single top `Topbar` (`apps/web/src/components/layout/Topbar.tsx`) with inline links (Parcels, Search, Admin) plus a mobile hamburger menu.
- Map is `react-leaflet` with CARTO Voyager tiles (`apps/web/src/pages/Parcels.tsx:249-253`) — a light basemap, added earlier this session to replace bare OpenStreetMap tiles. No dark basemap exists.
- Markers cluster via `react-leaflet-cluster` (`Parcels.tsx:258`) using the library's default cluster bubble styling — no custom pill shape, no color coding by parcel type.
- Filters are a plain inline grid (`Parcels.tsx:152-228`) — county select, ZIP input, program select, min/max cost, sort — no card container, no icons, not sticky.
- The parcel table (`Parcels.tsx:303-353`) already treats the "photo" column as a text link ("View photos", opens `landbank.listing_url` in a new tab) rather than an embedded `<img>`. **This already satisfies the "thumbnails must be links, not embedded images" requirement** — it was resolved earlier this session for a licensing reason (land bank sites' photos aren't rights-cleared for this app to rehost). No change needed here beyond restyling to match the new visual language.
- Parcel detail is a full page (`PropertyDetail.tsx`), not a slide-out panel — navigating to a parcel replaces the whole view rather than layering over it.
- Brand color today is Tailwind's default `blue-600` (`#2563EB`) throughout, not a custom palette. `tailwind.config.cjs` has no theme extension yet — a clean slate for adding brand tokens.
- No icon library is installed. One hand-rolled icon exists (`CameraIcon`). Building ~15 new icons (sidebar, filter fields, sort arrows, search, bell) by hand would be a lot of duplicated SVG code for no benefit.
- `globals.css` already has a `@layer base` block with hover-transition and focus-visible-ring rules — the new design should extend this, not replace it.

## 2. Design system

### 2.1 Color palette

Add to `tailwind.config.cjs` under `theme.extend.colors` rather than overriding Tailwind's built-in `blue-*` scale (existing components reference `blue-600`/`blue-700` in ~10 files; a global find-and-replace to the new token is the actual migration step — see Section 13).

| Token | Hex | Usage |
|---|---|---|
| `brand-500` | `#4DA3FF` | Primary actions, active nav state, primary buttons, links |
| `brand-600` | `#2E8AE6` (derived, ~12% darker) | Hover state for primary buttons |
| `brand-50` | `#EAF3FF` (derived, light tint) | Active nav background, selected-row tint |
| `surface-100` | `#F5F5F5` | Page background, secondary surface |
| `surface-200` | `#E0E0E0` | Borders, dividers |
| `accent-gold` | `#FFC107` | Sparingly: highlight badges, "new"/priority indicators — not a second primary color |

Parcel-type color coding (Section 5.4) uses four additional colors distinct from the brand palette so they read as data categories, not UI chrome: residential vacant `#378ADD` (blue), commercial vacant `#7F77DD` (purple), land bank inventory `#639922` (green), distressed/tax-reverted `#BA7517` (amber/orange).

### 2.2 Typography

No new font is needed — the app doesn't currently load a custom typeface, and adding one is a real page-weight cost for a county-government audience that may be on constrained connections. Define the hierarchy using the existing system-font stack via Tailwind utility combinations:

| Level | Tailwind classes | Use |
|---|---|---|
| H1 | `text-2xl font-bold tracking-tight` | Page titles ("Parcels", "Land bank inventory") |
| H2 | `text-lg font-semibold` | Section headers (filter card title, panel tab groups) |
| Body | `text-sm text-gray-900` | Parcel details, table cells |
| Label | `text-xs font-medium text-gray-600` | Filter labels, table headers |

### 2.3 Buttons, cards, shadows

- Primary button: `rounded-lg bg-brand-500 text-white font-medium shadow-sm hover:bg-brand-600 hover:shadow transition-colors duration-150` — extends the existing hover-transition rule in `globals.css` rather than introducing a new one.
- Secondary button: `rounded-lg border border-gray-300 bg-white hover:bg-gray-50`.
- Cards (filter bar, detail panel, table container): `rounded-xl border border-gray-200 bg-white shadow-sm`.
- Consistent 150ms transition timing across hover states, matching the existing global rule — don't introduce a second timing value.

## 3. Layout and navigation overhaul

Replace the current single-topbar layout with a persistent left sidebar + slim topbar, matching the mockup.

- **Sidebar** (fixed width ~240px desktop, collapsible to icon-only or hidden below `md`): Dashboard, Parcels, Land Bank Inventory, Workflows, Reports, Settings. Icons via `lucide-react` (MIT-licensed, tree-shakeable, no API key — the one new dependency this redesign needs; recommended over hand-rolling ~15 SVGs or over a heavier icon font). Active route highlighted with `brand-50` background + `brand-500` left border + `brand-500` text, following the same active/inactive pattern `Topbar.tsx`'s `navLinkClassName` already establishes for `NavLink`.
- **Topbar**: global search input (new — no search-as-you-type exists today outside the dedicated `/search` page; scope this as "jump to a parcel by ID/address" rather than duplicating the full `/search` page's functionality), notification bell (new — no notification system exists in the backend yet; ship as a static icon initially, see Section 13), user avatar/profile menu (replaces the current plain "email (role) + Logout" text pair).
- **Main content**: map centered as the primary visual element, parcel table below it, detail panel docks right when a parcel is selected — reflects the mockup's three-region layout.
- This is a structural rewrite of `apps/web/src/router/` and `apps/web/src/components/layout/` (`Topbar.tsx` becomes a slimmer top bar; a new `Sidebar.tsx` and `AppShell.tsx` wrap authenticated routes) — the guest/login/register flow can keep the current simple layout, since a sidebar makes no sense before a user is oriented in the app.

## 4. Map UI modernization

- **Dark basemap**: use CARTO Dark Matter (`https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png`) — same free CARTO service already powering the current Voyager basemap (`Parcels.tsx:251`), same attribution requirement, no new API key. This is the natural choice given this session's established preference for free, no-signup tile providers; Mapbox Dark and ESRI Dark Gray both require a paid account/API key and are noted here only as a future upgrade path, not this phase's recommendation.
- **Cluster marker redesign**: `react-leaflet-cluster` supports a custom `iconCreateFunction` — replace the default bubble with a rounded-pill `<div>` (matching the mockup's pill badges), colored per the dominant parcel type in that cluster, with a `transition: transform 150ms` hover scale-up rather than the library default.
- **Hover tooltips**: swap Leaflet's `Popup` (click-to-open) for `Tooltip` with `sticky` on hover for the four requested fields (parcel ID, address, zoning, assessed value) — all four already exist on the `Parcel` type returned by `fetchParcels` (`apps/web/src/lib/api.ts`), so this is a rendering change, not a new data requirement.
- **Parcel-type color coding**: requires a derived `parcel_type` categorization. See Section 9 (Data & Backend Gaps) — the four categories the spec requests don't map cleanly onto today's schema (`zoning_code` + `landbank.status`/`program`) without a defined rule.
- **Load/refresh animations**: a simple opacity/scale transition on the `MarkerClusterGroup` when `parcels` changes (CSS transition on marker mount, no new dependency).

## 5. Filter bar redesign

- Wrap the existing filter grid (`Parcels.tsx:152-228`) in the card style from Section 2.3, `sticky top-0 z-10` so it stays visible while scrolling the table.
- Icon-prefix each field using `lucide-react`: ZIP → `MapPin`, min/max cost → `DollarSign`, description/program → `Tag` — directly matching the user's icon requests.
- Primary "Apply Filters" button in `brand-500` — note this is a behavior change from today's live-filtering-on-change model (every filter change currently triggers an immediate fetch via the `useEffect` at `Parcels.tsx:99-131`). Explicit "Apply" implies filters should be staged locally and only committed on click. Worth confirming this is the intended UX before building — instant filtering is generally considered more modern for a table this size (100/page), and an explicit button adds a click without an obvious benefit unless the intent is to reduce request volume.
- Collapsible "Advanced filters" section for zoning, parcel type, land bank status — zoning and land bank status/program already exist as filterable data; "parcel type" is blocked on the same categorization gap noted in Section 9.

## 6. Parcel table upgrade

- Rename the "Photos" column header to "Parcel" and simplify the cell to a single "View parcel →" link — functionally what's already there (Section 1), restyled per the mockup's link-in-cell treatment instead of the current icon-in-box treatment.
- Alternating row shading: `even:bg-gray-50` on `<tr>`.
- Sortable column headers: the API already supports `sort` (`SORT_OPTIONS` in `Parcels.tsx:11-17`, currently only price/county/address) — extend backend sort support to zoning and assessed value if those should be sortable from the header click, or scope header-click sorting to the three fields already supported.
- Zoning badges: colored pill per zoning code, reusing the palette from Section 2.1's parcel-type colors so the table and map stay visually consistent.
- Quick-view drawer on row click: this is the same interaction as the Section 7 slide-out panel — one component serves both entry points (row click, marker click) rather than building two separate detail views.

## 7. Parcel details slide-out panel

- Replace `PropertyDetail.tsx`'s full-page route with a slide-out panel component that overlays the right side of the layout (`translate-x-full` → `translate-x-0` transition, ~250ms) while keeping the map/table visible underneath — matches the mockup.
- Fields: parcel link, ID, address, ownership, tax status, zoning, assessed value, land bank status — all already returned by `fetchParcel` except **tax status**, which doesn't currently exist on the `Parcel` type or in the `parcels`/related tables (see Section 9).
- Internal tabs: Overview (existing detail fields), History (no audit trail of parcel-level changes currently exposed to this endpoint — `api/audit.py` exists but isn't parcel-scoped yet), Workflow (the "Acquire/Review/Approve" buttons — see Section 9, this needs to hook into the existing acquisition→offer→approval workflow, not a new one), Attachments (no document-attachment storage exists for parcels today — land bank documents live under a separate `documents` table tied to acquisitions/dispositions, not raw parcel records).
- Keep the existing offer-submission form (`OfferForm` in `PropertyDetail.tsx:84-174`) as the primary content of the Workflow tab rather than rebuilding it — it already works end-to-end against `submitOffer`.

## 8. Branding and visual identity

- Logo: simple wordmark or monogram in `brand-500` — no logo currently exists (`Topbar.tsx:58` is plain text "Housing Ecosystem"). A generated SVG mark is a reasonable v1; a professionally designed logo is out of scope for this document.
- Color palette and typography: Sections 2.1–2.2.
- Button/card styling: Section 2.3, applied consistently — this touches every page (`Home.tsx`, `Parcels.tsx`, `PropertyDetail.tsx`, `AdminDashboard.tsx`, `CountyDashboard.tsx`, auth pages), since they currently mix `blue-600` and ad hoc border/rounding choices.

## 9. Smart visual enhancements — and what they need first

These five are the most data-dependent asks in the spec; each needs something that doesn't exist yet before it can be built as described, not just styled:

- **Heatmap for distressed parcels**: needs a "distressed" classification per parcel. Today's schema has no such flag — closest proxies are `landbank.status` values or a low `assessed_value`, neither of which is an authoritative "distressed/tax-reverted" designation. Needs either a new DB column populated from county tax-reversion data, or an explicit, documented derivation rule everyone agrees on before it's presented to county officials as fact.
- **Zoning overlays with color-coded shading**: the app has a `zoning_code` attribute per parcel point/polygon, not a separate municipal zoning-district boundary layer. True overlay shading (a district polygon, independent of individual parcels) requires ingesting a new GIS data source per county — a real data-acquisition task, not a frontend change. Coloring existing parcel polygons by their own `zoning_code` is buildable today and is a reasonable v1 substitute.
- **Parcel clustering animations**: buildable today (Section 4).
- **Hover previews on map parcels**: buildable today via the tooltip work in Section 4.
- **"Compare Parcels" mode**: buildable today as a frontend-only feature (select 2-3 parcels, render side-by-side cards using fields already returned by the API) — no backend gap.

Two more gaps surfaced while grounding this document in the real schema:
- **Tax status** (requested in the slide-out panel, Section 7): not currently modeled anywhere in the `parcels` table or API response.
- **Workflow buttons** (Acquire/Review/Approve): the backend workflow already exists (acquisition → offer → approval → closing, built earlier this project) — these buttons need to call the real existing endpoints for the current user's role/permissions, not be treated as new functionality. `api/routes/acquisitions.py`/`offers.py` already implement the state machine this needs to drive.

## 10. Component inventory

New components to build in `apps/web/src/components/`:

- `layout/Sidebar.tsx`, `layout/AppShell.tsx` (wraps authenticated routes with sidebar + topbar + content grid)
- `layout/GlobalSearch.tsx` (topbar search)
- `map/ClusterPillIcon.tsx` (custom `iconCreateFunction` renderer), `map/ParcelTooltip.tsx`
- `filters/FilterCard.tsx`, `filters/AdvancedFiltersPanel.tsx`, `filters/IconField.tsx` (shared icon+input wrapper)
- `table/ZoningBadge.tsx`, `table/ParcelTable.tsx` (extracted from `Parcels.tsx`'s inline table)
- `parcel/ParcelDetailPanel.tsx`, `parcel/ParcelDetailTabs.tsx`, `parcel/CompareParcelsView.tsx`
- `ui/Logo.tsx`

Existing components that carry over unchanged or with only style updates: `ui/Button.tsx`, `ui/Input.tsx`, `ui/Spinner.tsx`, `layout/CountySelector.tsx`, `OfferForm` (moves into the Workflow tab, logic unchanged).

## 11. Visual hierarchy

1. Map (largest, centered, primary focal point — dark basemap draws the eye first)
2. Parcel table (secondary, immediately below the map, scannable)
3. Filter bar (tertiary but persistent via `sticky` — always accessible, never competing for primary attention)
4. Slide-out panel (appears on demand, temporarily becomes primary focus while open, dismissible)
5. Sidebar and topbar (constant chrome, lowest visual weight — muted colors, small icons, present but not competing with data)

## 12. Layout wireframe (textual)

```
┌──────────┬────────────────────────────────────────────────┐
│          │  [search.......................]  [bell] [RP]  │
│ Sidebar  ├────────────────────────────────────────────────┤
│          │                                                 │
│ Dashboard│              MAP (dark basemap)                 │  ← detail panel
│ Parcels ●│         pill clusters, color-coded               │    slides in
│ Land bank│                                                  │    from the
│ Workflows├──────────────────────────────────────────────────┤    right when
│ Reports  │  [pin ZIP] [$ min-max] [tag program]  [Apply]   │    a row/marker
│ Settings │  ▸ Advanced filters                              │    is selected
│          ├──────────────────────────────────────────────────┤
│          │  Parcel      Zoning     Value      Link          │
│          │  ─────────────────────────────────────────────   │
│          │  row (alt shading, hover highlight, click→panel) │
└──────────┴────────────────────────────────────────────────┘
```

## 13. Migration notes and open questions

This is a substantial rewrite, not an incremental patch — recommend phasing it rather than one large change:

1. **Design tokens first**: add the color palette to `tailwind.config.cjs`, migrate existing `blue-600`/`blue-700` references app-wide. Low risk, immediately visible, unblocks everything else.
2. **Layout shell**: sidebar + topbar + `AppShell`, before touching the map/table/panel internals — this is the highest-risk structural change (routing, responsive behavior) and should be verified on its own.
3. **Map and filter bar restyle**: basemap swap, cluster pill icons, filter card — self-contained, doesn't depend on the panel work.
4. **Table and slide-out panel**: replace `PropertyDetail`'s routed page with the panel; requires the panel component to exist first.
5. **Smart enhancements**: only after Section 9's data gaps are resolved (distressed flag, zoning boundary source) or explicitly descoped to the buildable-today subset.

Open questions worth resolving with the user before implementation starts:
- Filter bar: instant filtering (current behavior) vs. explicit "Apply" button (as specified) — a real UX behavior change, not just styling.
- "Distressed/tax-reverted" classification: derive from existing fields (documented, approximate) or source real tax-reversion data (accurate, needs a new ingestion path)?
- Is `lucide-react` an acceptable new dependency, or should icons stay hand-rolled SVGs to keep the dependency list at zero net new packages?
- Notification bell: cosmetic placeholder for now, or is there a real notifications feature to scope alongside this?

### Rollout note (post-implementation)

The user resolved every open question above directly (instant filtering, no Apply button; `lucide-react` approved; static notification bell; the distressed-classification derivation rule specified exactly) and the build followed this section's phasing in order: design tokens → `AppShell`/sidebar/topbar → map + filter bar → table + slide-out panel → backend (`tax_status` column, `categorizeParcel`) → this QA pass. One deviation worth recording: `categorizeParcel()` (Section 9) and its Tailwind color tokens landed during the map work (phase 3), ahead of the backend `tax_status` migration (phase 4/5) — the frontend heuristic didn't actually need the column to exist first, so this was reordered without issue. The `parcels.tax_status` migration (`db/migrations/0008_parcel_tax_status.sql`) defaults every row to `'unknown'`; no ingestion path writes a real value to it yet, so `categorizeParcel()` still relies on its landbank-status/assessed-value fallback for every parcel in the database today. Populating real tax-status data is unstarted follow-up work, not part of this rollout.
