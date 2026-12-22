import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ShoppingBag, Plus, Minus, Trash2, ArrowRight, RefreshCw, ShieldCheck } from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useCart } from '../context/CartContext';
import { formatINR } from '../utils/constants';
import { DishImage } from '../components/DishImage';

export function CartPage() {
  const { token } = useAuth();
  const { cart, loading, updateItemQuantity, removeItem, replaceItem, clearCart } = useCart();
  const [replacingDishId, setReplacingDishId] = useState(null);
  const [replacementOptions, setReplacementOptions] = useState([]);
  const [selectedReplacement, setSelectedReplacement] = useState('');

  useEffect(() => {
    if (!replacingDishId || !cart?.restaurant_id) return;
    let active = true;
    apiRequest(`/restaurants/${encodeURIComponent(cart.restaurant_id)}/menu`, { token })
      .then((res) => {
        if (!active) return;
        const opts = (res.items || []).filter((d) => d.id !== replacingDishId);
        setReplacementOptions(opts);
        setSelectedReplacement(opts[0]?.id || '');
      })
      .catch(() => {
        if (active) setReplacementOptions([]);
      });
    return () => {
      active = false;
    };
  }, [replacingDishId, cart?.restaurant_id, token]);

  const handleConfirmReplace = async () => {
    if (!replacingDishId || !selectedReplacement) return;
    try {
      await replaceItem(replacingDishId, selectedReplacement);
    } finally {
      setReplacingDishId(null);
    }
  };

  const items = cart?.items || [];
  const pricing = cart?.pricing;
  const budget = cart?.effective_budget_inr;
  const totalNum = Number(pricing?.total_inr || 0);
  const overBudget = budget != null && totalNum > Number(budget);

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6 lg:px-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-extrabold tracking-tight text-stone-900">Shopping Cart</h1>
          <p className="mt-1 text-sm text-stone-500">
            Synchronized live with direct browsing and Twiggy Genie chat
          </p>
        </div>
        {items.length > 0 && (
          <button
            type="button"
            onClick={clearCart}
            className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100"
          >
            <Trash2 className="h-3.5 w-3.5" />
            Clear cart
          </button>
        )}
      </div>

      {loading && !cart ? (
        <div className="mt-6 skeleton h-48 rounded-2xl" />
      ) : items.length === 0 ? (
        <div className="mt-8 flex flex-col items-center rounded-3xl border border-stone-200 bg-white px-6 py-16 text-center shadow-xs">
          <span className="rounded-2xl bg-orange-50 p-4 text-orange-500">
            <ShoppingBag className="h-9 w-9" />
          </span>
          <h2 className="mt-4 text-lg font-bold text-stone-900">Your cart is empty</h2>
          <p className="mt-1 max-w-md text-sm text-stone-500">
            Explore 120 kitchens or ask Genie to pick allergen-safe dishes inside your budget.
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <Link
              to="/restaurants"
              className="rounded-xl bg-orange-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-orange-700"
            >
              Browse Restaurants
            </Link>
            <Link
              to="/genie"
              className="rounded-xl border border-stone-300 bg-white px-5 py-2.5 text-sm font-semibold text-stone-700 hover:bg-stone-50"
            >
              Ask Genie AI
            </Link>
          </div>
        </div>
      ) : (
        <div className="mt-6 grid gap-6 lg:grid-cols-12">
          <section className="space-y-4 lg:col-span-8">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-orange-100 bg-orange-50/70 px-5 py-3.5">
              <div>
                <p className="text-sm font-bold text-stone-900">{cart.restaurant_name}</p>
                <p className="text-xs text-stone-600">
                  Restaurant ID: <span className="font-mono">{cart.restaurant_id}</span>
                  {cart.eta_minutes != null ? ` · Estimated ETA ~${cart.eta_minutes} mins` : ''}
                </p>
              </div>
              <Link
                to={`/restaurants/${cart.restaurant_id}`}
                className="text-xs font-semibold text-orange-700 hover:underline"
              >
                Add more items
              </Link>
            </div>

            <div className="divide-y divide-stone-100 rounded-2xl border border-stone-200 bg-white shadow-xs">
              {items.map((item) => (
                <div key={item.dish_id} className="p-4 sm:p-5">
                  <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
                    <div className="flex min-w-0 items-center gap-3.5">
                      <DishImage
                        name={item.name}
                        vegType={item.veg_type}
                        jainFriendly={Boolean(item.jain_friendly)}
                        className="h-16 w-16 shrink-0"
                        roundedClass="rounded-xl"
                      />
                      <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-base font-bold text-stone-900">{item.name}</h3>
                        <span className="rounded bg-stone-100 px-1.5 py-0.5 font-mono text-[11px] text-stone-600">
                          {item.dish_id}
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-stone-500">
                        {formatINR(item.unit_price_inr)} each · Spice {item.spice_level}/5
                        {item.jain_friendly ? ' · Jain-friendly' : ''}
                      </p>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-3">
                      <div className="inline-flex items-center rounded-xl border border-stone-200 bg-stone-50">
                        <button
                          type="button"
                          onClick={() =>
                            item.quantity <= 1
                              ? removeItem(item.dish_id)
                              : updateItemQuantity(item.dish_id, item.quantity - 1)
                          }
                          aria-label={`Decrease ${item.name}`}
                          className="p-2 text-stone-600 hover:text-stone-900"
                        >
                          <Minus className="h-3.5 w-3.5" />
                        </button>
                        <span className="min-w-8 text-center text-sm font-bold">
                          {item.quantity}
                        </span>
                        <button
                          type="button"
                          onClick={() => updateItemQuantity(item.dish_id, item.quantity + 1)}
                          aria-label={`Increase ${item.name}`}
                          className="p-2 text-stone-600 hover:text-stone-900"
                        >
                          <Plus className="h-3.5 w-3.5" />
                        </button>
                      </div>

                      <span className="min-w-20 text-right text-sm font-extrabold text-stone-900">
                        {formatINR(item.line_total_inr)}
                      </span>

                      <button
                        type="button"
                        onClick={() => setReplacingDishId(item.dish_id)}
                        className="rounded-lg border border-stone-200 p-2 text-stone-500 hover:border-orange-300 hover:text-orange-600"
                        title="Replace dish"
                        aria-label={`Replace ${item.name}`}
                      >
                        <RefreshCw className="h-3.5 w-3.5" />
                      </button>

                      <button
                        type="button"
                        onClick={() => removeItem(item.dish_id)}
                        className="rounded-lg border border-stone-200 p-2 text-stone-500 hover:border-rose-300 hover:text-rose-600"
                        title="Remove dish"
                        aria-label={`Remove ${item.name}`}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>

                  {replacingDishId === item.dish_id && (
                    <div className="mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-stone-200 bg-stone-50 p-3">
                      <select
                        value={selectedReplacement}
                        onChange={(e) => setSelectedReplacement(e.target.value)}
                        aria-label="Choose replacement dish"
                        className="min-w-[200px] flex-1 rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs"
                      >
                        {replacementOptions.map((opt) => (
                          <option key={opt.id} value={opt.id}>
                            {opt.id} — {opt.name} ({formatINR(opt.price)})
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        disabled={!selectedReplacement}
                        onClick={handleConfirmReplace}
                        className="rounded-lg bg-orange-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-orange-700 disabled:opacity-50"
                      >
                        Replace
                      </button>
                      <button
                        type="button"
                        onClick={() => setReplacingDishId(null)}
                        className="rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs font-semibold text-stone-700"
                      >
                        Cancel
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </section>

          <aside className="lg:col-span-4">
            <div className="sticky top-24 rounded-2xl border border-stone-200 bg-white p-5 shadow-xs">
              <h2 className="text-base font-bold text-stone-900">Bill Summary</h2>
              <p className="mt-0.5 text-[11px] text-stone-500">
                Server-calculated using exact dataset prices
              </p>

              <dl className="mt-4 space-y-2 text-sm">
                <div className="flex justify-between text-stone-600">
                  <dt>Subtotal</dt>
                  <dd className="font-medium text-stone-900">{formatINR(pricing?.subtotal_inr)}</dd>
                </div>
                <div className="flex justify-between text-stone-600">
                  <dt>Delivery fee</dt>
                  <dd className="font-medium text-stone-900">
                    {formatINR(pricing?.delivery_fee_inr)}
                  </dd>
                </div>
                <div className="flex justify-between text-stone-600">
                  <dt>GST</dt>
                  <dd className="font-medium text-stone-900">{formatINR(pricing?.gst_inr)}</dd>
                </div>
                <div className="flex justify-between border-t border-stone-200 pt-3 text-base font-extrabold text-stone-900">
                  <dt>Final Total</dt>
                  <dd>{formatINR(pricing?.total_inr)}</dd>
                </div>
              </dl>

              {budget != null && (
                <div
                  className={`mt-4 rounded-xl border px-3 py-2 text-xs font-medium ${
                    overBudget
                      ? 'border-rose-200 bg-rose-50 text-rose-700'
                      : 'border-emerald-200 bg-emerald-50 text-emerald-700'
                  }`}
                >
                  Budget limit: {formatINR(budget)} —{' '}
                  {overBudget ? 'exceeded' : 'within budget'}
                </div>
              )}

              {(cart.effective_diet || cart.effective_allergens?.length > 0) && (
                <p className="mt-3 inline-flex items-start gap-1.5 text-[11px] text-emerald-700">
                  <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <span>
                    Guardrails active: {cart.effective_diet || 'any'}
                    {cart.effective_allergens?.length > 0
                      ? ` · blocking ${cart.effective_allergens.join(', ')}`
                      : ''}
                  </span>
                </p>
              )}

              <Link
                to="/checkout"
                className="mt-5 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-orange-600 px-4 py-3 text-sm font-bold text-white shadow-sm hover:bg-orange-700"
              >
                Proceed to Checkout
                <ArrowRight className="h-4 w-4" />
              </Link>
              <p className="mt-2.5 text-center text-[11px] text-stone-500">
                No order is placed until you confirm on checkout
              </p>
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
