import { useState } from 'react';
import { Flame, Star, Clock, Plus, Minus, ShieldAlert, Leaf } from 'lucide-react';
import { formatINR, getAllergenLabel, getDietMeta } from '../utils/constants';
import { DishImage } from './DishImage';

export function DishCard({
  dish,
  restaurantOpen = true,
  onAdd,
  adding = false,
  blockedReason = null,
}) {
  const [qty, setQty] = useState(1);
  const dietMeta = getDietMeta(dish.veg_type);
  const canOrder = restaurantOpen && dish.can_order !== false && !blockedReason;

  const handleAdd = async () => {
    if (!canOrder || adding) return;
    await onAdd(dish, qty);
  };

  return (
    <article className="group flex flex-col justify-between overflow-hidden rounded-2xl border border-stone-200 bg-white p-4 shadow-xs transition hover:border-orange-200">
      <div>
        <DishImage
          name={dish.name}
          vegType={dish.veg_type}
          jainFriendly={Boolean(dish.jain_friendly)}
          className="mb-3 h-40 w-full"
          roundedClass="rounded-xl"
        />
        <div className="flex items-start justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <span
              className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold ${dietMeta.badgeClass}`}
            >
              {dietMeta.short}
            </span>
            {dish.jain_friendly && (
              <span className="inline-flex items-center gap-0.5 rounded-full border border-lime-200 bg-lime-50 px-2 py-0.5 text-[11px] font-semibold text-lime-800">
                <Leaf className="h-3 w-3" />
                Jain
              </span>
            )}
            <span className="rounded-md bg-stone-100 px-1.5 py-0.5 font-mono text-[11px] text-stone-600">
              {dish.id}
            </span>
          </div>
          <span className="inline-flex shrink-0 items-center gap-0.5 text-xs font-semibold text-stone-700">
            <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" />
            {Number(dish.rating).toFixed(1)}
          </span>
        </div>

        <h3 className="mt-2.5 text-base font-bold text-stone-900">{dish.name}</h3>
        <div className="mt-1 flex flex-wrap items-center gap-3 text-xs text-stone-500">
          <span className="text-base font-extrabold text-stone-900">{formatINR(dish.price)}</span>
          <span className="inline-flex items-center gap-1">
            <Clock className="h-3.5 w-3.5 text-stone-400" />
            Prep {dish.prep_minutes}m
            {dish.eta_minutes != null ? ` · ETA ~${dish.eta_minutes}m` : ''}
          </span>
        </div>

        {/* Spice meter 0-5 */}
        <div className="mt-2.5 flex items-center gap-1.5" aria-label={`Spice level ${dish.spice_level} out of 5`}>
          <span className="text-[11px] font-medium text-stone-500">Spice</span>
          <div className="flex items-center gap-0.5">
            {[1, 2, 3, 4, 5].map((lvl) => (
              <Flame
                key={lvl}
                className={`h-3.5 w-3.5 ${
                  lvl <= dish.spice_level
                    ? 'fill-orange-500 text-orange-500'
                    : 'text-stone-200'
                }`}
              />
            ))}
          </div>
          <span className="text-[11px] text-stone-500">({dish.spice_level}/5)</span>
        </div>

        {/* Allergen chips */}
        <div className="mt-2.5 flex flex-wrap gap-1.5">
          {dish.allergens && dish.allergens.length > 0 ? (
            dish.allergens.map((alg) => (
              <span
                key={alg}
                className="rounded-md border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800"
              >
                Contains {getAllergenLabel(alg)}
              </span>
            ))
          ) : (
            <span className="rounded-md border border-emerald-100 bg-emerald-50/70 px-2 py-0.5 text-[11px] font-medium text-emerald-700">
              No listed allergens
            </span>
          )}
        </div>

        {blockedReason && (
          <p className="mt-2.5 inline-flex items-start gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-xs font-medium text-rose-700">
            <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>{blockedReason}</span>
          </p>
        )}
      </div>

      <div className="mt-4 flex items-center justify-between gap-2 border-t border-stone-100 pt-3">
        <div className="inline-flex items-center rounded-xl border border-stone-200 bg-stone-50">
          <button
            type="button"
            disabled={!canOrder || qty <= 1}
            onClick={() => setQty((q) => Math.max(1, q - 1))}
            aria-label="Decrease quantity"
            className="p-1.5 text-stone-600 transition hover:text-stone-900 disabled:opacity-40"
          >
            <Minus className="h-3.5 w-3.5" />
          </button>
          <span className="min-w-7 text-center text-xs font-bold text-stone-900">{qty}</span>
          <button
            type="button"
            disabled={!canOrder || qty >= 50}
            onClick={() => setQty((q) => Math.min(50, q + 1))}
            aria-label="Increase quantity"
            className="p-1.5 text-stone-600 transition hover:text-stone-900 disabled:opacity-40"
          >
            <Plus className="h-3.5 w-3.5" />
          </button>
        </div>

        <button
          type="button"
          disabled={!canOrder || adding}
          onClick={handleAdd}
          className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-orange-600 px-3 py-2 text-xs font-semibold text-white transition hover:bg-orange-700 disabled:cursor-not-allowed disabled:bg-stone-200 disabled:text-stone-500"
        >
          {!restaurantOpen
            ? 'Restaurant Closed'
            : adding
              ? 'Adding…'
              : `Add · ${formatINR(dish.price * qty)}`}
        </button>
      </div>
    </article>
  );
}
