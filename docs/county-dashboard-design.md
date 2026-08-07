# County Dashboard — Design Specification

**Product:** Michigan Housing Ecosystem — County Land Bank Management Console
**Audience:** County land bank staff, directors, and administrators (the `staff` / `director` / `admin` roles already defined in the app's RBAC system)
**Status:** Design spec, ready for implementation planning
**Companion document:** `docs/architecture.md` (existing system architecture — this spec extends it, it doesn't replace it)

This spec is grounded in the application as it actually exists today: a FastAPI + PostgreSQL/PostGIS backend, a React 18 + Vite + TypeScript + Tailwind + Zustand frontend, JWT auth with four roles (`public`, `staff`, `director`, `admin`), and an APScheduler-based automation layer. Every section below notes what's **already built** and reusable versus what's **net-new** work, so this can go straight into sprint planning rather than needing a second translation pass.

---

## 1. Purpose & Users

The County Dashboard is the internal, authenticated console — everything in this spec sits behind the existing `/admin` route and the `staff`/`director`/`admin` roles enforced by `require_role()` (`api/auth.py`) and `<AuthGuard roles={[...]}>` (`apps/web/src/router/AuthGuard.tsx`). The public-facing parcel browser (`/parcels`, `/search`, `/property/:id`) is a separate, already-built experience and is out of scope here except where the two intentionally share data.

| Role | Can do | Cannot do |
|---|---|---|
| `staff` | Manage parcel inventory, review offers, schedule/record inspections, create work orders, run reports | Approve offers/dispositions, manage users, change automation config |
| `director` | Everything staff can, plus approve/reject offers and close dispositions | Manage users/roles, edit system settings |
| `admin` | Everything director can, plus user/role management, automation configuration, settings | — |

This mirrors the `require_role()` calls already in the codebase (e.g. `offers.py`'s approve/close endpoints are `director`/`admin`-only today; `auth.py`'s new user-role endpoints are `admin`-only). The dashboard's UI should hide, not just block, actions a role can't perform — don't show an "Approve" button to a `staff` account that the API will 403 on.

**Design goal:** county staff should feel *in control*, not like they're wrestling a spreadsheet. Every list is filterable and sortable, every record is one click from its detail view, and nothing destructive happens without a confirmation step.

---

## 2. Design Principles & Accessibility

- **WCAG 2.1 AA minimum.** All text meets 4.5:1 contrast (3:1 for large text ≥18pt/14pt-bold). Every interactive element has a visible focus ring (`focus-visible:ring-2`), not just `:hover`.
- **Keyboard-complete.** Every action reachable by mouse must be reachable by keyboard: tab order follows visual order, modals trap focus and restore it on close, dropdown menus support arrow keys + Escape.
- **Screen-reader support.** Icon-only buttons get `aria-label`. Status badges carry both color *and* text/icon (never color alone — e.g. an inspector who is colorblind must still be able to tell "failed" from "passed"). Live regions (`aria-live="polite"`) announce async results (offer approved, save succeeded, error occurred).
- **Large, readable text.** Base body text 16px minimum, 14px absolute floor for dense table cells, with a user-adjustable "compact / comfortable" density toggle (comfortable = default).
- **Minimal clicks to core actions.** Every primary workflow (approve an offer, schedule an inspection, update a parcel status) is reachable in ≤3 clicks from the Overview page.
- **Fast filtering.** Filter changes debounce (~300–400ms) and update the URL query string, so a filtered view is bookmarkable/shareable — this repo already does exactly this on the public Parcels page (`apps/web/src/pages/Parcels.tsx`); the dashboard should follow the identical pattern via `useSearchParams`.
- **Map-centric where it adds value, not everywhere.** The Overview and Parcel Inventory pages are map-centric; Reports, Automation, and Users & Roles are not — forcing a map onto pages with no meaningful geography is a common overreach this design deliberately avoids.
- **Mobile-friendly for inspectors specifically.** The Inspections page (schedule, photo upload, pass/fail) must work one-handed on a phone in the field. Other pages degrade gracefully to mobile (responsive tables, collapsed nav) but aren't optimized as aggressively — matches the mobile-first treatment already applied to the public Parcels page and Topbar this session.

---

## 3. Navigation & Information Architecture

Left vertical sidebar, collapsible to icon-only rail (persisted in `localStorage`, same pattern as `sidebarCollapsed` state elsewhere in this repo's conventions).

```
┌────────────────────┐
│  ⌂  Housing Ecosystem│  ← brand / home
├────────────────────┤
│  ▣  Overview         │
│  ▦  Parcels          │
│  ✉  Offers           │
│  ⌐  Side-Lot Program │
│  ✓  Inspections      │
│  ⚒  Work Orders      │
│  ▤  Reports          │
│  ⚙  Automation       │  ← admin only shows config; staff sees read-only log
│  ◎  Users & Roles     │  ← admin only
│  ⚙  Settings          │  ← admin only
├────────────────────┤
│  «  Collapse         │
├────────────────────┤
│  rickie@county.gov   │
│  (director)  Logout  │
└────────────────────┘
```

- Each item: icon + label + hover tooltip (tooltip becomes the *only* label when collapsed).
- Active section: left border accent (4px, primary color) + filled icon + bold label — never color alone (WCAG).
- Badge counts on icons where actionable backlog exists (e.g. "Offers" shows a small red badge with the count of offers awaiting decision — this already exists as data via `GET /parcels/offers/pending`, just needs a badge in the nav).
- Sections gated by role are simply omitted from the DOM for that role, not shown-disabled — avoids leaking the existence of admin-only tooling to staff accounts, and avoids a dead click.
- On mobile (<768px), the sidebar collapses into the same hamburger-menu pattern already implemented in `Topbar.tsx` this session — reuse it rather than building a second nav paradigm.

**Routing plan** (extends `apps/web/src/router/AppRouter.tsx`):

```
/admin                     → Overview (redirect target, replaces today's offers-only dashboard)
/admin/parcels              → Parcel Inventory
/admin/parcels/:id          → Parcel detail (deep link into the 3-pane view)
/admin/offers                → Offers & Applications
/admin/side-lot              → Side-Lot Program
/admin/inspections           → Inspections
/admin/work-orders           → Contractor Work Orders
/admin/reports                → Reports
/admin/automation             → Automation (admin: config, staff/director: read-only log)
/admin/users                  → Users & Roles (admin only)
/admin/settings                → Settings (admin only)
```

All under the existing `<AuthGuard roles={['staff','director','admin']}>` wrapper, with a second, page-level check for the admin-only leaves (`users`, `settings`, and the config half of `automation`) — same pattern as the `isAdmin` conditional already used in `AdminDashboard.tsx` for the User Management section.

---

## 4. Layout Grid & Responsive Behavior

- **Grid:** 12-column, 24px gutter, max content width 1440px (centered on ultra-wide monitors — county office desktops are frequently large but the content shouldn't stretch into unreadable line lengths).
- **Breakpoints** (matches Tailwind defaults already in use): `sm` 640px, `md` 768px, `lg` 1024px, `xl` 1280px.
- **Sidebar:** 240px expanded / 64px collapsed, fixed position, `md:` and up. Below `md`, becomes the hamburger overlay.
- **Content area:** 24px padding desktop, 16px mobile.
- **Three-pane pages** (Parcel Inventory, Offer detail): stack vertically below `lg` — filters become a collapsible drawer, detail panel becomes a full-screen push-in rather than a persistent third column.
- **Tables:** horizontal scroll wrapper below `md` (same fix already applied to the public Parcels table and Admin offers/user tables this session) rather than letting columns crush.

---

## 5. Suggested Color Palette

High-contrast, colorblind-safe status colors (avoid red/green as the *only* differentiator — pair with icon/shape).

| Token | Hex | Use |
|---|---|---|
| `--primary` | `#4F46E5` (indigo-600) | Primary actions, active nav, links — matches existing `text-blue-600`/button styling in the app today; can stay blue if preferred, indigo is a suggestion for a slightly more "official/civic" feel |
| `--primary-dark` | `#3730A3` | Hover/pressed state |
| `--surface` | `#FFFFFF` | Card/panel backgrounds |
| `--background` | `#F3F4F6` | Page background (already the app's `bg-gray-100`-ish tone) |
| `--text-primary` | `#111827` | Body text — 16.1:1 on white |
| `--text-secondary` | `#4B5563` | Secondary/meta text — 7.4:1 on white |
| `--border` | `#E5E7EB` | Dividers, table borders |
| `--success` | `#15803D` (green-700, not green-500) | Approved / passed / available — darker shade chosen specifically to clear 4.5:1 on white |
| `--warning` | `#B45309` (amber-700) | Pending / awaiting review / deadline approaching |
| `--danger` | `#B91C1C` (red-700) | Rejected / failed / overdue |
| `--info` | `#0369A1` (sky-700) | Informational badges (e.g. "new") |

Status badges always pair color with an icon and text label, e.g. `● Approved` (filled circle, green-700, bold text) vs `◐ Under review` (half circle, amber-700) vs `○ Rejected` (open circle, red-700) — shape difference survives grayscale printing and colorblindness alike.

---

## 6. Suggested Icon Set

The app currently hand-rolls inline SVGs (see `apps/web/src/components/icons/CameraIcon.tsx` from this session) rather than using an icon library. For a dashboard this size, that stops scaling. Recommend adding **`lucide-react`** (already listed as an available library for React artifacts, MIT-licensed, tree-shakeable, React 18-compatible, ~1,400 consistent-stroke icons):

```
npm install lucide-react
```

Suggested icon mapping for the nav (Lucide names):

| Section | Icon |
|---|---|
| Overview | `LayoutDashboard` |
| Parcels | `Map` |
| Offers & Applications | `FileText` |
| Side-Lot Program | `Fence` |
| Inspections | `ClipboardCheck` |
| Contractor Work Orders | `Wrench` |
| Reports | `BarChart3` |
| Automation | `Zap` |
| Users & Roles | `Users` |
| Settings | `Settings` |

This is a genuinely new dependency (not yet in `apps/web/package.json`) — same caveat as `react-leaflet-cluster` earlier this session: verify `npm install` succeeds in your environment before relying on it, since this sandbox has no live npm registry access to test installs directly.

---

## 7. Reusable Components (already built — don't rebuild these)

| Component | Location | Reuse for |
|---|---|---|
| `Button`, `Input` | `apps/web/src/components/ui/` | All forms across every new page |
| `AuthGuard` | `apps/web/src/router/AuthGuard.tsx` | Role-gating every dashboard route |
| `ErrorBoundary` | `apps/web/src/components/ErrorBoundary.tsx` | Wrap each dashboard route the same way `AppRouter.tsx` already wraps the public routes |
| `MapContainer`/`Marker`/`MarkerClusterGroup` (Leaflet) | `apps/web/src/pages/Parcels.tsx` | Overview parcel-status map, Parcel Inventory map pane |
| URL-synced filters pattern (`useSearchParams`) | `apps/web/src/pages/Parcels.tsx` | Every filterable list in this spec |
| Debounced filter inputs pattern | `apps/web/src/pages/Parcels.tsx` | Search/filter fields throughout |
| Pagination controls | `apps/web/src/pages/Parcels.tsx` | Every list view |
| Empty-state pattern | `apps/web/src/pages/Parcels.tsx` | Every list view |
| `useUserStore` (Zustand) | `apps/web/src/state/userStore.ts` | Role checks, current-user context everywhere |

New shared components this spec requires (build once, reuse everywhere):

- `<StatCard>` — Overview metric cards.
- `<StatusBadge status={...} />` — color+icon+text badge, single source of truth for every status enum in the app (`parcel_status`, `offer_status`, `disposition_status`, `inspection_status`, and a new `work_order_status`).
- `<DataTable>` — wraps the existing raw-`<table>` pattern with built-in sort headers, row-click-to-detail, bulk-select checkboxes, and the overflow-x-auto wrapper, so every list page below isn't hand-rolling table markup independently.
- `<SlidePanel>` — the right-hand detail panel / mobile push-in used by Parcel Inventory and Offer detail.
- `<ConfirmDialog>` — any destructive or hard-to-reverse action (approve, reject, delete, deactivate user) routes through one confirm component for consistency.

---

## 8. Overview Page (Hero Dashboard)

**Route:** `/admin` (default landing page after login for staff/director/admin — replaces today's offers-only `AdminDashboard.tsx`, which becomes the "Offers" section instead).

### Layout (desktop)

```
┌──────────────────────────────────────────────────────────────────────┐
│  Overview                                              [Export PDF]   │
├──────────────────────────────────────────────────────────────────────┤
│ ┌────────┐┌────────┐┌────────┐┌────────┐┌────────┐┌────────┐         │
│ │ Total  ││ New    ││ Active ││ Side-  ││Pending ││Sched.  │  (scroll │
│ │Parcels ││Acq.this││Disp.   ││Lot     ││Offers  ││Inspect.│  if more │
│ │ 3,989  ││ month  ││  142   ││Eligible││  23    ││  8     │  than 6  │
│ │        ││  17    ││        ││  610   ││        ││        │  fit)    │
│ └────────┘└────────┘└────────┘└────────┘└────────┘└────────┘         │
│ ┌────────┐┌────────┐┌────────┐                                       │
│ │Open    ││Avg Days││Revenue │                                       │
│ │WorkOrd.││to Sale ││  YTD   │                                       │
│ │  5     ││  42    ││$412,000│                                       │
│ └────────┘└────────┘└────────┘                                       │
├───────────────────────────────────┬──────────────────────────────────┤
│                                    │  Acquisitions vs Dispositions    │
│      Parcel Status Map            │  ▂▃▅▇▆▅▃▂▃▅▇█  (line/bar combo)  │
│      (color-coded by status,      ├──────────────────────────────────┤
│       click region to filter)     │  Revenue by Month (bar)          │
│                                    │  ▂▃▅▇▆▅▃▂▃▅▇█                    │
│                                    ├──────────────────────────────────┤
│                                    │  Neighborhood Heat Map           │
│                                    │  (violations / blight density)  │
└───────────────────────────────────┴──────────────────────────────────┘
```

### Components

- **9 stat cards**, each: label, big number, small trend indicator (▲/▼ vs. prior period, colored per §5), click-through to the filtered list that produced the number (e.g. clicking "Pending Offers" → `/admin/offers?status=submitted,under_review,scored`).
- **Parcel status map** — reuses the existing Leaflet + clustering setup from `Parcels.tsx`, colored by `parcel_status` enum (`available` / `under_review` / `pending_sale` / `sold` / `demolition_candidate` / `rehab_candidate` / `side_lot_eligible` — this enum already exists in `db/migrations/0002_full_schema.sql`). Clicking a cluster or region filters the map legend, not the whole page — drilling further navigates to Parcel Inventory pre-filtered.
- **Acquisition vs. disposition trend** — line/bar combo, monthly buckets.
- **Revenue bar chart** — monthly, YTD.
- **Neighborhood heat map** — density of open `violations` records per area (existing `violations` table, currently has no API route — see gap note below).

### Interactions

- Hover any card/chart element → tooltip with exact figures.
- Click a map region/cluster → cross-filters the page's own charts (client-side), does not navigate away.
- Click a chart data point (e.g. a specific month's bar) → drills into a pre-filtered Reports view for that period.
- "Export PDF" → server-rendered summary (reuse the `pdf` skill/tooling pattern already available in this environment for report generation) covering the 9 metrics + the two charts as static images.

### Data sourcing — what exists vs. what's new

| Metric/component | Status |
|---|---|
| Total parcels, program distribution, county counts | **Exists** — `GET /analytics/counts`, `GET /analytics/summary` |
| Pending offers count | **Exists** — `GET /parcels/offers/pending` |
| Scheduled inspections, open work orders, avg days-to-sale, revenue YTD, new acquisitions this month, active dispositions, side-lot eligible count | **New** — none of these are currently exposed by `analytics.py`; needs new aggregate queries against `acquisitions`, `dispositions`, `inspections`, and the new `work_orders` table (§10) |
| Parcel status map | **Mostly exists** — parcel geometry + status already returned by `GET /parcels`; just needs status-based marker coloring added to the existing map component |
| Acquisition/disposition trend, revenue chart | **New** — needs a `GET /analytics/trends?metric=...&period=...` endpoint |
| Neighborhood heat map (violations) | **New** — `violations` table exists in schema but has **no API route at all** yet (no `api/routes/violations.py`) |

---

## 9. Parcel Inventory Page

**Route:** `/admin/parcels`

### Layout (desktop, 3-pane)

```
┌──────────────────────────────────────────────────────────────────────┐
│  Parcels                                    [Search parcels...    🔍] │
├───────────┬─────────────────────────────────────┬────────────────────┤
│ Filters   │  ☐ Parcel ID  Address   Status  Owner Zoning Value Upd.  │  Detail │
│           │  ☐ 30004...   0 Keppen  Avail.  —     R1     $2,000 8/1  │  panel  │
│ Status ▾  │  ☐ 43002...   152 Chur..Pending Smith M1     $8,400 8/3  │  (see   │
│ Program ▾ │  ☐ ...                                                  │  below) │
│ Zoning ▾  │                                                          │         │
│ Neighbrhd▾│  [selected: 3]  [Bulk update status ▾] [Export CSV]      │         │
│ Size ▾    │                                                          │         │
│ Value ▾   │                                          ‹ 1 2 3 … 40 ›  │         │
│ Acq.date ▾│                                                          │         │
│ Owner     │                                                          │         │
│ [Clear]   │                                                          │         │
└───────────┴─────────────────────────────────────────────────────────┴────────┘
```

Below `lg`: filters collapse into a "Filters (3 active)" button opening a drawer; detail panel becomes a full-screen overlay on row click rather than a persistent column.

### Filters

Status, program eligibility, zoning, neighborhood, size (sq ft range), value (assessed value range — the existing public Parcels page already has a min/max cost filter and `sort` param on `GET /parcels`; this reuses the identical filter+sort pattern with added fields), acquisition date range, owner (text match). All URL-synced, all debounced on free-text fields — identical implementation to `Parcels.tsx`.

### Parcel List

Columns: Parcel ID (link), Address, Status (badge), Owner, Zoning, Value, Last updated. Sortable headers (extends the existing allow-listed `sort` param pattern in `api/routes/parcels.py` — add `status_asc`, `updated_desc`, etc. to the `SORT_OPTIONS` dict there, never string-concatenate a client-supplied column name).

Row click → opens detail panel. Checkbox column → bulk select → bulk status update (with `<ConfirmDialog>`) and CSV export of the selection.

### Parcel Detail Panel — Tabs

```
┌────────────────────────────┐
│ 30004020981000              │
│ 0 KEPPEN · Wayne County     │
│ ● Available                 │
├────────────────────────────┤
│ Overview│Ownership│Docs│Photos│Notes│Violations│Utilities│Offers│Inspections│
├────────────────────────────┤
│  (active tab content)       │
│                              │
│                              │
└────────────────────────────┘
```

| Tab | Data source |
|---|---|
| Overview | **Exists** — `GET /parcels/{id}` already returns zoning, area, assessed value, geometry, landbank program/status/listing link |
| Ownership history | **New** — `owners` table exists but there's no history/versioning; would need an `owner_history` table or reuse `audit_log` entries filtered to this parcel's owner changes |
| Documents | **Schema exists, no API** — `documents` table exists (parcel/offer/acquisition-linked, with `expires_at` for the doc-expiration scheduler job); no route file yet |
| Photos | Distinct from the public site's "no hotlinking" policy (§ note below) — these are the land bank's **own** internal file uploads (inspection photos, work-order completion photos), not third-party land-bank-site images, so normal upload/display rules apply here, unlike the public parcel photo-link-only decision made earlier this session |
| Notes | **New** — needs a simple `parcel_notes` table or reuse `documents`/`audit_log` |
| Violations | **Schema exists, no API** — same gap as the Overview heat map |
| Utilities | **Schema exists, no API** — `utilities` table (water/sewer/electric/gas × available/unavailable/unknown) has no route |
| Offers | **Exists** — offers already join to `parcel_id`; just needs a per-parcel filtered view of the existing offers endpoint |
| Inspections | **Schema exists, no API** — `inspections` table exists, no route file |

### Interactions

Click parcel → detail panel. Bulk select → status update. Export selected (CSV, reusing `xlsx`/csv tooling already available in this environment). Add notes, upload documents, change status — each a small form within its tab, optimistic UI with rollback-on-error (matches the pattern already used for offer approve/close in `AdminDashboard.tsx`).

---

## 10. Offers & Applications Page

**Route:** `/admin/offers` — **this is largely built already.** `AdminDashboard.tsx`'s current "Offers awaiting a decision" table, `api/routes/offers.py` (`GET /parcels/offers/pending`, `POST /parcels/{id}/approve`, `POST /parcels/{id}/close`) are the foundation; this section extends rather than replaces them.

### Layout

```
┌──────────────────────────────────────────────────────────────────────┐
│  Offers & Applications          [Status: All ▾] [Program: All ▾]      │
├───────────────────────────────────────┬──────────────────────────────┤
│ Applicant   Parcel   Amount  Status  Score  Date  │  Offer detail     │
│ M. Brown    17-798.. $3,000  Submit.  82    8/2   │  ┌ Applicant ──┐  │
│ B. Smith    43002..  $8,400  Review   —     8/3   │  │ Name, email,│  │
│ ...                                                │  │ phone       │  │
│                                                     │  ├ Documents ──┤  │
│                                                     │  ├ Staff notes─┤  │
│                                                     │  ├ Scoring ────┤  │
│                                                     │  ├ Approval  ──┤  │
│                                                     │  │  chain      │  │
│                                                     │  ├─────────────┤  │
│                                                     │  │[Approve]    │  │
│                                                     │  │[Deny]       │  │
│                                                     │  │[Request docs]│ │
│                                                     └──┴─────────────┘  │
└──────────────────────────────────────────────────────────────────────┘
```

### Interactions

- Approve / Deny — **Approve exists** (`POST /parcels/{id}/approve`, `director`/`admin` only, already rejects competing offers on the same disposition). **Deny is new** — currently the only way to reject a single offer without approving another is indirectly, via approving a competitor; needs an explicit `POST /parcels/{id}/offers/{offer_id}/reject` endpoint and a `rejected` reason field.
- Request more documents — **new**, ties into the (currently API-less) `documents` table with a "requested but not yet uploaded" state, plus an applicant-facing notification (email — see Automation gaps).
- Add staff notes — **new**, small addition to the `offers` table or a linked notes table.
- Scoring breakdown — the `offers.score` column already exists in the schema but nothing currently writes to it; needs a scoring rubric UI and a `POST /parcels/{id}/offers/{offer_id}/score` endpoint.
- Auto-generate decision letters — **new**, template-driven PDF generation (ties into §13 Settings' "custom document templates").

---

## 11. Side-Lot Program Page

**Route:** `/admin/side-lot`

This is intentionally **a filtered, purpose-built view of data that already exists** — `side_lot` is already a first-class value in the `disposition_type` enum (`db/migrations/0002_full_schema.sql`), and the public offer-submission form (`PropertyDetail.tsx`) already lets applicants choose "Side Lot" as a program. No new core tables needed; this page is UI + a couple of targeted queries.

### Layout

```
┌──────────────────────────────────────────────────────────────────────┐
│  Side-Lot Program                                                     │
├───────────────────────────────────┬──────────────────────────────────┤
│  Eligible parcels (map + list)     │  Selected parcel                 │
│  ┌───────────────────────────┐    │  Parcel 30004020981000            │
│  │  (map, side_lot_eligible   │    │  Adjacent owners:                │
│  │   status parcels only)     │    │   • 30004020980000 — J. Diaz     │
│  └───────────────────────────┘    │     (matched via shared boundary) │
│  List: address, adjacent owner     │  Application status: —           │
│  match (✓/—), application status   │  [Start application]             │
└───────────────────────────────────┴──────────────────────────────────┘
```

### Interactions

- Click parcel → shows eligibility + auto-matched adjacent owner(s).
- **Auto-match adjacent owners** — **new capability**: needs a PostGIS spatial query (`ST_Touches`/`ST_DWithin`) against the `parcels.geom` column that already exists, to find neighboring parcels and their `owners` records. This is squarely within what the existing PostGIS setup can do; it's a query that hasn't been written yet, not a schema or infra gap.
- Approve applications — reuses the Offers approval flow filtered to `program = 'side_lot'`.
- Generate deed templates — same "custom document templates" dependency as decision letters in §10.

---

## 12. Inspections Page

**Route:** `/admin/inspections` — **mobile-first** (per §2). Schema (`inspections` table: `scheduled_date`, `inspector_name`, `status`, `findings`) exists; **no API route exists yet** (`api/routes/inspections.py` needs to be created, following the exact pattern of `acquisitions.py`).

### Layout (desktop)

```
┌──────────────────────────────────────────────────────────────────────┐
│  Inspections                          [+ Schedule inspection]         │
├───────────────────────────────────┬──────────────────────────────────┤
│   ‹  August 2026  ›                │  Selected inspection              │
│  Su Mo Tu We Th Fr Sa               │  30004020981000 · 0 Keppen        │
│               1  2                  │  Scheduled: Aug 6, 10:00 AM       │
│   3  4  5 [6] 7  8  9  ← 2 today    │  Inspector: J. Ramirez            │
│  10 11 12 13 14 15 16               │  Status: ● Scheduled              │
│  ...                                 │  [Mark passed] [Mark failed]      │
│                                      │  Findings: ___________            │
│                                      │  Photos: [upload]                 │
│                                      │  ☐ Auto-schedule reinspection     │
│                                      │    if failed (14 days)            │
└───────────────────────────────────┴──────────────────────────────────┘
```

### Layout (mobile — inspector in the field)

```
┌──────────────────────┐
│ ‹ Today's inspections │
├──────────────────────┤
│ 10:00  0 Keppen        │
│  ● Scheduled     [›]  │
├──────────────────────┤
│ 11:30  152 Church      │
│  ● Scheduled     [›]  │
└──────────────────────┘
   tap → full-screen inspection form:
   large Pass/Fail buttons, camera-capture
   photo upload (native file input with
   `capture="environment"`), findings
   textarea, one-thumb reachable submit.
```

### Interactions

- Schedule inspection (parcel + date + inspector).
- Assign inspector (dropdown of staff users — reuses the `users` table already filtered by role, similar to how User Management's role dropdown already works).
- Upload photos — direct file upload; needs object storage wiring (the `documents.storage_path` column already anticipates `s3://bucket/key`-style paths, so this can reuse that convention rather than inventing a new one).
- Mark pass/fail.
- **Auto-schedule reinspection on failure** — this is genuinely automatable given the scheduler already exists (`scheduler/scheduler_service.py` already has `daily_inspection_reminders`); a failed inspection could trigger a new scheduled-job-created row rather than needing a person to remember.

---

## 13. Contractor Work Orders Page

**Route:** `/admin/work-orders` — **the one section with no schema at all today.** Needs a new migration (`db/migrations/0006_work_orders.sql`) adding `contractors` and `work_orders` tables, following the exact conventions already established in `0002_full_schema.sql` (enum types for status, `REFERENCES parcels(id) ON DELETE CASCADE`, `created_by`/`created_at` audit columns, indexes on FK + status columns).

### Layout

```
┌──────────────────────────────────────────────────────────────────────┐
│  Work Orders                              [+ Create work order]       │
├──────────────────────────────────────────────────────────────────────┤
│ Parcel    Contractor    Type     SLA        Cost      Status          │
│ 30004..   Acme Demo     Demo     ⏱ 2d left  $4,200    ● In progress   │
│ 43002..   Green Lawns   Mowing   ⚠ Overdue   $150      ● Overdue       │
│ ...                                                                    │
├──────────────────────────────────────────────────────────────────────┤
│  Selected work order detail:                                          │
│  Contractor assignment · Cost tracking · Completion photos ·          │
│  [Approve invoice]                                                    │
└──────────────────────────────────────────────────────────────────────┘
```

### Proposed schema addition

```sql
CREATE TYPE work_order_status AS ENUM (
    'open', 'assigned', 'in_progress', 'completed', 'invoiced', 'paid', 'cancelled'
);

CREATE TABLE contractors (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    contact_email TEXT,
    contact_phone TEXT,
    is_active BOOLEAN NOT NULL DEFAULT true
);

CREATE TABLE work_orders (
    id SERIAL PRIMARY KEY,
    parcel_id TEXT NOT NULL REFERENCES parcels(id) ON DELETE CASCADE,
    contractor_id INTEGER REFERENCES contractors(id),
    type TEXT NOT NULL,           -- demolition, mowing, boarding, debris removal, ...
    status work_order_status NOT NULL DEFAULT 'open',
    sla_due_at TIMESTAMPTZ,
    cost NUMERIC(12,2),
    invoice_approved_by INTEGER REFERENCES users(id),
    created_by INTEGER REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ
);
CREATE INDEX idx_work_orders_parcel_id ON work_orders (parcel_id);
CREATE INDEX idx_work_orders_status ON work_orders (status);
CREATE INDEX idx_work_orders_sla_due_at ON work_orders (sla_due_at);
```

### Interactions

Create work order, assign contractor, upload completion photos (same storage convention as Inspections), approve invoice (`director`/`admin`, same permission tier as offer approval). SLA timers render as a countdown/overdue badge computed client-side from `sla_due_at` — no polling needed, just a `useEffect` interval re-render, same technique as any "time ago" display.

---

## 14. Reports Page

**Route:** `/admin/reports`

### Layout

```
┌──────────────────────────────────────────────────────────────────────┐
│  Reports                    [Date range: Last 30 days ▾] [Neighborhood▾]│
├──────────────────────────────────────────────────────────────────────┤
│  ┌ Monthly Acquisitions ┐ ┌ Monthly Dispositions ┐ ┌ Revenue ┐        │
│  │      chart            │ │      chart             │ │ chart  │      │
│  │ [Export PDF][Export Excel]                                        │
│  ├ Inspection Compliance ┤ ├ Contractor Performance ┤ ├ Neighborhood ┤│
│  │      chart            │ │      chart              │ │ Improvement ││
│  │                       │ │                          │ │   chart    ││
│  └───────────────────────┘ └──────────────────────────┘ └────────────┘│
└──────────────────────────────────────────────────────────────────────┘
```

### Data sourcing

`analytics.py` today only has `/counts` and `/summary`. Every report here needs a dedicated aggregate endpoint (`GET /analytics/reports/acquisitions?from=&to=`, etc.) — straightforward SQL `GROUP BY` work against tables that already exist for acquisitions/dispositions/revenue, but genuinely new for inspection-compliance and contractor-performance since those depend on the inspections API (currently missing) and work_orders table (currently nonexistent) respectively. Export uses this environment's existing `xlsx`/`pdf` generation tooling — no new library needed, just wiring.

---

## 15. Automation Page

**Route:** `/admin/automation`

This is the one section where the backend is **furthest ahead of the UI** — `scheduler/scheduler_service.py` already runs all of these jobs on a schedule via APScheduler:

| Job (already implemented) | Cadence |
|---|---|
| `weekly_revalidation` | weekly |
| `weekly_fusion_pipeline` (GIS/land-bank ingestion sync) | weekly |
| `monthly_discovery` | monthly |
| `daily_offer_deadline_reminders` | daily |
| `daily_inspection_reminders` | daily |
| `daily_document_expiration_alerts` | daily |
| `monthly_land_bank_report` | monthly |

None of these currently have a UI, an on/off toggle, a way to change their schedule without editing code, or a viewable run history/log. That's the entire scope of this page.

### Layout

```
┌──────────────────────────────────────────────────────────────────────┐
│  Automation                                                            │
├──────────────────────────────────────────────────────────────────────┤
│  Job                          Schedule      Last run     Status  Toggle│
│  Offer deadline reminders     Daily 8am     Today 8:00am  ✓ OK    ⏻ on │
│  Inspection reminders         Daily 8am     Today 8:00am  ✓ OK    ⏻ on │
│  Document expiration alerts   Daily 8am     Today 8:00am  ✓ OK    ⏻ on │
│  Monthly land bank report     1st @ 6am     Aug 1, 6:00am ✓ OK    ⏻ on │
│  Weekly GIS/fusion sync       Sun @ 2am     Aug 2, 2:00am ✓ OK    ⏻ on │
│  Weekly revalidation          Sun @ 3am     Aug 2, 3:00am ⚠ Warn  ⏻ on │
│  Monthly discovery            1st @ 4am     Aug 1, 4:00am ✓ OK    ⏻ on │
├──────────────────────────────────────────────────────────────────────┤
│  Run log (last 50 runs)                              [View full log →]│
└──────────────────────────────────────────────────────────────────────┘
```

### Implementation note

APScheduler doesn't persist run history or expose a remote toggle API out of the box — this page requires (a) a small `automation_runs` table the scheduler writes a row to on every job start/finish (status, duration, error if any), and (b) either APScheduler's `SQLAlchemyJobStore`/a Postgres-backed jobstore so pause/resume survives a restart, or a simpler `automation_config` table the scheduler checks before running each job (`if not enabled: skip`). The latter is less elegant but much less work and fits this codebase's existing lightweight-over-clever bias (e.g. the hand-rolled SQL migration runner instead of Alembic).

**Staff/director see this page read-only** (schedule + last-run + status, no toggle) — only `admin` gets the toggle/config controls, per the role table in §1.

---

## 16. Users & Roles Page

**Route:** `/admin/users` (admin only) — **the core of this already exists** from this session's work: `GET /auth/users`, `PUT /auth/users/{id}/role`, and a working table UI in `AdminDashboard.tsx`'s `UserManagement` component. This section is about extending that foundation into a full page.

### Layout

```
┌──────────────────────────────────────────────────────────────────────┐
│  Users & Roles                                    [+ Invite user]     │
├───────────────────────────────────┬──────────────────────────────────┤
│ Email          Name    Role  Active│  Permissions matrix for: staff   │
│ j@county.gov   J.Ramir staff  ✓    │  ┌─────────────┬───┬───┬───┬───┐ │
│ b@county.gov   B.Diaz  direct.✓    │  │             │pub│stf│dir│adm│ │
│ (you)          —       admin  ✓    │  ├ View parcels│ ✓ │ ✓ │ ✓ │ ✓ │ │
│                                     │  ├ Edit parcels│   │ ✓ │ ✓ │ ✓ │ │
│                                     │  ├ Approve off.│   │   │ ✓ │ ✓ │ │
│                                     │  ├ Manage users│   │   │   │ ✓ │ │
│                                     │  └─────────────┴───┴───┴───┴───┘│
├───────────────────────────────────┴──────────────────────────────────┤
│  Activity log (last 100 audit events)                  [View full →] │
│  Aug 4 14:22  admin promoted b@county.gov → director                 │
│  Aug 4 09:10  director approved offer #412                            │
└──────────────────────────────────────────────────────────────────────┘
```

### Interactions

- Add user / assign role — role assignment **exists** today (`PUT /auth/users/{id}/role`); "Add user" as an admin-initiated invite (vs. today's self-registration-only flow) is **new** and would need an invite-token email flow.
- Permissions matrix — **display only** is straightforward (the four roles and their gates are already enumerated across `require_role()` calls throughout `api/routes/*.py`; this table just needs to be generated from that, either hand-maintained or, better, introspected from the route definitions so it can't drift out of sync with the actual enforcement). Making the matrix *editable* (custom per-org permissions rather than the four fixed roles) is a much bigger lift — see Settings gap note in §17.
- Activity/login history — the `audit_log` table already exists and already gets written to by `register()`, offer approve/close, the new role-update endpoint, etc. This just needs a `GET /auth/audit-log` (or similar) read endpoint and a UI table — no new tracking logic needed, it's already capturing the data.

---

## 17. Settings Page

**Route:** `/admin/settings` (admin only)

This is the most open-ended section and, honestly, the one to be most conservative in scoping — "custom parcel statuses / custom workflows / custom approval chains" implies moving from the current *fixed* enum-based model (`parcel_status`, `disposition_status`, `offer_status` are all hardcoded Postgres `ENUM` types) to a *configurable* one, which is a materially larger architectural change than anything else in this spec.

### Recommendation: two-phase approach

**Phase 1 (straightforward, matches existing patterns):**
- Program configuration (which of `side_lot`/`standard_sale`/`rfp`/`demolition` are currently accepting applications — a simple settings table, checked by the existing offer-submission validation in `offers.py`'s `VALID_PROGRAMS`).
- Document template management (upload/edit the templates referenced in §10 and §11's "auto-generate decision letters"/"generate deed templates").

**Phase 2 (real scope, flag explicitly rather than hand-wave):**
- Custom parcel statuses beyond the fixed 7-value enum — requires migrating `parcels.status` off a Postgres `ENUM` to a foreign key against a `parcel_statuses` table the admin can edit, plus auditing every place in the codebase that currently does `status = 'available'`-style literal comparisons (there are several, e.g. `offers.py`'s `if parcel["status"] == "available":`).
- Custom approval chains — today approval is hardcoded to "`director` or `admin` approves" (`require_role("director", "admin")` in `offers.py`); a configurable chain (e.g. "two staff sign-offs then one director") is a workflow-engine-shaped problem, not a settings-page-shaped one. Recommend scoping this out of v1 and revisiting only if a specific county's process genuinely can't be represented by the fixed role hierarchy.

### Layout

```
┌──────────────────────────────────────────────────────────────────────┐
│  Settings                                                              │
├──────────────────────────────────────────────────────────────────────┤
│  Programs           [x] Side lot  [x] Standard sale  [ ] RFP  [x] Demo│
│  Document templates  Decision letter (approved) — [Edit] [Preview]    │
│                       Decision letter (denied)   — [Edit] [Preview]    │
│                       Side-lot deed              — [Edit] [Preview]    │
│  Custom statuses      (Phase 2 — not in v1)                            │
│  Custom approval chains (Phase 2 — not in v1, evaluate need first)     │
└──────────────────────────────────────────────────────────────────────┘
```

---

## 18. Cross-Cutting UX Behaviors

- **Loading state:** every async list/panel shows a skeleton (not a spinner-only blank) — matches the "Loading..." text pattern already used throughout the app, upgraded to skeleton rows for anything table-shaped.
- **Error state:** every fetch failure shows the actual error message inline (already the app's convention — `{error && <div className="text-red-600">Error: {error}</div>}` appears throughout `Parcels.tsx`, `AdminDashboard.tsx`, etc.) plus a retry action, never a silent failure.
- **Empty state:** every list has a specific empty-state message with a relevant next action (e.g. Work Orders: "No open work orders — [+ Create one]"), not a bare empty table — matches the pattern already built for the public Parcels page this session.
- **Optimistic UI + rollback:** status changes (approve, mark passed/failed, toggle automation) update immediately and roll back with an inline error if the request fails — matches the existing offer-approval interaction in `AdminDashboard.tsx`.
- **Confirmation for destructive/high-stakes actions:** reject an offer, deactivate a user, delete a document, cancel a work order — all route through `<ConfirmDialog>`.
- **Notifications:** a lightweight toast system for "Saved", "Offer approved", "Automation job failed" — currently the app has no toast infrastructure; recommend a small custom hook (`useToast`) rather than a new dependency, given the app's existing preference for hand-rolled-over-imported for small utility pieces (mirrors the hand-rolled `CameraIcon` decision earlier this session).

---

## 19. Accessibility Checklist (apply to every page above)

- [ ] All color-coded status indicators also carry an icon + text label
- [ ] All interactive elements keyboard-reachable in visual tab order
- [ ] Visible focus ring on every focusable element (not suppressed via `outline: none` without a replacement)
- [ ] Every icon-only button has `aria-label`
- [ ] Every form input has an associated `<label>` (already the app's convention)
- [ ] Modals/panels trap focus while open, restore focus to the trigger on close
- [ ] Async state changes announced via `aria-live="polite"` regions
- [ ] Color contrast ≥4.5:1 body text, ≥3:1 large text/graphics (palette in §5 pre-checked against this)
- [ ] Charts have a text-table fallback or accessible summary (not purely visual)
- [ ] Touch targets ≥44×44px on mobile (Inspections page especially)
- [ ] Page titles and headings follow a logical `<h1>`→`<h2>` hierarchy per page for screen-reader navigation

---

## 20. Implementation Roadmap

Sequenced by how much is already built vs. net-new, so the earliest phases ship fast and build confidence before tackling the two genuinely large gaps (Work Orders, Settings Phase 2).

**Phase 1 — Navigation shell + Overview (mostly wiring existing data)**
Sidebar nav, routing skeleton, Overview page against existing `/analytics/*` and `/parcels` endpoints (new aggregate queries for the metrics marked "New" in §8's table).

**Phase 2 — Parcel Inventory + Offers (extend existing pages)**
Upgrade the public-page filter/sort/pagination pattern into the 3-pane inventory view; extend `AdminDashboard.tsx`'s offer table into the fuller Offers page (add Deny + notes + scoring).

**Phase 3 — Inspections + Side-Lot (schema exists, API + UI net-new)**
Build `api/routes/inspections.py`, `api/routes/violations.py`, `api/routes/utilities.py`, `api/routes/documents.py` (all currently missing despite their tables existing) and the corresponding UI tabs/pages. Side-lot page (mostly a filtered view once Offers is done).

**Phase 4 — Reports + Automation UI (surface existing scheduler + new aggregates)**
Wire the automation run-log table and admin toggle; build the report aggregate endpoints.

**Phase 5 — Work Orders (genuinely new schema + full CRUD)**
New migration, new API routes, new UI — the single largest net-new slice of this spec.

**Phase 6 — Settings Phase 1, then evaluate Phase 2 need**
Program config + document templates first; revisit custom statuses/approval chains only if a real county workflow can't be represented otherwise.

---

## 21. Summary — What's Already Built vs. Net-New

| Already built, reuse as-is | New API routes needed | New schema needed |
|---|---|---|
| Auth/RBAC (`api/auth.py`, `AuthGuard`) | `inspections.py` | `work_orders`, `contractors` tables |
| User/role management (`/auth/users`) | `violations.py` | (everything else needed already exists in `db/migrations/0002_full_schema.sql`) |
| Offer approve/close workflow | `utilities.py` | |
| Parcel list/filter/sort/pagination pattern | `documents.py` | |
| Leaflet map + clustering | `analytics/reports/*` (trend, revenue, compliance, contractor-performance aggregates) | |
| Audit logging (`api/audit.py`) | `parcels/{id}/offers/{id}/reject` | |
| Scheduler jobs (7 automations) | `parcels/{id}/offers/{id}/score` | |
| Empty/error/loading state patterns | `automation/*` (toggle, run log) | |
| URL-synced filters | `analytics/reports/side-lot-matches` (adjacent-owner PostGIS query) | |
