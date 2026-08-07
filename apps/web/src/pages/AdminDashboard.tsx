import React, { useEffect, useState } from 'react';
import {
  fetchPendingOffers,
  approveOffer,
  fetchCountySettings,
  scoreOffer,
  CountySettings,
  closeDisposition,
  fetchUsers,
  updateUserRole,
  updateUserCounties,
  PendingOffer,
  User,
  UserRole,
  USER_ROLES,
} from '../lib/api';
import { useUserStore } from '../state/userStore';
import { Button } from '../components/ui/Button';
import { MICHIGAN_COUNTIES } from '../lib/michiganCounties';
import { LoadingState } from '../components/ui/Spinner';

export const AdminDashboard: React.FC = () => {
  const user = useUserStore((s) => s.user);
  const [offers, setOffers] = useState<PendingOffer[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyOfferId, setBusyOfferId] = useState<number | null>(null);

  const canDecide = user?.role === 'director' || user?.role === 'admin';
  const isAdmin = user?.role === 'admin';

  const load = () => {
    setLoading(true);
    setError(null);
    fetchPendingOffers()
      .then((res) => setOffers(res.results))
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  };

  useEffect(load, []);

  // County policy, keyed by lowercase county name. Loaded for exactly the
  // counties present in the queue rather than all 58 - a director sees one
  // or two, and fetching the rest would be 56 pointless requests.
  const [settings, setSettings] = useState<Record<string, CountySettings>>({});

  useEffect(() => {
    const counties = Array.from(
      new Set(offers.map((o) => o.county).filter(Boolean)),
    ).filter((c) => !(c.toLowerCase() in settings));
    if (counties.length === 0) return;

    Promise.all(
      counties.map((c) =>
        fetchCountySettings(c)
          .then((s) => [c.toLowerCase(), s] as const)
          // A settings read failing must not disable the queue. Falling
          // back to "no gate" is the safe direction: the API enforces the
          // rule regardless, so the worst case is the old behaviour of a
          // 409 on approve, not an approval that should not have happened.
          .catch(() => null),
      ),
    ).then((pairs) => {
      const next = Object.fromEntries(pairs.filter(Boolean) as (readonly [string, CountySettings])[]);
      if (Object.keys(next).length) setSettings((prev) => ({ ...prev, ...next }));
    });
  }, [offers, settings]);

  /**
   * Why this offer cannot be approved yet, or null if it can.
   *
   * The API already refuses an unscored approval with a 409. Duplicating the
   * check here is not redundancy for its own sake: a disabled button with a
   * reason is policy being explained, whereas an error appearing after a
   * click is indistinguishable from a bug. The server stays the enforcement
   * point - this is only ever an explanation of it.
   */
  const approvalBlockedReason = (offer: PendingOffer): string | null => {
    const policy = settings[(offer.county || '').toLowerCase()];
    if (!policy?.require_score_before_approval) return null;
    if (offer.score != null) return null;
    return `${offer.county} County requires a recorded score before approval.`;
  };

  const handleScore = async (offer: PendingOffer) => {
    const raw = window.prompt(`Score this offer 0-100 for ${offer.address || offer.parcel_id}:`);
    if (raw === null) return;
    const score = Number(raw);
    if (!Number.isFinite(score) || score < 0 || score > 100) {
      setActionError('Score must be a number between 0 and 100.');
      return;
    }
    const notes = window.prompt('Reason for this score (recorded on the offer):') || '';
    if (!notes.trim()) {
      setActionError('A written reason is required - it is what the audit trail records.');
      return;
    }
    setActionError(null);
    setBusyOfferId(offer.id);
    try {
      await scoreOffer(offer.parcel_id, offer.id, score, notes.trim());
      load();
    } catch (err) {
      setActionError((err as Error).message);
    } finally {
      setBusyOfferId(null);
    }
  };

  const handleApprove = async (offer: PendingOffer) => {
    setActionError(null);
    setBusyOfferId(offer.id);
    try {
      await approveOffer(offer.parcel_id, offer.id);
      load();
    } catch (err) {
      setActionError((err as Error).message);
    } finally {
      setBusyOfferId(null);
    }
  };

  const handleClose = async (offer: PendingOffer) => {
    setActionError(null);
    setBusyOfferId(offer.id);
    try {
      await closeDisposition(offer.parcel_id, offer.id);
      load();
    } catch (err) {
      setActionError((err as Error).message);
    } finally {
      setBusyOfferId(null);
    }
  };

  return (
    <div className="p-4">
      <h1 className="text-2xl font-bold mb-1">Admin Dashboard</h1>
      <p className="text-ink-muted mb-4">Signed in as {user?.email} ({user?.role})</p>

      <h2 className="text-lg font-semibold mb-2">Offers awaiting a decision</h2>
      {error && <div className="text-danger mb-4">Error: {error}</div>}
      {actionError && <div className="text-danger mb-4">Error: {actionError}</div>}
      {loading && <LoadingState />}

      {!loading && offers.length === 0 && !error && (
        <p className="text-ink-muted">No offers are currently awaiting a decision.</p>
      )}

      {offers.length > 0 && (
        <div className="overflow-x-auto">
        <table className="w-full text-sm border-collapse">
          <thead>
            <tr className="text-left border-b">
              <th className="p-2">Parcel</th>
              <th className="p-2">Program</th>
              <th className="p-2">Applicant</th>
              <th className="p-2">Offer</th>
              <th className="p-2">Status</th>
              <th className="p-2">Deadline</th>
              {canDecide && <th className="p-2">Actions</th>}
            </tr>
          </thead>
          <tbody>
            {offers.map((o) => (
              <tr key={o.id} className="border-b">
                <td className="p-2">
                  <a href={`/property/${encodeURIComponent(o.parcel_id)}`} className="text-brand-500 underline">
                    {o.address || o.parcel_id}
                  </a>
                </td>
                <td className="p-2">{o.program}</td>
                <td className="p-2">
                  {o.applicant_name}
                  <div className="text-ink-muted">{o.applicant_email}</div>
                </td>
                <td className="p-2">{o.offer_amount != null ? `$${o.offer_amount.toLocaleString()}` : '—'}</td>
                <td className="p-2">
                  {o.status}
                  {o.score != null && (
                    <div className="text-xs text-ink-muted">score {o.score}</div>
                  )}
                  {approvalBlockedReason(o) && (
                    // Stated in the row, not only as a tooltip: a tooltip is
                    // invisible on touch and to a screen reader.
                    <div className="text-xs text-warning mt-0.5">{approvalBlockedReason(o)}</div>
                  )}
                </td>
                <td className="p-2">{o.deadline_at ? new Date(o.deadline_at).toLocaleDateString() : '—'}</td>
                {canDecide && (
                  <td className="p-2 flex gap-2">
                    {o.status !== 'approved' ? (
                      <>
                        {o.score == null && (
                          <Button disabled={busyOfferId === o.id} onClick={() => handleScore(o)}>
                            Score
                          </Button>
                        )}
                        <Button
                          disabled={busyOfferId === o.id || approvalBlockedReason(o) != null}
                          onClick={() => handleApprove(o)}
                          title={approvalBlockedReason(o) ?? undefined}
                        >
                          Approve
                        </Button>
                      </>
                    ) : (
                      <Button disabled={busyOfferId === o.id} onClick={() => handleClose(o)}>
                        Close sale
                      </Button>
                    )}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}

      {isAdmin && <UserManagement currentUserId={user?.id ?? null} />}
    </div>
  );
};

const UserManagement: React.FC<{ currentUserId: number | null }> = ({ currentUserId }) => {
  const [users, setUsers] = useState<User[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyUserId, setBusyUserId] = useState<number | null>(null);

  const load = () => {
    setLoading(true);
    setError(null);
    fetchUsers()
      .then(setUsers)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  };

  useEffect(load, []);

  const handleRoleChange = async (targetUser: User, role: UserRole) => {
    setError(null);
    setBusyUserId(targetUser.id);
    try {
      const updated = await updateUserRole(targetUser.id, role);
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusyUserId(null);
    }
  };

  return (
    <div className="mt-8">
      <h2 className="text-lg font-semibold mb-2">User management</h2>
      {error && <div className="text-danger mb-4">Error: {error}</div>}
      {loading && <LoadingState />}

      {!loading && users.length > 0 && (
        <div className="overflow-x-auto">
        <table className="w-full text-sm border-collapse">
          <thead>
            <tr className="text-left border-b">
              <th className="p-2">Email</th>
              <th className="p-2">Name</th>
              <th className="p-2">Role</th>
              <th className="p-2">Counties</th>
            </tr>
          </thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id} className="border-b">
                <td className="p-2">{u.email}</td>
                <td className="p-2">{u.full_name || '—'}</td>
                <td className="p-2">
                  <select
                    className="border rounded px-2 py-1"
                    value={u.role}
                    disabled={busyUserId === u.id || u.id === currentUserId}
                    onChange={(e) => handleRoleChange(u, e.target.value as UserRole)}
                  >
                    {USER_ROLES.map((r) => (
                      <option key={r} value={r}>{r}</option>
                    ))}
                  </select>
                  {u.id === currentUserId && (
                    <span className="text-xs text-ink-muted ml-2">(you)</span>
                  )}
                </td>
                <td className="p-2">
                  <CountyRightsCell
                    targetUser={u}
                    onUpdated={(updated) =>
                      setUsers((prev) => prev.map((x) => (x.id === updated.id ? updated : x)))
                    }
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}
    </div>
  );
};

const CountyRightsCell: React.FC<{ targetUser: User; onUpdated: (u: User) => void }> = ({
  targetUser,
  onUpdated,
}) => {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<string[]>(targetUser.counties);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setDraft(targetUser.counties);
  }, [targetUser.counties]);

  // Admins implicitly have every county — county-rights grants are only
  // meaningful for staff/director accounts.
  if (targetUser.role === 'admin') {
    return <span className="text-xs text-ink-muted">All counties</span>;
  }

  const toggle = (county: string) => {
    setDraft((prev) => (prev.includes(county) ? prev.filter((c) => c !== county) : [...prev, county]));
  };

  const handleSave = async () => {
    setSaving(true);
    setError(null);
    try {
      const updated = await updateUserCounties(targetUser.id, draft);
      onUpdated(updated);
      setOpen(false);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  };

  const handleCancel = () => {
    setDraft(targetUser.counties);
    setError(null);
    setOpen(false);
  };

  return (
    <div className="relative">
      <button type="button" className="text-brand-500 underline text-xs" onClick={() => setOpen((v) => !v)}>
        {targetUser.counties.length === 0
          ? 'None'
          : `${targetUser.counties.length} count${targetUser.counties.length === 1 ? 'y' : 'ies'}`}
      </button>

      {open && (
        <div className="absolute z-10 mt-1 w-64 max-h-64 overflow-y-auto bg-card border border-surface-200 rounded-xl shadow-sm p-2 text-left">
          {error && <div className="text-danger text-xs mb-1">{error}</div>}
          {MICHIGAN_COUNTIES.map((c) => (
            <label key={c} className="flex items-center gap-2 text-xs py-0.5 font-normal">
              <input type="checkbox" checked={draft.includes(c)} onChange={() => toggle(c)} />
              {c}
            </label>
          ))}
          <div className="flex gap-3 mt-2 pt-2 border-t items-center">
            <Button disabled={saving} onClick={handleSave}>
              {saving ? 'Saving...' : 'Save'}
            </Button>
            <button type="button" className="text-xs text-ink-muted" onClick={handleCancel}>
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
