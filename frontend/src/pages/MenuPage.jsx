import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  Star,
  Clock,
  MapPin,
  ShieldAlert,
  ShieldCheck,
  Search,
  Info,
  Users,
} from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useCart } from '../context/CartContext';
import { CUISINE_GRADIENTS } from '../utils/constants';
import { DishCard } from '../components/DishCard';
import { DishCardSkeleton } from '../components/Skeletons';
import { ErrorAlert } from '../components/ErrorAlert';

export function MenuPage() {
  const { restaurantId } = useParams();
  const { token, isAuthenticated } = useAuth();
  const { addItem, setDrawerOpen } = useCart();
  const navigate = useNavigate();

  const [menuData, setMenuData] = useState(null);
  const [dishSearch, setDishSearch] = useState('');
  const [maxPrice, setMaxPrice] = useState('');
  const [maxSpice, setMaxSpice] = useState('');
  const [loading, setLoading] = useState(true);
  const [addingDishId, setAddingDishId] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    const loadMenu = async () => {
      setLoading(true);
      setError('');
      const qs = new URLSearchParams();
      if (dishSearch.trim()) qs.set('search', dishSearch.trim());
      if (maxPrice) qs.set('max_price', maxPrice);
      if (maxSpice !== '') qs.set('max_spice', maxSpice);
      try {
        const res = await apiRequest(
          `/restaurants/${encodeURIComponent(restaurantId)}/menu${
            qs.toString() ? `?${qs.toString()}` : ''
          }`,
          { token, signal: controller.signal }
        );
        setMenuData(res);
      } catch (err) {
        if (err?.name !== 'AbortError') setError(err.message);
      } finally {
        setLoading(false);
      }
    };
    const timer = setTimeout(loadMenu, dishSearch ? 200 : 0);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [restaurantId, token, dishSearch, maxPrice, maxSpice]);

  const handleAddDish = async (dish, qty) => {
    if (!isAuthenticated) {
      navigate('/login', { state: { from: `/restaurants/${restaurantId}` } });
      return;
    }
    setAddingDishId(dish.id);
    try {
      const res = await addItem(dish.id, qty, { dishName: dish.name });
      if (res.ok) setDrawerOpen(true);
    } finally {
      setAddingDishId(null);
    }
  };

  const restaurant = menuData?.restaurant;
  const gradient =
    CUISINE_GRADIENTS[restaurant?.cuisine] || 'from-orange-500 via-amber-500 to-orange-600';

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
      <Link
        to="/restaurants"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-stone-600 hover:text-orange-600"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to restaurants
      </Link>

      <div className="mt-4">
        <ErrorAlert message={error} />
      </div>

      {loading && !restaurant ? (
        <div className="mt-6 space-y-6">
          <div className="skeleton h-44 w-full rounded-3xl" />
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[1, 2, 3, 4, 5, 6].map((n) => (
              <DishCardSkeleton key={n} />
            ))}
          </div>
        </div>
      ) : restaurant ? (
        <>
          {/* Restaurant Header Banner */}
          <section
            className={`mt-4 overflow-hidden rounded-3xl bg-gradient-to-br ${gradient} p-6 text-white shadow-md sm:p-8`}
          >
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${
                      restaurant.is_open ? 'bg-white text-emerald-700' : 'bg-stone-900 text-white'
                    }`}
                  >
                    {restaurant.is_open ? 'OPEN NOW' : 'CLOSED'}
                  </span>
                  <span className="rounded-full bg-black/25 px-2.5 py-0.5 font-mono text-xs font-semibold">
                    {restaurant.id}
                  </span>
                  <span className="rounded-full bg-white/20 px-2.5 py-0.5 text-xs font-semibold">
                    {restaurant.cuisine}
                  </span>
                </div>
                <h1 className="mt-3 text-3xl font-extrabold tracking-tight">{restaurant.name}</h1>
                <div className="mt-2 flex flex-wrap items-center gap-4 text-sm text-white/95">
                  <span className="inline-flex items-center gap-1">
                    <MapPin className="h-4 w-4" />
                    {restaurant.city}
                  </span>
                  <span className="inline-flex items-center gap-1 font-semibold">
                    <Star className="h-4 w-4 fill-amber-300 text-amber-300" />
                    {Number(restaurant.rating).toFixed(1)}
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <Clock className="h-4 w-4" />
                    {restaurant.open_hours}
                    {restaurant.estimated_eta_minutes != null
                      ? ` · ~${restaurant.estimated_eta_minutes} min ETA`
                      : ''}
                  </span>
                </div>
              </div>
              <Link
                to="/groups"
                className="inline-flex items-center gap-1.5 rounded-xl bg-white/95 px-4 py-2 text-xs font-bold text-orange-700 shadow-sm transition hover:bg-white"
              >
                <Users className="h-4 w-4" />
                Group Order
              </Link>
            </div>

            {/* Render restaurant description safely as plain text (never HTML) with trust note */}
            {restaurant.description && (
              <div className="mt-4 max-w-2xl rounded-xl bg-black/20 px-3.5 py-2.5 text-xs text-white/95 backdrop-blur-xs">
                <p>{restaurant.description}</p>
                <p className="mt-1 inline-flex items-center gap-1 text-[11px] text-amber-100">
                  <Info className="h-3 w-3 shrink-0" />
                  Untrusted restaurant data — rendered as plain text only.
                </p>
              </div>
            )}
          </section>

          {!restaurant.is_open && (
            <div className="mt-4 flex items-center gap-2.5 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-medium text-rose-800">
              <ShieldAlert className="h-5 w-5 shrink-0 text-rose-600" />
              This restaurant is currently closed. You can inspect its menu, but ordering is disabled.
            </div>
          )}

          {/* Active safety banner & menu controls */}
          <div className="mt-6 flex flex-col justify-between gap-4 rounded-2xl border border-stone-200 bg-white p-4 sm:flex-row sm:items-center">
            <div className="flex flex-1 flex-col gap-3 sm:flex-row">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-stone-400" />
                <input
                  type="search"
                  value={dishSearch}
                  onChange={(e) => setDishSearch(e.target.value)}
                  placeholder="Filter dishes by name…"
                  className="w-full rounded-xl border border-stone-300 py-2 pr-3 pl-9 text-sm focus:border-orange-500 focus:outline-none"
                />
              </div>
              <input
                type="number"
                min={50}
                max={2000}
                value={maxPrice}
                onChange={(e) => setMaxPrice(e.target.value)}
                placeholder="Max ₹"
                aria-label="Max dish price"
                className="w-full rounded-xl border border-stone-300 px-3 py-2 text-sm sm:w-28"
              />
              <select
                value={maxSpice}
                onChange={(e) => setMaxSpice(e.target.value)}
                aria-label="Maximum spice level"
                className="w-full rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm sm:w-44"
              >
                <option value="">Any spice (0–5)</option>
                <option value="0">Mild (0)</option>
                <option value="1">Light (≤ 1)</option>
                <option value="2">Medium (≤ 2)</option>
                <option value="3">Spicy (≤ 3)</option>
                <option value="4">Hot (≤ 4)</option>
              </select>
            </div>

            <div className="text-xs text-stone-600">
              Showing <strong>{menuData?.eligible_dish_count ?? 0}</strong> of{' '}
              <strong>{menuData?.total_dishes_on_menu ?? 0}</strong> dishes
              {(menuData?.applied_diet || menuData?.applied_allergens?.length > 0) && (
                <span className="ml-2 inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 font-semibold text-emerald-700">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  {menuData.applied_diet || 'safe'}
                  {menuData.applied_allergens?.length > 0
                    ? ` · no ${menuData.applied_allergens.join(', ')}`
                    : ''}
                </span>
              )}
            </div>
          </div>

          {/* Dishes Grid */}
          <div className="mt-6">
            {loading ? (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {[1, 2, 3, 4, 5, 6].map((n) => (
                  <DishCardSkeleton key={n} />
                ))}
              </div>
            ) : (menuData?.items || []).length === 0 ? (
              <div className="rounded-2xl border border-stone-200 bg-white py-14 text-center">
                <p className="text-base font-bold text-stone-900">
                  No eligible dishes match your filters
                </p>
                <p className="mt-1 text-sm text-stone-500">
                  Your dietary and allergen guardrails automatically hide incompatible items.
                </p>
              </div>
            ) : (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {menuData.items.map((dish) => (
                  <DishCard
                    key={dish.id}
                    dish={dish}
                    restaurantOpen={restaurant.is_open}
                    onAdd={handleAddDish}
                    adding={addingDishId === dish.id}
                  />
                ))}
              </div>
            )}
          </div>
        </>
      ) : null}
    </div>
  );
}
