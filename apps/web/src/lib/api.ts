// --- Request plumbing ----------------------------------------------------

/**
 * Message shown whenever the API cannot be reached at all, as opposed to
 * reached-and-failed. Kept as one string so every screen says the same
 * thing and nobody has to guess whether two different wordings mean two
 * different problems.
 */
export const API_UNREACHABLE =
  'Cannot reach the API server. It may not be running — start it with ' +
  '`uvicorn api.server:app --reload`, then reload this page.';

/** Thrown when the API is unreachable, so callers can special-case it. */
export class ApiUnreachableError extends Error {
  constructor() {
    super(API_UNREACHABLE);
    this.name = 'ApiUnreachableError';
  }
}

/**
 * Distinguishing "the server is down" from "the server returned an error"
 * is harder than it looks, and the two need different messages: one is
 * "start the API", the other is "there is a bug".
 *
 * Three cases, because the answer differs by environment:
 *
 * 1. fetch() itself rejects (TypeError). Nothing answered on the socket.
 *    This is what production looks like when the API is down.
 *
 * 2. 502 / 503 / 504. A proxy or ingress answered on the API's behalf to
 *    say it could not reach the API.
 *
 * 3. A 500 with a non-JSON body. This is the DEV case and the reason the
 *    naive check fails: Vite's proxy does not pass through a connection
 *    refusal, it synthesises its own 500. fetch() resolves happily, so
 *    case 1 never fires and the UI reports "500" for a server that was
 *    never running. A real FastAPI 500 always carries a JSON body with a
 *    `detail` key, so the body - not the status - is the discriminator.
 */
async function request(input: string, init?: RequestInit): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(input, init);
  } catch {
    // Case 1. fetch only rejects on network-level failure; HTTP errors
    // resolve normally.
    throw new ApiUnreachableError();
  }

  // Case 2.
  if (res.status === 502 || res.status === 503 || res.status === 504) {
    throw new ApiUnreachableError();
  }

  // Case 3.
  if (res.status === 500 && !(res.headers.get('content-type') || '').includes('json')) {
    throw new ApiUnreachableError();
  }

  return res;
}

/**
 * Pulls FastAPI's `{"detail": ...}` out of an error response.
 *
 * Preferring the server's own message over a status code matters for the
 * cases users actually hit: "Wayne County requires an offer to be scored
 * before approval" is actionable, "409" is not.
 */
async function errorMessage(res: Response, fallback: string): Promise<string> {
  try {
    const body = await res.json();
    const detail = body?.detail;
    if (typeof detail === 'string' && detail.trim()) return detail;
    // Pydantic validation errors arrive as an array of objects.
    if (Array.isArray(detail) && detail.length) {
      const first = detail[0];
      if (typeof first?.msg === 'string') return first.msg;
    }
  } catch {
    /* non-JSON body; fall through */
  }
  return `${fallback} (HTTP ${res.status})`;
}

/** GET returning JSON, with unreachable-vs-broken already sorted out. */
async function getJson<T>(url: string, fallback: string): Promise<T> {
  const res = await request(url);
  if (!res.ok) throw new Error(await errorMessage(res, fallback));
  return res.json() as Promise<T>;
}

export type TaxStatus = 'current' | 'delinquent' | 'distressed' | 'unknown';

export interface Parcel {
  parcel_id: string;
  county: string;
  address: string;
  zip: string | null;
  owner: string;
  zoning_code: string;
  area_sqft: number;
  assessed_value: number;
  // Added by db/migrations/0008_parcel_tax_status.sql (backfilled
  // "unknown" for pre-existing rows). Optional on the type since older
  // cached API responses / not-yet-migrated environments may omit it —
  // treat missing the same as 'unknown' rather than assuming a value.
  tax_status?: TaxStatus;
  // parcels.geom is geometry(Geometry,4326) and genuinely holds a mix:
  // scraped land bank rows are Point centroids, rows backfilled from county
  // GIS (db/backfill_gis.py) are real Polygon/MultiPolygon boundaries. Typing
  // this as Point was a lie that happened to hold until the first polygon
  // landed — do NOT index coordinates directly; use `centroid` for pins.
  geometry: {
    type: 'Point' | 'Polygon' | 'MultiPolygon' | string;
    coordinates: unknown;
  };
  // Server-computed ST_PointOnSurface — always a Point, always inside the
  // parcel. This is what map markers should use.
  centroid?: {
    type: 'Point';
    coordinates: [number, number];
  } | null;
  landbank: { program: string; status: string; photo_url: string | null; listing_url: string | null } | null;
}

export interface ParcelListResponse {
  total: number;
  page: number;
  limit: number;
  results: Parcel[];
}

