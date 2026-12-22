import { useEffect, useState } from 'react';
import { ShieldCheck, Save, Lock, Brain, Trash2 } from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { ALLERGENS, CITIES, DIET_OPTIONS, formatINR } from '../utils/constants';
import { ErrorAlert } from '../components/ErrorAlert';

export function ProfilePage() {
  const { user, profile, token, updateProfile } = useAuth();
  const toast = useToast();
  const isEvalUser = Boolean(user?.is_eval_user);

  const [prefs, setPrefs] = useState(null);
  const [prefsBusy, setPrefsBusy] = useState(false);

  useEffect(() => {
    if (!token) return;
    apiRequest('/profile/preferences', { token })
      .then((res) => setPrefs(res))
      .catch(() => setPrefs(null));
  }, [token]);

  const handleToggleMemory = async () => {
    if (!prefs || prefsBusy) return;
    setPrefsBusy(true);
    try {
      const updated = await apiRequest('/profile/preferences', {
        method: 'PUT',
        token,
        body: { enabled: !prefs.enabled },
      });
      setPrefs(updated);
      toast.success(
        updated.enabled
          ? 'Past-order preference memory enabled.'
          : 'Past-order preference memory disabled.'
      );
    } catch (err) {
      toast.error(err.message);
    } finally {
      setPrefsBusy(false);
    }
  };

  const handleClearMemory = async () => {
    if (prefsBusy) return;
    setPrefsBusy(true);
    try {
      const updated = await apiRequest('/profile/preferences', {
        method: 'DELETE',
        token,
      });
      setPrefs(updated);
      toast.info('Learned preference memory cleared (your order history is untouched).');
    } catch (err) {
      toast.error(err.message);
    } finally {
      setPrefsBusy(false);
    }
  };

  const [form, setForm] = useState({
    city: profile?.city || 'Bengaluru',
    address: profile?.address || '',
    diet: profile?.diet || 'veg',
    allergens: [...(profile?.allergens || [])],
    default_budget_inr: profile?.default_budget_inr ?? '',
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const toggleAllergen = (alg) => {
    if (isEvalUser && (profile?.allergens || []).includes(alg)) return;
    setForm((prev) => ({
      ...prev,
      allergens: prev.allergens.includes(alg)
        ? prev.allergens.filter((a) => a !== alg)
        : [...prev.allergens, alg],
    }));
  };

  const handleSave = async (e) => {
    e.preventDefault();
    if (saving) return;
    setError('');
    setSaving(true);
    try {
      const payload = {
        city: form.city,
        address: form.address.trim() || null,
        default_budget_inr: form.default_budget_inr
          ? Number(form.default_budget_inr)
          : null,
      };
      if (!isEvalUser) {
        payload.diet = form.diet;
        payload.allergens = form.allergens;
      }
      await updateProfile(payload);
      toast.success('Profile updated. Any pending order previews were invalidated safely.');
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mx-auto max-w-3xl px-4 py-8 sm:px-6 lg:px-8">
      <h1 className="text-3xl font-extrabold tracking-tight text-stone-900">
        Profile &amp; Safety Guardrails
      </h1>
      <p className="mt-1 text-sm text-stone-500">
        Signed in as <strong className="text-stone-800">{user?.email}</strong>
      </p>

      {isEvalUser && (
        <div className="mt-4 flex items-start gap-2.5 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
          <Lock className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
          <div>
            <p className="font-bold">Evaluation account constraints are locked</p>
            <p className="mt-0.5">
              Diet and allergen restrictions for this account cannot be weakened or removed.
            </p>
          </div>
        </div>
      )}

      <form
        onSubmit={handleSave}
        className="mt-6 space-y-6 rounded-3xl border border-stone-200 bg-white p-6 shadow-xs sm:p-8"
      >
        <ErrorAlert message={error} />

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="p-city" className="block text-xs font-semibold text-stone-700">
              Default city
            </label>
            <select
              id="p-city"
              value={form.city}
              onChange={(e) => setForm({ ...form, city: e.target.value })}
              className="mt-1.5 w-full rounded-xl border border-stone-300 bg-white px-3.5 py-2.5 text-sm focus:border-orange-500 focus:outline-none"
            >
              {CITIES.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="p-budget" className="block text-xs font-semibold text-stone-700">
              Default budget (₹)
            </label>
            <input
              id="p-budget"
              type="number"
              min={1}
              max={100000}
              value={form.default_budget_inr}
              onChange={(e) => setForm({ ...form, default_budget_inr: e.target.value })}
              placeholder="No fixed limit"
              className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm focus:border-orange-500 focus:outline-none"
            />
          </div>
        </div>

        <div>
          <label htmlFor="p-address" className="block text-xs font-semibold text-stone-700">
            Default delivery address
          </label>
          <textarea
            id="p-address"
            rows={2}
            value={form.address}
            onChange={(e) => setForm({ ...form, address: e.target.value })}
            placeholder="Street, area, landmark"
            className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm focus:border-orange-500 focus:outline-none"
          />
        </div>

        <div>
          <p className="text-xs font-semibold text-stone-700">
            Dietary preference {isEvalUser ? '(Locked)' : ''}
          </p>
          <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
            {DIET_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                disabled={isEvalUser}
                onClick={() => setForm({ ...form, diet: opt.value })}
                className={`rounded-xl border px-3 py-2.5 text-xs font-semibold transition ${
                  form.diet === opt.value
                    ? 'border-orange-600 bg-orange-50 text-orange-700 ring-1 ring-orange-500'
                    : 'border-stone-200 bg-white text-stone-700 hover:bg-stone-50'
                } disabled:cursor-not-allowed disabled:opacity-60`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        <div>
          <p className="text-xs font-semibold text-stone-700">
            Hard-blocked allergens {isEvalUser ? '(Locked)' : ''}
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            {ALLERGENS.map((alg) => {
              const active = form.allergens.includes(alg.value);
              const locked = isEvalUser && (profile?.allergens || []).includes(alg.value);
              return (
                <button
                  key={alg.value}
                  type="button"
                  disabled={locked}
                  onClick={() => toggleAllergen(alg.value)}
                  aria-pressed={active}
                  className={`rounded-full border px-3.5 py-1.5 text-xs font-semibold transition ${
                    active
                      ? 'border-rose-500 bg-rose-50 text-rose-700'
                      : 'border-stone-200 bg-stone-50 text-stone-600 hover:bg-stone-100'
                  } disabled:cursor-not-allowed disabled:opacity-70`}
                >
                  {active ? '✕ ' : '+ '}
                  {alg.label}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-stone-100 pt-5">
          <p className="inline-flex items-center gap-1.5 text-xs text-emerald-700">
            <ShieldCheck className="h-4 w-4" />
            Saving invalidates any open order confirmations automatically
          </p>
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-2 rounded-xl bg-orange-600 px-5 py-2.5 text-sm font-bold text-white shadow-sm hover:bg-orange-700 disabled:opacity-60"
          >
            <Save className="h-4 w-4" />
            {saving ? 'Saving…' : 'Save changes'}
          </button>
        </div>
      </form>

      {/* G2: Past-Order Preference Memory Controls */}
      <section className="mt-6 rounded-3xl border border-stone-200 bg-white p-6 shadow-xs sm:p-8">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="inline-flex items-center gap-2 text-lg font-extrabold text-stone-900">
              <Brain className="h-5 w-5 text-orange-600" />
              Past-Order Preference Memory
            </h2>
            <p className="mt-1 text-xs text-stone-500">
              Derived strictly from your own order history so Genie can answer &ldquo;Order my
              usual&rdquo; or &ldquo;Same as last time&rdquo;. Never places orders automatically
              and always revalidates diet, allergens, price &amp; availability.
            </p>
          </div>
          {prefs && (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={prefsBusy}
                onClick={handleToggleMemory}
                className={`rounded-xl border px-3.5 py-2 text-xs font-bold transition ${
                  prefs.enabled
                    ? 'border-emerald-300 bg-emerald-50 text-emerald-800 hover:bg-emerald-100'
                    : 'border-stone-300 bg-stone-100 text-stone-700 hover:bg-stone-200'
                }`}
              >
                {prefs.enabled ? 'Memory: Enabled' : 'Memory: Disabled'}
              </button>
              <button
                type="button"
                disabled={prefsBusy}
                onClick={handleClearMemory}
                className="inline-flex items-center gap-1 rounded-xl border border-rose-200 bg-white px-3 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-50"
              >
                <Trash2 className="h-3.5 w-3.5" />
                Clear Memory
              </button>
            </div>
          )}
        </div>

        {prefs && (
          <div className="mt-4 rounded-2xl border border-stone-100 bg-stone-50 p-4 text-xs text-stone-700">
            {!prefs.enabled ? (
              <p>Preference memory is disabled. Genie will not reference past orders.</p>
            ) : !prefs.has_history ? (
              <p>No past orders recorded since your last memory reset. Genie will never invent order history.</p>
            ) : (
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <p className="font-bold text-stone-900">
                    Favourite Restaurants ({prefs.order_count} orders)
                  </p>
                  <ul className="mt-1 space-y-0.5 text-stone-600">
                    {prefs.favourite_restaurants.map((r) => (
                      <li key={r.restaurant_id}>
                        {r.name} ({r.order_count}×)
                      </li>
                    ))}
                  </ul>
                </div>
                <div>
                  <p className="font-bold text-stone-900">Frequently Ordered</p>
                  <ul className="mt-1 space-y-0.5 text-stone-600">
                    {prefs.frequently_ordered_dishes.slice(0, 3).map((d) => (
                      <li key={d.dish_id}>
                        {d.name} (typ. ×{d.typical_quantity}, {d.order_count}×)
                      </li>
                    ))}
                  </ul>
                </div>
                {prefs.typical_spending_range_inr && (
                  <p className="sm:col-span-2 text-stone-600">
                    Typical spend:{' '}
                    <strong>{formatINR(prefs.typical_spending_range_inr.min_inr)}</strong> –{' '}
                    <strong>{formatINR(prefs.typical_spending_range_inr.max_inr)}</strong> (avg{' '}
                    {formatINR(prefs.typical_spending_range_inr.avg_inr)})
                  </p>
                )}
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
