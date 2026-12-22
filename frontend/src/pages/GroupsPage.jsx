import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Users, Plus, Link2, ArrowRight, Crown, ShieldCheck } from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { formatINR } from '../utils/constants';
import { ErrorAlert } from '../components/ErrorAlert';

function extractToken(raw) {
  const trimmed = String(raw || '').trim();
  if (!trimmed) return '';
  try {
    if (trimmed.includes('token=')) {
      const url = new URL(trimmed, window.location.origin);
      return url.searchParams.get('token') || trimmed;
    }
  } catch {
    // not a URL
  }
  return trimmed;
}

export function GroupsPage() {
  const { token } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();

  const [groups, setGroups] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [groupName, setGroupName] = useState('');
  const [budget, setBudget] = useState('');
  const [creating, setCreating] = useState(false);

  const [joinInput, setJoinInput] = useState('');
  const [joining, setJoining] = useState(false);

  const loadGroups = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const list = await apiRequest('/groups', { token });
      setGroups(Array.isArray(list) ? list : []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    loadGroups();
  }, [loadGroups]);

  const handleCreate = async (e) => {
    e.preventDefault();
    if (groupName.trim().length < 2) return;
    setCreating(true);
    setError('');
    try {
      const body = { name: groupName.trim() };
      if (budget) body.active_budget_inr = Number(budget);
      const res = await apiRequest('/groups', { method: 'POST', token, body });
      toast.success('Group order created! Share the invite link with friends.');
      navigate(`/groups/${res.group.id}`, { state: { initialInviteToken: res.invite_token } });
    } catch (err) {
      setError(err.message);
    } finally {
      setCreating(false);
    }
  };

  const handleJoin = async (e) => {
    e.preventDefault();
    const inviteToken = extractToken(joinInput);
    if (!inviteToken) return;
    setJoining(true);
    setError('');
    try {
      const grp = await apiRequest('/groups/join', {
        method: 'POST',
        token,
        body: { invite_token: inviteToken },
      });
      toast.success(`Joined "${grp.name}"!`);
      navigate(`/groups/${grp.id}`);
    } catch (err) {
      setError(err.message);
    } finally {
      setJoining(false);
    }
  };

  return (
    <div className="mx-auto max-w-5xl space-y-8 px-4 py-8 sm:px-6 lg:px-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-orange-50 px-3 py-1 text-xs font-bold text-orange-700">
            <Users className="h-3.5 w-3.5" />
            Shared Cart · Group Orders
          </span>
          <h1 className="mt-2 text-3xl font-extrabold tracking-tight text-stone-900">
            Order Together Safely
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-stone-600">
            Invite friends with an expiring link. Everyone adds dishes under their own diet &amp;
            allergen rules; shared dishes automatically enforce every consumer&apos;s restrictions.
          </p>
        </div>
      </div>

      <ErrorAlert message={error} />

      <div className="grid gap-5 md:grid-cols-2">
        {/* Create Group */}
        <form
          onSubmit={handleCreate}
          className="rounded-3xl border border-stone-200 bg-white p-6 shadow-xs"
        >
          <div className="flex items-center gap-2 text-base font-extrabold text-stone-900">
            <Plus className="h-5 w-5 text-orange-600" />
            Start a Group Order
          </div>
          <p className="mt-1 text-xs text-stone-500">
            You become the host and control final preview, high-value approval, and checkout.
          </p>
          <div className="mt-4 space-y-3">
            <div>
              <label htmlFor="group-name" className="block text-xs font-semibold text-stone-700">
                Group Name
              </label>
              <input
                id="group-name"
                type="text"
                required
                minLength={2}
                maxLength={120}
                value={groupName}
                onChange={(e) => setGroupName(e.target.value)}
                placeholder="e.g., Friday Office Lunch"
                className="mt-1 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm focus:border-orange-500 focus:outline-none"
              />
            </div>
            <div>
              <label htmlFor="group-budget" className="block text-xs font-semibold text-stone-700">
                Group Budget Cap (optional ₹)
              </label>
              <input
                id="group-budget"
                type="number"
                min={50}
                max={100000}
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
                placeholder="e.g., 1500"
                className="mt-1 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm focus:border-orange-500 focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={creating || groupName.trim().length < 2}
              className="w-full rounded-xl bg-orange-600 px-4 py-2.5 text-sm font-bold text-white shadow-sm transition hover:bg-orange-700 disabled:opacity-50"
            >
              {creating ? 'Creating…' : 'Create Group & Get Invite Link'}
            </button>
          </div>
        </form>

        {/* Join Group */}
        <form
          onSubmit={handleJoin}
          className="rounded-3xl border border-stone-200 bg-white p-6 shadow-xs"
        >
          <div className="flex items-center gap-2 text-base font-extrabold text-stone-900">
            <Link2 className="h-5 w-5 text-indigo-600" />
            Join with an Invite Link
          </div>
          <p className="mt-1 text-xs text-stone-500">
            Paste the invitation link or token shared by your host. Tokens expire automatically and
            can be revoked anytime.
          </p>
          <div className="mt-4 space-y-3">
            <div>
              <label htmlFor="invite-token" className="block text-xs font-semibold text-stone-700">
                Invite Link or Token
              </label>
              <input
                id="invite-token"
                type="text"
                required
                value={joinInput}
                onChange={(e) => setJoinInput(e.target.value)}
                placeholder="https://.../groups/join?token=..."
                className="mt-1 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={joining || !joinInput.trim()}
              className="w-full rounded-xl bg-stone-900 px-4 py-2.5 text-sm font-bold text-white shadow-sm transition hover:bg-stone-800 disabled:opacity-50"
            >
              {joining ? 'Joining…' : 'Join Group'}
            </button>
            <p className="flex items-start gap-1.5 text-[11px] text-stone-500">
              <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
              Other members only see your display name, diet &amp; allergens — never your email,
              phone, or home address.
            </p>
          </div>
        </form>
      </div>

      {/* My Groups */}
      <section>
        <h2 className="text-lg font-extrabold text-stone-900">Your Groups</h2>
        {loading ? (
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <div className="h-28 animate-pulse rounded-2xl bg-stone-200/70" />
            <div className="h-28 animate-pulse rounded-2xl bg-stone-200/70" />
          </div>
        ) : groups.length === 0 ? (
          <div className="mt-3 rounded-2xl border border-dashed border-stone-300 bg-white px-6 py-10 text-center text-sm text-stone-500">
            You haven&apos;t created or joined any group orders yet.
          </div>
        ) : (
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {groups.map((g) => (
              <Link
                key={g.id}
                to={`/groups/${g.id}`}
                className="group flex flex-col justify-between rounded-2xl border border-stone-200 bg-white p-5 shadow-xs transition hover:border-orange-300 hover:shadow-sm"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-base font-bold text-stone-900">{g.name}</span>
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                        g.status === 'OPEN'
                          ? 'bg-emerald-50 text-emerald-700'
                          : g.status === 'ORDERED'
                            ? 'bg-indigo-50 text-indigo-700'
                            : 'bg-stone-100 text-stone-600'
                      }`}
                    >
                      {g.status}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-stone-500">
                    {g.restaurant_name || 'No restaurant selected yet'} · {g.participants.length}{' '}
                    {g.participants.length === 1 ? 'member' : 'members'} · {g.total_quantity} items
                  </p>
                </div>
                <div className="mt-4 flex items-center justify-between border-t border-stone-100 pt-3 text-xs">
                  <span className="inline-flex items-center gap-1 font-semibold text-stone-700">
                    {g.is_host && <Crown className="h-3.5 w-3.5 text-amber-500" />}
                    {g.is_host ? 'Host' : 'Member'} · Total {formatINR(g.total_inr)}
                  </span>
                  <span className="inline-flex items-center gap-1 font-semibold text-orange-600 group-hover:translate-x-0.5 transition">
                    Open <ArrowRight className="h-3.5 w-3.5" />
                  </span>
                </div>
              </Link>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
