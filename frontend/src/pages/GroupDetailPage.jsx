import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  Crown,
  Copy,
  RefreshCw,
  ShieldAlert,
  Trash2,
  Plus,
  Minus,
  Users,
  Lock,
  Radio,
  Ban,
  LogOut,
  CheckCircle2,
} from 'lucide-react';
import { apiRequest } from '../api/client';
import { streamSseRequest } from '../api/sse';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { formatINR } from '../utils/constants';
import { DishImage } from '../components/DishImage';
import { ErrorAlert } from '../components/ErrorAlert';

export function GroupDetailPage() {
  const { groupId } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const { token, logout } = useAuth();
  const toast = useToast();

  const [group, setGroup] = useState(null);
  const [inviteToken, setInviteToken] = useState(location.state?.initialInviteToken || '');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [liveConnected, setLiveConnected] = useState(false);

  // Add item form (by exact dish ID)
  const [dishId, setDishId] = useState('');
  const [qty, setQty] = useState(1);
  const [isShared, setIsShared] = useState(false);
  const [sharedConsumers, setSharedConsumers] = useState([]);
  const [replacePrompt, setReplacePrompt] = useState(null);

  // Host two-stage confirmation state
  const [preview, setPreview] = useState(null);
  const [highValueApproval, setHighValueApproval] = useState(null);

  const sseAbortRef = useRef(null);

  const loadGroup = useCallback(async () => {
    setError('');
    try {
      const data = await apiRequest(`/groups/${groupId}`, { token });
      setGroup(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [groupId, token]);

  useEffect(() => {
    loadGroup();
  }, [loadGroup]);

  // Lightweight authenticated SSE sync (zero Gemini calls)
  useEffect(() => {
    if (!groupId || !token) return undefined;
    sseAbortRef.current?.abort();
    const controller = new AbortController();
    sseAbortRef.current = controller;

    streamSseRequest(`/groups/${groupId}/stream`, {
      method: 'GET',
      token,
      signal: controller.signal,
      onUnauthorized: (msg) => logout(msg),
      onEvent: (eventName, payload) => {
        if (eventName === 'group_update' && payload?.id) {
          setLiveConnected(true);
          setGroup((prev) => {
            if (prev && prev.version !== payload.version) {
              setPreview(null);
              setHighValueApproval(null);
            }
            return payload;
          });
        } else if (eventName === 'stream_end') {
          setLiveConnected(false);
        }
      },
    }).catch(() => {
      setLiveConnected(false);
    });

    return () => {
      controller.abort();
      setLiveConnected(false);
    };
  }, [groupId, token, logout]);

  const inviteUrl = inviteToken
    ? `${window.location.origin}/groups/join?token=${encodeURIComponent(inviteToken)}`
    : '';

  const copyInvite = async () => {
    if (!inviteUrl) return;
    try {
      await navigator.clipboard.writeText(inviteUrl);
      toast.success('Invite link copied!');
    } catch {
      toast.info('Copy the link from the box below.');
    }
  };

  const handleRotateInvite = async () => {
    setBusy(true);
    setError('');
    try {
      const res = await apiRequest(`/groups/${groupId}/invite/rotate`, { method: 'POST', token });
      setInviteToken(res.invite_token);
      toast.success('Generated a fresh invite link. Previous link is now revoked.');
      await loadGroup();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleRevokeInvite = async () => {
    setBusy(true);
    setError('');
    try {
      const res = await apiRequest(`/groups/${groupId}/invite/revoke`, { method: 'POST', token });
      setGroup(res);
      setInviteToken('');
      toast.info('Invitation link revoked.');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleAddItem = async (e, { replace = false } = {}) => {
    if (e) e.preventDefault();
    const cleaned = dishId.trim().toUpperCase();
    if (!/^D\d{4}$/.test(cleaned)) {
      setError('Enter an exact dish ID such as D0001.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const res = await apiRequest(`/groups/${groupId}/items`, {
        method: 'POST',
        token,
        body: {
          dish_id: cleaned,
          quantity: Number(qty),
          is_shared: isShared,
          shared_consumer_ids: isShared ? sharedConsumers : [],
          replace_group_cart: replace,
        },
      });
      setGroup(res);
      setPreview(null);
      setHighValueApproval(null);
      setReplacePrompt(null);
      setDishId('');
      setQty(1);
      toast.success(`Added ${cleaned} to the group cart.`);
    } catch (err) {
      if (err.code === 'GROUP_RESTAURANT_CONFLICT') {
        setReplacePrompt({ dishId: cleaned, message: err.message });
      } else {
        setError(err.message);
      }
    } finally {
      setBusy(false);
    }
  };

  const handleUpdateQty = async (itemId, nextQty) => {
    if (nextQty < 1 || nextQty > 50) return;
    setBusy(true);
    setError('');
    try {
      const res = await apiRequest(`/groups/${groupId}/items/${itemId}`, {
        method: 'PATCH',
        token,
        body: { quantity: nextQty },
      });
      setGroup(res);
      setPreview(null);
      setHighValueApproval(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleRemoveItem = async (itemId) => {
    setBusy(true);
    setError('');
    try {
      const res = await apiRequest(`/groups/${groupId}/items/${itemId}`, {
        method: 'DELETE',
        token,
      });
      setGroup(res);
      setPreview(null);
      setHighValueApproval(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleLeave = async () => {
    setBusy(true);
    try {
      await apiRequest(`/groups/${groupId}/leave`, { method: 'POST', token });
      toast.info('Left the group.');
      navigate('/groups');
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  const handleCloseGroup = async () => {
    setBusy(true);
    try {
      const res = await apiRequest(`/groups/${groupId}/close`, { method: 'POST', token });
      setGroup(res);
      setPreview(null);
      setHighValueApproval(null);
      toast.info('Group closed.');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handlePreview = async () => {
    setBusy(true);
    setError('');
    setHighValueApproval(null);
    try {
      const res = await apiRequest(`/groups/${groupId}/preview`, {
        method: 'POST',
        token,
        body: {},
      });
      setPreview(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleApproveHighValue = async () => {
    if (!preview) return;
    setBusy(true);
    setError('');
    try {
      const res = await apiRequest(
        `/groups/${groupId}/confirmations/${encodeURIComponent(preview.confirmation_id)}/approve-high-value`,
        {
          method: 'POST',
          token,
          body: { expected_total_inr: preview.total_inr },
        }
      );
      setHighValueApproval(res);
      toast.success('High-value group order approved. Click Confirm & Place Order.');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handlePlaceOrder = async () => {
    if (!preview) return;
    setBusy(true);
    setError('');
    try {
      const order = await apiRequest(`/groups/${groupId}/place-order`, {
        method: 'POST',
        token,
        body: {
          confirmation_id: preview.confirmation_id,
          high_value_approval_id: highValueApproval?.high_value_approval_id || null,
        },
      });
      toast.success(`Group order placed! (${order.status})`);
      navigate(`/orders/${order.id}/track`);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const toggleConsumer = (pid) => {
    setSharedConsumers((prev) =>
      prev.includes(pid) ? prev.filter((id) => id !== pid) : [...prev, pid]
    );
  };

  if (loading) {
    return (
      <div className="mx-auto max-w-5xl px-4 py-12">
        <div className="h-44 animate-pulse rounded-3xl bg-stone-200/80" />
      </div>
    );
  }

  if (!group) {
    return (
      <div className="mx-auto max-w-xl px-4 py-12">
        <ErrorAlert message={error || 'Group not found.'} />
        <Link to="/groups" className="mt-4 inline-flex text-sm font-semibold text-orange-600">
          ← Back to Groups
        </Link>
      </div>
    );
  }

  const isOpen = group.status === 'OPEN';
  const needsHV = Boolean(preview?.requires_high_value_reconfirm && !highValueApproval);

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-8 sm:px-6 lg:px-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link
          to="/groups"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-stone-600 hover:text-orange-600"
        >
          <ArrowLeft className="h-4 w-4" />
          All Groups
        </Link>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-bold ${
            liveConnected ? 'bg-emerald-50 text-emerald-700' : 'bg-stone-100 text-stone-600'
          }`}
        >
          <Radio className={`h-3 w-3 ${liveConnected ? 'animate-pulse' : ''}`} />
          {liveConnected ? 'Live sync active' : 'Manual refresh'}
        </span>
      </div>

      <ErrorAlert message={error} />

      {/* Header card */}
      <section className="rounded-3xl border border-stone-200 bg-white p-6 shadow-xs">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${
                  isOpen
                    ? 'bg-emerald-50 text-emerald-700'
                    : group.status === 'ORDERED'
                      ? 'bg-indigo-50 text-indigo-700'
                      : 'bg-stone-100 text-stone-600'
                }`}
              >
                {group.status}
              </span>
              <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-bold text-amber-800">
                {group.is_host ? 'Host' : 'Member'}
              </span>
              {group.active_budget_inr && (
                <span className="rounded-full bg-stone-100 px-2.5 py-0.5 text-xs font-semibold text-stone-700">
                  Budget cap: {formatINR(group.active_budget_inr)}
                </span>
              )}
            </div>
            <h1 className="mt-2 text-2xl font-extrabold text-stone-900 sm:text-3xl">
              {group.name}
            </h1>
            <p className="mt-1 text-sm text-stone-500">
              {group.restaurant_name
                ? `${group.restaurant_name} (${group.restaurant_id})`
                : 'Any open restaurant — first dish locks the restaurant for this group.'}
            </p>
          </div>
          <div className="text-right">
            <p className="text-xs font-medium text-stone-500">Group Total</p>
            <p className="text-2xl font-extrabold text-orange-700">{formatINR(group.total_inr)}</p>
            <p className="text-xs text-stone-500">{group.total_quantity} items</p>
          </div>
        </div>

        {group.order_id && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-indigo-200 bg-indigo-50 px-4 py-3 text-sm">
            <span className="inline-flex items-center gap-2 font-semibold text-indigo-900">
              <CheckCircle2 className="h-4 w-4 text-indigo-600" />
              Final group order has been placed!
            </span>
            <Link
              to={`/orders/${group.order_id}/track`}
              className="rounded-xl bg-indigo-600 px-3.5 py-1.5 text-xs font-bold text-white hover:bg-indigo-700"
            >
              Track Order Live
            </Link>
          </div>
        )}

        {/* Host Invite Link controls */}
        {group.is_host && isOpen && (
          <div className="mt-5 rounded-2xl border border-orange-200 bg-orange-50/70 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-bold text-orange-900">
                Invitation Link {group.invite_revoked ? '(Revoked)' : '(Expires automatically)'}
              </p>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleRotateInvite}
                  className="inline-flex items-center gap-1 rounded-lg border border-orange-300 bg-white px-2.5 py-1 text-xs font-semibold text-orange-800 hover:bg-orange-100"
                >
                  <RefreshCw className="h-3 w-3" />
                  {inviteToken ? 'Rotate Link' : 'Generate Fresh Link'}
                </button>
                {!group.invite_revoked && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleRevokeInvite}
                    className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-2.5 py-1 text-xs font-semibold text-rose-700 hover:bg-rose-50"
                  >
                    <Ban className="h-3 w-3" />
                    Revoke
                  </button>
                )}
              </div>
            </div>
            {inviteUrl ? (
              <div className="mt-2 flex items-center gap-2">
                <input
                  readOnly
                  value={inviteUrl}
                  aria-label="Group invite link"
                  className="flex-1 rounded-lg border border-orange-200 bg-white px-3 py-1.5 font-mono text-xs text-stone-700"
                />
                <button
                  type="button"
                  onClick={copyInvite}
                  className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-orange-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-orange-700"
                >
                  <Copy className="h-3.5 w-3.5" />
                  Copy
                </button>
              </div>
            ) : (
              <p className="mt-1.5 text-xs text-orange-800/80">
                For security, invite tokens are hashed server-side and shown only once when created
                or rotated. Click &ldquo;Generate Fresh Link&rdquo; to share a new link.
              </p>
            )}
          </div>
        )}

        {/* Cross-contact disclaimer */}
        <p className="mt-4 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <span>{group.cross_contact_disclaimer}</span>
        </p>
      </section>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Shared Cart Column */}
        <div className="space-y-4 lg:col-span-8">
          {/* Add dish form */}
          {isOpen && (
            <form
              onSubmit={(e) => handleAddItem(e)}
              className="rounded-2xl border border-stone-200 bg-white p-5 shadow-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-extrabold text-stone-900">Add Dish by ID</h2>
                <Link
                  to={group.restaurant_id ? `/restaurants/${group.restaurant_id}` : '/restaurants'}
                  className="text-xs font-semibold text-orange-600 hover:underline"
                >
                  Browse menu to find dish IDs →
                </Link>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <input
                  type="text"
                  value={dishId}
                  onChange={(e) => setDishId(e.target.value)}
                  placeholder="e.g., D0001"
                  aria-label="Dish ID"
                  className="w-32 rounded-xl border border-stone-300 px-3 py-2 font-mono text-sm uppercase focus:border-orange-500 focus:outline-none"
                />
                <input
                  type="number"
                  min={1}
                  max={50}
                  value={qty}
                  onChange={(e) => setQty(Number(e.target.value))}
                  aria-label="Quantity"
                  className="w-20 rounded-xl border border-stone-300 px-3 py-2 text-sm"
                />
                <label className="inline-flex items-center gap-1.5 rounded-xl border border-stone-200 bg-stone-50 px-3 py-2 text-xs font-semibold text-stone-700">
                  <input
                    type="checkbox"
                    checked={isShared}
                    onChange={(e) => setIsShared(e.target.checked)}
                  />
                  Shared dish
                </label>
                <button
                  type="submit"
                  disabled={busy}
                  className="rounded-xl bg-orange-600 px-4 py-2 text-xs font-bold text-white hover:bg-orange-700 disabled:opacity-50"
                >
                  Add to Group
                </button>
              </div>
              {isShared && (
                <div className="mt-3 rounded-xl border border-amber-200 bg-amber-50/70 p-3">
                  <p className="text-[11px] font-semibold text-amber-900">
                    Select consumers (none selected = everyone in group). Strictest diet &amp; union
                    of allergens will be enforced:
                  </p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {group.participants.map((p) => (
                      <label
                        key={p.id}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-amber-200 bg-white px-2.5 py-1 text-xs"
                      >
                        <input
                          type="checkbox"
                          checked={sharedConsumers.includes(p.id)}
                          onChange={() => toggleConsumer(p.id)}
                        />
                        {p.display_name} ({p.diet})
                      </label>
                    ))}
                  </div>
                </div>
              )}

              {replacePrompt && (
                <div className="mt-3 rounded-xl border-2 border-amber-300 bg-amber-50 p-3 text-xs">
                  <p className="font-semibold text-amber-950">{replacePrompt.message}</p>
                  <div className="mt-2 flex gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleAddItem(null, { replace: true })}
                      className="rounded-lg bg-orange-600 px-3 py-1.5 font-bold text-white"
                    >
                      Replace Group Restaurant Cart
                    </button>
                    <button
                      type="button"
                      onClick={() => setReplacePrompt(null)}
                      className="rounded-lg border border-stone-300 bg-white px-3 py-1.5 font-semibold text-stone-700"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </form>
          )}

          {/* Shared Cart items */}
          <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-xs">
            <h2 className="text-base font-extrabold text-stone-900">
              Shared Cart ({group.total_quantity} items)
            </h2>
            {group.items.length === 0 ? (
              <p className="py-10 text-center text-sm text-stone-500">
                No items yet. Add a dish above by its exact dish ID.
              </p>
            ) : (
              <ul className="mt-4 divide-y divide-stone-100">
                {group.items.map((item) => (
                  <li key={item.id} className="flex flex-wrap items-center gap-3 py-3.5">
                    <DishImage
                      name={item.name}
                      vegType={item.veg_type}
                      jainFriendly={Boolean(item.jain_friendly)}
                      className="h-14 w-14 shrink-0"
                      roundedClass="rounded-xl"
                    />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-bold text-stone-900">
                        {item.name}{' '}
                        <span className="font-mono text-[11px] font-normal text-stone-400">
                          {item.dish_id}
                        </span>
                      </p>
                      <p className="text-xs text-stone-500">
                        Added by <strong>{item.participant_name}</strong>
                        {item.is_shared && (
                          <span className="ml-1.5 rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-bold text-indigo-700">
                            SHARED
                          </span>
                        )}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      {item.can_edit && isOpen ? (
                        <>
                          <div className="inline-flex items-center rounded-lg border border-stone-200 bg-stone-50">
                            <button
                              type="button"
                              disabled={busy || item.quantity <= 1}
                              onClick={() => handleUpdateQty(item.id, item.quantity - 1)}
                              aria-label="Decrease quantity"
                              className="p-1.5 disabled:opacity-40"
                            >
                              <Minus className="h-3 w-3" />
                            </button>
                            <span className="min-w-6 text-center text-xs font-bold">
                              {item.quantity}
                            </span>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => handleUpdateQty(item.id, item.quantity + 1)}
                              aria-label="Increase quantity"
                              className="p-1.5 disabled:opacity-40"
                            >
                              <Plus className="h-3 w-3" />
                            </button>
                          </div>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => handleRemoveItem(item.id)}
                            aria-label="Remove item"
                            className="rounded-lg p-1.5 text-stone-400 hover:bg-rose-50 hover:text-rose-600"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </>
                      ) : (
                        <span className="text-xs font-semibold text-stone-500">
                          ×{item.quantity}
                        </span>
                      )}
                      <span className="min-w-16 text-right text-sm font-extrabold text-stone-900">
                        {formatINR(item.line_total_inr)}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        {/* Participants & Host Checkout Column */}
        <div className="space-y-4 lg:col-span-4">
          <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-xs">
            <h2 className="flex items-center gap-1.5 text-sm font-extrabold text-stone-900">
              <Users className="h-4 w-4 text-orange-600" />
              Participants ({group.participants.length})
            </h2>
            <ul className="mt-3 space-y-2.5">
              {group.participants.map((p) => (
                <li
                  key={p.id}
                  className="flex items-start justify-between gap-2 rounded-xl border border-stone-100 bg-stone-50 p-3 text-xs"
                >
                  <div className="min-w-0">
                    <p className="inline-flex items-center gap-1 font-bold text-stone-900">
                      {p.role === 'host' && <Crown className="h-3 w-3 text-amber-500" />}
                      {p.display_name} {p.is_me ? '(You)' : ''}
                    </p>
                    <p className="mt-0.5 text-stone-500">
                      {p.diet}
                      {p.allergens?.length > 0 ? ` · no ${p.allergens.join(', ')}` : ''}
                    </p>
                  </div>
                  <span className="shrink-0 font-bold text-stone-900">
                    {formatINR(p.subtotal_inr)}
                  </span>
                </li>
              ))}
            </ul>

            <div className="mt-4 flex flex-col gap-2 border-t border-stone-100 pt-3">
              {!group.is_host && isOpen && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleLeave}
                  className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-stone-300 px-3 py-2 text-xs font-semibold text-stone-700 hover:bg-stone-50"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  Leave Group
                </button>
              )}
              {group.is_host && isOpen && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleCloseGroup}
                  className="rounded-xl border border-rose-200 px-3 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50"
                >
                  Close Group
                </button>
              )}
            </div>
          </div>

          {/* Host-Only Checkout Panel */}
          {group.is_host && isOpen && group.items.length > 0 && (
            <div className="rounded-2xl border-2 border-orange-200 bg-white p-5 shadow-xs">
              <h2 className="flex items-center gap-1.5 text-sm font-extrabold text-stone-900">
                <Lock className="h-4 w-4 text-orange-600" />
                Host Checkout (No Real Payment)
              </h2>
              {!preview ? (
                <button
                  type="button"
                  disabled={busy}
                  onClick={handlePreview}
                  className="mt-3 w-full rounded-xl bg-orange-600 px-4 py-2.5 text-sm font-bold text-white hover:bg-orange-700 disabled:opacity-50"
                >
                  {busy ? 'Validating…' : 'Preview Final Group Order'}
                </button>
              ) : (
                <div className="mt-3 space-y-2.5 text-xs">
                  <div className="rounded-xl bg-stone-50 p-3">
                    <div className="flex justify-between">
                      <span>Total</span>
                      <strong className="text-sm text-stone-900">
                        {formatINR(preview.total_inr)}
                      </strong>
                    </div>
                    <div className="mt-1 flex justify-between text-stone-500">
                      <span>Delivery ETA</span>
                      <span>~{preview.eta_minutes} min</span>
                    </div>
                    <p className="mt-1 text-stone-500">Deliver to: {preview.delivery_address}</p>
                  </div>

                  {needsHV ? (
                    <div className="rounded-xl border-2 border-amber-300 bg-amber-50 p-3">
                      <p className="font-bold text-amber-900">
                        Step 2 of 2: High-Value Approval (&gt; ₹2,000)
                      </p>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={handleApproveHighValue}
                        className="mt-2 w-full rounded-lg bg-amber-600 px-3 py-2 font-bold text-white hover:bg-amber-700"
                      >
                        Approve {formatINR(preview.total_inr)}
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={handlePlaceOrder}
                      className="w-full rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-bold text-white hover:bg-emerald-700 disabled:opacity-50"
                    >
                      {busy ? 'Placing…' : `Confirm & Place Order (${formatINR(preview.total_inr)})`}
                    </button>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
