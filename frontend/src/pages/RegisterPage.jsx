import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { UserPlus } from 'lucide-react';
import { BrandLogo } from '../components/BrandLogo';
import { ErrorAlert } from '../components/ErrorAlert';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { ALLERGENS, CITIES, DIET_OPTIONS } from '../utils/constants';

export function RegisterPage() {
  const { register } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();

  const [form, setForm] = useState({
    full_name: '',
    email: '',
    password: '',
    city: 'Bengaluru',
    address: '',
    diet: 'veg',
    allergens: [],
    default_budget_inr: '',
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  const toggleAllergen = (value) => {
    setForm((prev) => ({
      ...prev,
      allergens: prev.allergens.includes(value)
        ? prev.allergens.filter((a) => a !== value)
        : [...prev.allergens, value],
    }));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submitting) return;
    setError('');
    setSubmitting(true);
    try {
      const payload = {
        full_name: form.full_name.trim(),
        email: form.email.trim(),
        password: form.password,
        city: form.city,
        address: form.address.trim() || null,
        diet: form.diet,
        allergens: form.allergens,
        default_budget_inr: form.default_budget_inr
          ? Number(form.default_budget_inr)
          : null,
      };
      await register(payload);
      toast.success('Account created! Your safety profile is active.');
      navigate('/restaurants', { replace: true });
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl px-4 py-10">
      <div className="rounded-3xl border border-stone-200 bg-white p-6 shadow-sm sm:p-8">
        <div className="flex justify-center">
          <BrandLogo size="lg" showTagline />
        </div>
        <h1 className="mt-5 text-center text-2xl font-extrabold text-stone-900">
          Create your account
        </h1>
        <p className="mt-1 text-center text-sm text-stone-500">
          Set your dietary &amp; allergen guardrails once — enforced everywhere
        </p>

        <form onSubmit={handleSubmit} className="mt-6 space-y-5">
          <ErrorAlert message={error} />

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="reg-name" className="block text-xs font-semibold text-stone-700">
                Full name
              </label>
              <input
                id="reg-name"
                type="text"
                value={form.full_name}
                onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                placeholder="Asha Rao"
                className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
              />
            </div>
            <div>
              <label htmlFor="reg-email" className="block text-xs font-semibold text-stone-700">
                Email address *
              </label>
              <input
                id="reg-email"
                type="email"
                required
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
                placeholder="asha@example.com"
                className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
              />
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="reg-password" className="block text-xs font-semibold text-stone-700">
                Password * (8+ chars, letter &amp; digit)
              </label>
              <input
                id="reg-password"
                type="password"
                required
                minLength={8}
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
                placeholder="Password123"
                className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
              />
            </div>
            <div>
              <label htmlFor="reg-city" className="block text-xs font-semibold text-stone-700">
                City *
              </label>
              <select
                id="reg-city"
                value={form.city}
                onChange={(e) => setForm({ ...form, city: e.target.value })}
                className="mt-1.5 w-full rounded-xl border border-stone-300 bg-white px-3.5 py-2.5 text-sm focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
              >
                {CITIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <div className="sm:col-span-2">
              <label htmlFor="reg-address" className="block text-xs font-semibold text-stone-700">
                Delivery address
              </label>
              <input
                id="reg-address"
                type="text"
                value={form.address}
                onChange={(e) => setForm({ ...form, address: e.target.value })}
                placeholder="12 MG Road, Indiranagar"
                className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
              />
            </div>
            <div>
              <label htmlFor="reg-budget" className="block text-xs font-semibold text-stone-700">
                Default budget (₹)
              </label>
              <input
                id="reg-budget"
                type="number"
                min={1}
                max={100000}
                value={form.default_budget_inr}
                onChange={(e) => setForm({ ...form, default_budget_inr: e.target.value })}
                placeholder="Optional"
                className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
              />
            </div>
          </div>

          <div>
            <p className="text-xs font-semibold text-stone-700">Dietary preference *</p>
            <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
              {DIET_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setForm({ ...form, diet: opt.value })}
                  className={`rounded-xl border px-3 py-2 text-xs font-semibold transition ${
                    form.diet === opt.value
                      ? 'border-orange-600 bg-orange-50 text-orange-700 ring-1 ring-orange-500'
                      : 'border-stone-200 bg-white text-stone-700 hover:bg-stone-50'
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div>
            <p className="text-xs font-semibold text-stone-700">
              Allergens to hard-block (optional)
            </p>
            <div className="mt-2 flex flex-wrap gap-2">
              {ALLERGENS.map((alg) => {
                const active = form.allergens.includes(alg.value);
                return (
                  <button
                    key={alg.value}
                    type="button"
                    onClick={() => toggleAllergen(alg.value)}
                    aria-pressed={active}
                    className={`rounded-full border px-3 py-1.5 text-xs font-semibold transition ${
                      active
                        ? 'border-rose-600 bg-rose-50 text-rose-700'
                        : 'border-stone-200 bg-white text-stone-600 hover:bg-stone-50'
                    }`}
                  >
                    {active ? '✕ ' : '+ '}
                    {alg.label}
                  </button>
                );
              })}
            </div>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-orange-600 px-4 py-3 text-sm font-bold text-white shadow-sm transition hover:bg-orange-700 disabled:opacity-60"
          >
            <UserPlus className="h-4 w-4" />
            {submitting ? 'Creating account…' : 'Create account'}
          </button>
        </form>

        <p className="mt-6 text-center text-sm text-stone-600">
          Already have an account?{' '}
          <Link to="/login" className="font-semibold text-orange-600 hover:text-orange-700">
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
