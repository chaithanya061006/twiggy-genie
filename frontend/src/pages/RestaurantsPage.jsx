import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Search, SlidersHorizontal, X, ShieldCheck } from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { ALLERGENS, CITIES, CUISINES, DIET_OPTIONS } from '../utils/constants';
import { RestaurantCard } from '../components/RestaurantCard';
import { RestaurantCardSkeleton } from '../components/Skeletons';
import { ErrorAlert } from '../components/ErrorAlert';

export function RestaurantsPage() {
  const { token, profile } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();

  const [searchInput, setSearchInput] = useState(searchParams.get('search') || '');
  const [debouncedSearch, setDebouncedSearch] = useState(searchInput);
  const [filters, setFilters] = useState({
    city: searchParams.get('city') || profile?.city || '',
    cuisine: searchParams.get('cuisine') || '',
    diet: searchParams.get('diet') || '',
    allergens: searchParams.get('exclude_allergens')
      ? searchParams.get('exclude_allergens').split(',').filter(Boolean)
      : [],
    maxPrice: searchParams.get('max_price') || '',
    minRating: searchParams.get('min_rating') || '',
    minSpice: searchParams.get('min_spice') || '',
    maxSpice: searchParams.get('max_spice') || '',
    maxEta: searchParams.get('max_eta_minutes') || '',
    includeClosed: searchParams.get('include_closed') === 'true',
  });
  const [sortBy, setSortBy] = useState('rating_desc');
  const [showFilters, setShowFilters] = useState(false);

  const [data, setData] = useState({ total: 0, items: [], applied_diet: null, applied_allergens: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(searchInput), 300);
    return () => clearTimeout(t);
  }, [searchInput]);

  useEffect(() => {
    const controller = new AbortController();
    const fetchList = async () => {
      setLoading(true);
      setError('');
      const qs = new URLSearchParams({ limit: '120' });
      if (debouncedSearch.trim()) qs.set('search', debouncedSearch.trim());
      if (filters.city) qs.set('city', filters.city);
      if (filters.cuisine) qs.set('cuisine', filters.cuisine);
      if (filters.diet) qs.set('diet', filters.diet);
      if (filters.allergens.length > 0) qs.set('exclude_allergens', filters.allergens.join(','));
      if (filters.maxPrice) qs.set('max_price', filters.maxPrice);
      if (filters.minRating) qs.set('min_rating', filters.minRating);
      if (filters.minSpice !== '') qs.set('min_spice', filters.minSpice);
      if (filters.maxSpice !== '') qs.set('max_spice', filters.maxSpice);
      if (filters.maxEta) qs.set('max_eta_minutes', filters.maxEta);
      if (filters.includeClosed) qs.set('include_closed', 'true');

      try {
        const res = await apiRequest(`/restaurants?${qs.toString()}`, {
          token,
          signal: controller.signal,
        });
        setData(res);
      } catch (err) {
        if (err?.name !== 'AbortError') setError(err.message);
      } finally {
        setLoading(false);
      }
    };
    fetchList();
    return () => controller.abort();
  }, [debouncedSearch, filters, token]);

  const sortedItems = useMemo(() => {
    const list = [...(data.items || [])];
    if (sortBy === 'eta_asc') {
      list.sort((a, b) => (a.estimated_eta_minutes ?? 9999) - (b.estimated_eta_minutes ?? 9999));
    } else if (sortBy === 'price_asc') {
      list.sort((a, b) => (a.price_band ?? 4) - (b.price_band ?? 4));
    } else if (sortBy === 'name_asc') {
      list.sort((a, b) => a.name.localeCompare(b.name));
    } else {
      list.sort((a, b) => b.rating - a.rating);
    }
    return list;
  }, [data.items, sortBy]);

  const toggleAllergen = (alg) => {
    setFilters((prev) => ({
      ...prev,
      allergens: prev.allergens.includes(alg)
        ? prev.allergens.filter((a) => a !== alg)
        : [...prev.allergens, alg],
    }));
  };

  const resetFilters = () => {
    setSearchInput('');
    setSearchParams({});
    setFilters({
      city: '',
      cuisine: '',
      diet: '',
      allergens: [],
      maxPrice: '',
      minRating: '',
      minSpice: '',
      maxSpice: '',
      maxEta: '',
      includeClosed: false,
    });
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
        <div>
          <h1 className="text-3xl font-extrabold tracking-tight text-stone-900">
            Discover Restaurants
          </h1>
          <p className="mt-1 text-sm text-stone-500">
            {loading ? 'Loading live catalog…' : `${data.total} restaurants found`}
            {data.applied_diet ? ` · Diet enforced: ${data.applied_diet}` : ''}
          </p>
        </div>

        {(data.applied_diet || (data.applied_allergens && data.applied_allergens.length > 0)) && (
          <div className="inline-flex flex-wrap items-center gap-1.5 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-medium text-emerald-800">
            <ShieldCheck className="h-3.5 w-3.5" />
            <span>
              Active guardrails: {data.applied_diet || 'any diet'}
              {data.applied_allergens?.length > 0
                ? ` · no ${data.applied_allergens.join(', ')}`
                : ''}
            </span>
          </div>
        )}
      </div>

      {/* Search + Sort bar */}
      <div className="mt-6 flex flex-col gap-3 sm:flex-row">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-stone-400" />
          <input
            type="search"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search by restaurant name, cuisine, or ID (e.g., R001)…"
            aria-label="Search restaurants"
            className="w-full rounded-xl border border-stone-300 bg-white py-2.5 pr-4 pl-10 text-sm focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
          />
        </div>
        <select
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value)}
          aria-label="Sort restaurants"
          className="rounded-xl border border-stone-300 bg-white px-3.5 py-2.5 text-sm font-medium text-stone-700 focus:border-orange-500 focus:outline-none"
        >
          <option value="rating_desc">Sort: Highest Rating</option>
          <option value="eta_asc">Sort: Fastest ETA</option>
          <option value="price_asc">Sort: Price Band (Low→High)</option>
          <option value="name_asc">Sort: Name (A→Z)</option>
        </select>
        <button
          type="button"
          onClick={() => setShowFilters((v) => !v)}
          className={`inline-flex items-center justify-center gap-2 rounded-xl border px-4 py-2.5 text-sm font-semibold transition ${
            showFilters
              ? 'border-orange-600 bg-orange-50 text-orange-700'
              : 'border-stone-300 bg-white text-stone-700 hover:bg-stone-50'
          }`}
        >
          <SlidersHorizontal className="h-4 w-4" />
          Filters
        </button>
      </div>

      {/* Filter panel */}
      {showFilters && (
        <section className="mt-4 rounded-2xl border border-stone-200 bg-white p-5 shadow-xs">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label htmlFor="f-city" className="block text-xs font-semibold text-stone-600">
                City
              </label>
              <select
                id="f-city"
                value={filters.city}
                onChange={(e) => setFilters({ ...filters, city: e.target.value })}
                className="mt-1 w-full rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">All cities</option>
                {CITIES.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="f-cuisine" className="block text-xs font-semibold text-stone-600">
                Cuisine
              </label>
              <select
                id="f-cuisine"
                value={filters.cuisine}
                onChange={(e) => setFilters({ ...filters, cuisine: e.target.value })}
                className="mt-1 w-full rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">All cuisines</option>
                {CUISINES.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="f-diet" className="block text-xs font-semibold text-stone-600">
                Dietary filter
              </label>
              <select
                id="f-diet"
                value={filters.diet}
                onChange={(e) => setFilters({ ...filters, diet: e.target.value })}
                className="mt-1 w-full rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">Profile default / Any</option>
                {DIET_OPTIONS.map((d) => (
                  <option key={d.value} value={d.value}>{d.label}</option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="f-rating" className="block text-xs font-semibold text-stone-600">
                Min rating
              </label>
              <select
                id="f-rating"
                value={filters.minRating}
                onChange={(e) => setFilters({ ...filters, minRating: e.target.value })}
                className="mt-1 w-full rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">Any rating</option>
                <option value="3.5">3.5+</option>
                <option value="4.0">4.0+</option>
                <option value="4.5">4.5+</option>
              </select>
            </div>
            <div>
              <label htmlFor="f-price" className="block text-xs font-semibold text-stone-600">
                Max dish price (₹)
              </label>
              <input
                id="f-price"
                type="number"
                min={50}
                max={2000}
                value={filters.maxPrice}
                onChange={(e) => setFilters({ ...filters, maxPrice: e.target.value })}
                placeholder="e.g., 350"
                className="mt-1 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label htmlFor="f-eta" className="block text-xs font-semibold text-stone-600">
                Max ETA (minutes)
              </label>
              <input
                id="f-eta"
                type="number"
                min={10}
                max={120}
                value={filters.maxEta}
                onChange={(e) => setFilters({ ...filters, maxEta: e.target.value })}
                placeholder="e.g., 35"
                className="mt-1 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label htmlFor="f-min-spice" className="block text-xs font-semibold text-stone-600">
                Min spice (0–5)
              </label>
              <input
                id="f-min-spice"
                type="number"
                min={0}
                max={5}
                value={filters.minSpice}
                onChange={(e) => setFilters({ ...filters, minSpice: e.target.value })}
                placeholder="0"
                className="mt-1 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label htmlFor="f-max-spice" className="block text-xs font-semibold text-stone-600">
                Max spice (0–5)
              </label>
              <input
                id="f-max-spice"
                type="number"
                min={0}
                max={5}
                value={filters.maxSpice}
                onChange={(e) => setFilters({ ...filters, maxSpice: e.target.value })}
                placeholder="5"
                className="mt-1 w-full rounded-xl border border-stone-300 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div className="mt-4">
            <p className="text-xs font-semibold text-stone-600">Exclude allergens</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {ALLERGENS.map((alg) => {
                const active = filters.allergens.includes(alg.value);
                return (
                  <button
                    key={alg.value}
                    type="button"
                    onClick={() => toggleAllergen(alg.value)}
                    aria-pressed={active}
                    className={`rounded-full border px-3 py-1 text-xs font-semibold transition ${
                      active
                        ? 'border-rose-500 bg-rose-50 text-rose-700'
                        : 'border-stone-200 bg-stone-50 text-stone-600 hover:bg-stone-100'
                    }`}
                  >
                    {active ? '✕ ' : '+ '}
                    {alg.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-stone-100 pt-4">
            <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-stone-700">
              <input
                type="checkbox"
                checked={filters.includeClosed}
                onChange={(e) => setFilters({ ...filters, includeClosed: e.target.checked })}
                className="h-4 w-4 rounded border-stone-300 text-orange-600 focus:ring-orange-500"
              />
              Show closed restaurants (view-only, cannot order)
            </label>
            <button
              type="button"
              onClick={resetFilters}
              className="inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-semibold text-stone-600 hover:bg-stone-100"
            >
              <X className="h-3.5 w-3.5" />
              Reset filters
            </button>
          </div>
        </section>
      )}

      {/* Results */}
      <div className="mt-6">
        <ErrorAlert message={error} />
        {loading ? (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {[1, 2, 3, 4, 5, 6].map((n) => (
              <RestaurantCardSkeleton key={n} />
            ))}
          </div>
        ) : sortedItems.length === 0 ? (
          <div className="rounded-2xl border border-stone-200 bg-white py-16 text-center">
            <p className="text-base font-bold text-stone-900">No matching restaurants found</p>
            <p className="mt-1 text-sm text-stone-500">
              Try loosening price, spice, or ETA filters — your profile safety rules stay protected.
            </p>
            <button
              type="button"
              onClick={resetFilters}
              className="mt-4 rounded-xl bg-orange-600 px-4 py-2 text-xs font-semibold text-white hover:bg-orange-700"
            >
              Clear filters
            </button>
          </div>
        ) : (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {sortedItems.map((r) => (
              <RestaurantCard key={r.id} restaurant={r} />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