export async function fetchParcels(params: Record<string, string | number> = {}): Promise<ParcelListResponse> {
  const qs = new URLSearchParams(
    Object.entries(params).reduce((acc, [k, v]) => {
      acc[k] = String(v);
      return acc;
    }, {} as Record<string, string>),
  );
  return getJson<ParcelListResponse>(`/api/parcels?${qs.toString()}`, 'Could not load parcels');
}

export interface ParcelMapPointsResponse {
  count: number;
  /** True when the backend cap was hit and the map is showing a subset. */
  truncated: boolean;
  results: Parcel[];
}

/**
 * All parcels matching the filters, unpaginated, for map rendering.
 *
 * Deliberately separate from fetchParcels(): that endpoint caps limit at
 * 200 to back the paginated table, so a map fed from it only ever plots the
 * current page. Same filter params, no page/sort/limit.
 */
export async function fetchParcelMapPoints(
  params: Record<string, string | number> = {},
): Promise<ParcelMapPointsResponse> {
  const qs = new URLSearchParams(
    Object.entries(params).reduce((acc, [k, v]) => {
      acc[k] = String(v);
      return acc;
    }, {} as Record<string, string>),
  );
  const res = await request(`/api/parcels/map-points?${qs.toString()}`);
  if (!res.ok) {
    throw new Error(await errorMessage(res, 'Could not load map points'));
  }
  return res.json();
}

export async function fetchPrograms(): Promise<string[]> {
  const data = await getJson<{ programs: string[] }>('/api/parcels/programs', 'Could not load programs');
  return data.programs;
}

export async function fetchCounties(): Promise<string[]> {
  const data = await getJson<{ counties: string[] }>('/api/parcels/counties', 'Could not load counties');
  return data.counties;
}

export async function fetchZoningCodes(): Promise<string[]> {
  const data = await getJson<{ zoning_codes: string[] }>(
    '/api/parcels/zoning-codes',
    'Could not load zoning codes',
  );
  return data.zoning_codes;
}

export async function fetchLandbankStatuses(): Promise<string[]> {
  const data = await getJson<{ statuses: string[] }>(
    '/api/parcels/landbank-statuses',
    'Could not load land bank statuses',
  );
  return data.statuses;
}

// Reuses the existing GET /api/search?q= endpoint (api/routes/search.py) —
// already implemented (id/address/owner/land-bank program+status ILIKE
// match, built on the same PARCEL_SELECT as fetchParcels so results are
// full Parcel records) but never wired to a frontend caller before
// GlobalSearch needed it. Deliberately not building a second search
// implementation.
export async function searchParcels(q: string): Promise<{ count: number; results: Parcel[] }> {
  return getJson<{ count: number; results: Parcel[] }>(
    `/api/search?q=${encodeURIComponent(q)}`,
    'Search failed',
  );
}

export async function fetchParcel(id: string): Promise<Parcel> {
  const res = await request(`/api/parcels/${encodeURIComponent(id)}`);
  if (!res.ok) {
    // 404 keeps its own wording: "not found" is a normal outcome of
    // following a stale link, not a failure worth alarming anyone about.
    throw new Error(
      res.status === 404 ? 'Parcel not found' : await errorMessage(res, 'Could not load parcel'),
    );
  }
  return res.json();
}

// --- Auth ----------------------------------------------------------------
// Token is persisted to localStorage so a page refresh doesn't drop the
// session; userStore.ts hydrates from getToken()/fetchMe() on app load.

const TOKEN_KEY = 'housing_ecosystem_token';

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

function setToken(token: string | null) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export interface User {
  id: number;
  email: string;
  full_name: string | null;
  role: string;
  // Explicit county-rights grants — which counties this account may manage
  // on the County Dashboard. Ignored/irrelevant for 'admin' accounts,
  // which implicitly have every county regardless of this list.
  counties: string[];
}

// Goes through request(), so every authenticated call gets the same
// unreachable-vs-broken treatment as the public ones. This covers the
// staff workflow - offers, settings, admin - which is the half of the app
// being demoed.
async function apiFetch(path: string, options: RequestInit = {}): Promise<Response> {
  const token = getToken();
  const headers = new Headers(options.headers);
  if (token) headers.set('Authorization', `Bearer ${token}`);
  return request(`/api${path}`, { ...options, headers });
}

