import { Link } from 'react-router-dom';
import { Star, Clock, MapPin, Utensils, ShieldAlert } from 'lucide-react';
import { CUISINE_GRADIENTS } from '../utils/constants';

export function RestaurantCard({ restaurant }) {
  const isOpen = Boolean(restaurant.is_open);
  const gradient =
    CUISINE_GRADIENTS[restaurant.cuisine] || 'from-orange-500 via-amber-500 to-orange-600';
  const priceBand = '₹'.repeat(Math.min(4, Math.max(1, restaurant.price_band || 2)));

  return (
    <Link
      to={`/restaurants/${encodeURIComponent(restaurant.id)}`}
      className={`group flex flex-col overflow-hidden rounded-2xl border bg-white shadow-xs transition duration-200 ${
        isOpen
          ? 'border-stone-200 hover:-translate-y-0.5 hover:border-orange-200 hover:shadow-md'
          : 'border-stone-200 opacity-75 hover:opacity-90'
      }`}
    >
      {/* Original illustrated gradient header (no fabricated photographs) */}
      <div className={`relative flex h-32 items-end justify-between bg-gradient-to-br ${gradient} p-4`}>
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_top_right,rgba(255,255,255,0.28),transparent_55%)]" />
        <div className="absolute top-3 left-3 flex items-center gap-1.5">
          <span
            className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold shadow-xs ${
              isOpen
                ? 'bg-white/95 text-emerald-700'
                : 'bg-stone-900/85 text-white'
            }`}
          >
            {isOpen ? 'OPEN' : 'CLOSED'}
          </span>
          <span className="rounded-full bg-black/25 px-2 py-0.5 text-[11px] font-semibold text-white backdrop-blur-xs">
            {restaurant.id}
          </span>
        </div>
        <div className="absolute top-3 right-3 inline-flex items-center gap-1 rounded-full bg-white/95 px-2 py-0.5 text-xs font-bold text-stone-900 shadow-xs">
          <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" />
          {Number(restaurant.rating).toFixed(1)}
        </div>
        <div className="relative z-10 flex items-center gap-2 text-white">
          <span className="inline-flex h-8 w-8 items-center justify-center rounded-xl bg-white/20 backdrop-blur-xs">
            <Utensils className="h-4 w-4" />
          </span>
          <span className="text-xs font-semibold tracking-wide uppercase drop-shadow-xs">
            {restaurant.cuisine}
          </span>
        </div>
      </div>

      <div className="flex flex-1 flex-col p-4">
        <h3 className="line-clamp-1 text-base font-bold text-stone-900 transition group-hover:text-orange-600">
          {restaurant.name}
        </h3>
        <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-stone-500">
          <span className="inline-flex items-center gap-1">
            <MapPin className="h-3.5 w-3.5 text-stone-400" />
            {restaurant.city}
          </span>
          <span className="font-semibold text-stone-700">{priceBand}</span>
          {restaurant.estimated_eta_minutes != null && (
            <span className="inline-flex items-center gap-1 font-medium text-stone-700">
              <Clock className="h-3.5 w-3.5 text-orange-500" />
              ~{restaurant.estimated_eta_minutes} min
            </span>
          )}
        </div>

        <div className="mt-3 flex items-center justify-between border-t border-stone-100 pt-3 text-xs">
          <span className="text-stone-500">Hours: {restaurant.open_hours}</span>
          {restaurant.matching_dish_count != null && (
            <span className="rounded-full bg-orange-50 px-2 py-0.5 font-semibold text-orange-700">
              {restaurant.matching_dish_count} {restaurant.matching_dish_count === 1 ? 'dish' : 'dishes'}
            </span>
          )}
        </div>

        {!isOpen && (
          <p className="mt-2 inline-flex items-center gap-1 text-[11px] font-medium text-rose-600">
            <ShieldAlert className="h-3.5 w-3.5" />
            Currently closed — ordering disabled
          </p>
        )}
      </div>
    </Link>
  );
}
