import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Sparkles,
  UtensilsCrossed,
  ShieldCheck,
  Clock3,
  ArrowRight,
  Flame,
  Leaf,
  Lock,
} from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { CUISINES, CUISINE_GRADIENTS, CUISINE_TAGLINES, SUGGESTED_PROMPTS } from '../utils/constants';
import { RestaurantCard } from '../components/RestaurantCard';
import { RecommendationsSection } from '../components/RecommendationsSection';
import { RestaurantCardSkeleton } from '../components/Skeletons';
import { ErrorAlert } from '../components/ErrorAlert';

export function HomePage() {
  const { token, profile } = useAuth();
  const [featured, setFeatured] = useState([]);
  const [totalOpen, setTotalOpen] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadFeatured = async (signal) => {
    setLoading(true);
    setError('');
    try {
      const qs = new URLSearchParams({ limit: '6', min_rating: '4.4' });
      if (profile?.city) qs.set('city', profile.city);
      const data = await apiRequest(`/restaurants?${qs.toString()}`, { token, signal });
      setFeatured(data.items || []);
      setTotalOpen(data.total ?? null);
    } catch (err) {
      if (err?.name !== 'AbortError') {
        setError(err.message);
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const controller = new AbortController();
    loadFeatured(controller.signal);
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, profile?.city]);

  return (
    <div className="mx-auto max-w-7xl space-y-16 px-4 py-8 sm:px-6 lg:px-8 lg:py-12">
      {/* Hero */}
      <section className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-orange-600 via-orange-500 to-amber-500 px-6 py-12 text-white shadow-xl shadow-orange-600/20 sm:px-12 sm:py-16">
        <div className="pointer-events-none absolute -top-24 -right-24 h-80 w-80 rounded-full bg-white/15 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-24 left-1/3 h-64 w-64 rounded-full bg-amber-300/25 blur-3xl" />

        <div className="relative z-10 grid items-center gap-10 lg:grid-cols-12">
          <div className="lg:col-span-7">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-white/20 px-3.5 py-1 text-xs font-semibold tracking-wide text-white backdrop-blur-xs">
              <Sparkles className="h-3.5 w-3.5" />
              Powered by Gemini + Streamable HTTP MCP
            </span>
            <h1 className="mt-5 text-4xl leading-tight font-extrabold tracking-tight sm:text-5xl">
              Crave freely.
              <br />
              Order safely with <span className="text-amber-100">Twiggy Genie</span>.
            </h1>
            <p className="mt-4 max-w-xl text-base leading-relaxed text-orange-50 sm:text-lg">
              Chat naturally across 120 restaurants and 3,000 dishes. Hard-blocked allergen &amp;
              diet safety, exact prices with zero hidden fees, and two-stage human confirmation on
              every checkout.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link
                to="/genie"
                className="inline-flex items-center gap-2 rounded-2xl bg-white px-6 py-3.5 text-sm font-bold text-orange-700 shadow-lg shadow-orange-900/15 transition hover:bg-orange-50"
              >
                <Sparkles className="h-4 w-4" />
                Chat with Genie
                <ArrowRight className="h-4 w-4" />
              </Link>
              <Link
                to="/restaurants"
                className="inline-flex items-center gap-2 rounded-2xl border border-white/40 bg-white/10 px-6 py-3.5 text-sm font-bold text-white backdrop-blur-xs transition hover:bg-white/20"
              >
                <UtensilsCrossed className="h-4 w-4" />
                Browse Restaurants
              </Link>
            </div>

            <div className="mt-8 flex flex-wrap gap-x-6 gap-y-2 text-xs font-medium text-orange-50">
              <span className="inline-flex items-center gap-1.5">
                <ShieldCheck className="h-4 w-4 text-amber-200" />
                7 allergens hard-blocked
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Leaf className="h-4 w-4 text-amber-200" />
                Veg, Jain, Egg &amp; Non-Veg
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Lock className="h-4 w-4 text-amber-200" />
                2-step confirm &gt; ₹2,000
              </span>
            </div>
          </div>

          {/* Interactive prompt preview card (navigates to Genie without auto-sending) */}
          <div className="lg:col-span-5">
            <div className="rounded-2xl border border-white/25 bg-white/95 p-5 text-stone-900 shadow-2xl">
              <div className="flex items-center justify-between border-b border-stone-100 pb-3">
                <div className="flex items-center gap-2">
                  <span className="inline-flex h-7 w-7 items-center justify-center rounded-lg bg-orange-600 text-white">
                    <Sparkles className="h-4 w-4" />
                  </span>
                  <div>
                    <p className="text-sm font-bold text-stone-900">Try asking Genie</p>
                    <p className="text-[11px] text-stone-500">Click to prefill in chat</p>
                  </div>
                </div>
                <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-[10px] font-bold text-emerald-700">
                  Live MCP
                </span>
              </div>
              <div className="mt-3.5 space-y-2">
                {SUGGESTED_PROMPTS.slice(0, 4).map((prompt) => (
                  <Link
                    key={prompt}
                    to={`/genie?prompt=${encodeURIComponent(prompt)}`}
                    className="flex items-center justify-between rounded-xl border border-stone-200 bg-stone-50 px-3.5 py-2.5 text-xs font-medium text-stone-800 transition hover:border-orange-300 hover:bg-orange-50 hover:text-orange-800"
                  >
                    <span>&ldquo;{prompt}&rdquo;</span>
                    <ArrowRight className="h-3.5 w-3.5 shrink-0 text-orange-500" />
                  </Link>
                ))}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Feature trust strip */}
      <section className="grid gap-4 sm:grid-cols-3">
        {[
          {
            icon: ShieldCheck,
            title: 'Zero silent overrides',
            desc: 'Backend guardrails enforce your profile diet, allergens, closed-restaurant locks, and budget on every call.',
            color: 'text-emerald-600 bg-emerald-50',
          },
          {
            icon: Flame,
            title: 'Exact dish IDs & spice 0–5',
            desc: 'Every dish uses its canonical dataset ID (D0001–D3000) so duplicate names never cause wrong-item orders.',
            color: 'text-orange-600 bg-orange-50',
          },
          {
            icon: Clock3,
            title: 'Live simulated tracking',
            desc: 'Watch real-time order updates pushed over SSE from PLACED through DELIVERED with zero extra LLM calls.',
            color: 'text-indigo-600 bg-indigo-50',
          },
        ].map((f) => (
          <div
            key={f.title}
            className="rounded-2xl border border-stone-200 bg-white p-5 shadow-xs"
          >
            <span className={`inline-flex rounded-xl p-2.5 ${f.color}`}>
              <f.icon className="h-5 w-5" />
            </span>
            <h2 className="mt-3 text-base font-bold text-stone-900">{f.title}</h2>
            <p className="mt-1 text-sm leading-relaxed text-stone-600">{f.desc}</p>
          </div>
        ))}
      </section>

      {/* Time-of-Day & Weather Recommendations (Open-Meteo CC-BY 4.0) */}
      <RecommendationsSection />

      {/* Food category cards */}
      <section>
        <div className="flex items-end justify-between gap-4">
          <div>
            <h2 className="text-2xl font-extrabold tracking-tight text-stone-900">
              Browse by Cuisine
            </h2>
            <p className="mt-1 text-sm text-stone-500">
              8 authentic cuisines across Bengaluru, Mumbai, Delhi, Hyderabad, Pune &amp; Chennai
            </p>
          </div>
          <Link
            to="/restaurants"
            className="hidden items-center gap-1 text-sm font-semibold text-orange-600 hover:text-orange-700 sm:inline-flex"
          >
            View all <ArrowRight className="h-4 w-4" />
          </Link>
        </div>

        <div className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {CUISINES.map((cuisine) => (
            <Link
              key={cuisine}
              to={`/restaurants?cuisine=${encodeURIComponent(cuisine)}`}
              className={`group relative overflow-hidden rounded-2xl bg-gradient-to-br ${
                CUISINE_GRADIENTS[cuisine] || 'from-orange-500 to-amber-500'
              } p-5 text-white shadow-sm transition hover:-translate-y-0.5 hover:shadow-md`}
            >
              <div className="absolute -right-4 -bottom-4 h-20 w-20 rounded-full bg-white/15 transition group-hover:scale-125" />
              <p className="relative text-base font-extrabold">{cuisine}</p>
              <p className="relative mt-1 text-xs text-white/90">{CUISINE_TAGLINES[cuisine]}</p>
            </Link>
          ))}
        </div>
      </section>

      {/* Top-rated live restaurants */}
      <section>
        <div className="flex items-end justify-between gap-4">
          <div>
            <h2 className="text-2xl font-extrabold tracking-tight text-stone-900">
              Top Rated Open Kitchens
              {profile?.city ? ` in ${profile.city}` : ''}
            </h2>
            <p className="mt-1 text-sm text-stone-500">
              Live data from the official dataset
              {totalOpen != null ? ` · ${totalOpen} matching open restaurants` : ''}
            </p>
          </div>
          <Link
            to="/restaurants"
            className="inline-flex items-center gap-1 text-sm font-semibold text-orange-600 hover:text-orange-700"
          >
            Explore all <ArrowRight className="h-4 w-4" />
          </Link>
        </div>

        <div className="mt-6">
          <ErrorAlert message={error} onRetry={() => loadFeatured()} />
          {loading ? (
            <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
              {[1, 2, 3, 4, 5, 6].map((n) => (
                <RestaurantCardSkeleton key={n} />
              ))}
            </div>
          ) : (
            <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
              {featured.map((r) => (
                <RestaurantCard key={r.id} restaurant={r} />
              ))}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