async function apiJson<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await apiFetch(path, options);
  if (!res.ok) {
    throw new Error(await errorMessage(res, 'Request failed'));
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

function jsonBody(body: unknown): RequestInit {
  return { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
}

export async function fetchMe(): Promise<User> {
  return apiJson<User>('/auth/me');
}

// --- Admin: user/role management -----------------------------------------
// Self-registration (register(), above) always creates a 'public' account;
// promoting anyone to staff/director/admin has to go through an existing
// admin via these two endpoints. See db/promote_user.py for how to create
// the very first admin account (these endpoints are admin-only, so there's
// a bootstrap step outside the app for that one).

export const USER_ROLES = ['public', 'staff', 'director', 'admin'] as const;
export type UserRole = (typeof USER_ROLES)[number];

export async function fetchUsers(): Promise<User[]> {
  return apiJson<User[]>('/auth/users');
}

export async function updateUserRole(userId: number, role: UserRole): Promise<User> {
  return apiJson<User>(`/auth/users/${userId}/role`, {
    method: 'PUT',
    ...jsonBody({ role }),
  });
}

// Replace-all semantics: the full list of counties passed becomes this
// user's complete set of county-rights grants.
export async function updateUserCounties(userId: number, counties: string[]): Promise<User> {
  return apiJson<User>(`/auth/users/${userId}/counties`, {
    method: 'PUT',
    ...jsonBody({ counties }),
  });
}

export async function login(email: string, password: string): Promise<User> {
  const form = new URLSearchParams();
  form.set('username', email);
  form.set('password', password);
  const res = await request('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: form,
  });
  if (!res.ok) {
    // 401 keeps its own wording - a wrong password is the expected case
    // here, and echoing the server's generic text would be worse. Anything
    // else surfaces the server's own message, which is how today's
    // "login returns 500 for every user" would have been visible from the
    // browser instead of only from the uvicorn console.
    throw new Error(
      res.status === 401
        ? 'Incorrect email or password'
        : await errorMessage(res, 'Login failed'),
    );
  }
  const data: { access_token: string } = await res.json();
  setToken(data.access_token);
  try {
    return await fetchMe();
  } catch (err) {
    setToken(null);
    throw err;
  }
}

export function logout() {
  setToken(null);
}

export async function register(email: string, password: string, fullName?: string): Promise<User> {
  return apiJson<User>('/auth/register', {
    method: 'POST',
    ...jsonBody({ email, password, full_name: fullName || null }),
  });
}

// --- Offers / disposition workflow ---------------------------------------

export interface OfferRequest {
  program: string;
  applicant_name: string;
  applicant_email: string;
  applicant_phone?: string;
  offer_amount?: number;
  notes?: string;
}

export interface Offer {
  id: number;
  parcel_id: string;
  disposition_id: number;
  program: string;
  status: string;
  applicant_name: string;
  applicant_email: string;
  offer_amount: number | null;
}

export async function submitOffer(parcelId: string, body: OfferRequest): Promise<Offer> {
  return apiJson<Offer>(`/parcels/${encodeURIComponent(parcelId)}/offer`, {
    method: 'POST',
    ...jsonBody(body),
  });
}

export interface PendingOffer extends Offer {
  address: string;
  county: string;
  /** null until a reviewer records one. Drives the approval gate below. */
  score: number | null;
  deadline_at: string | null;
  created_at: string;
}

/**
 * Effective county policy. Always populated - the API returns defaults with
 * `configured: false` rather than 404 for a county nobody has set up, so
 * callers never need a null check around a policy decision.
 */
export interface CountySettings {
  county: string;
  configured: boolean;
  offer_deadline_days: number;
  require_score_before_approval: boolean;
  enabled_programs: string[];
  contact_name: string | null;
  contact_email: string | null;
  portal_notice: string | null;
}

export async function fetchCountySettings(county: string): Promise<CountySettings> {
  return apiJson<CountySettings>(`/settings/${encodeURIComponent(county)}`);
}

export async function scoreOffer(
  parcelId: string,
  offerId: number,
  score: number,
  notes: string,
): Promise<Offer> {
  return apiJson<Offer>(`/parcels/${encodeURIComponent(parcelId)}/score`, {
    method: 'POST',
    ...jsonBody({ offer_id: offerId, score, notes }),
  });
}

export async function fetchPendingOffers(county?: string): Promise<{ count: number; results: PendingOffer[] }> {
  const qs = county ? `?county=${encodeURIComponent(county)}` : '';
  return apiJson(`/parcels/offers/pending${qs}`);
}

export async function approveOffer(parcelId: string, offerId: number): Promise<Offer> {
  return apiJson<Offer>(`/parcels/${encodeURIComponent(parcelId)}/approve`, {
    method: 'POST',
    ...jsonBody({ offer_id: offerId }),
  });
}

export async function closeDisposition(parcelId: string, offerId: number): Promise<{ status: string }> {
  return apiJson(`/parcels/${encodeURIComponent(parcelId)}/close`, {
    method: 'POST',
    ...jsonBody({ offer_id: offerId }),
  });
}
