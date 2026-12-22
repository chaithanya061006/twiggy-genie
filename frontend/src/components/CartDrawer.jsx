import { Link } from 'react-router-dom';
import { X, ShoppingBag, Plus, Minus, Trash2, ArrowRight } from 'lucide-react';
import { useCart } from '../context/CartContext';
import { formatINR } from '../utils/constants';
import { DishImage } from './DishImage';

export function CartDrawer() {
  const { cart, drawerOpen, setDrawerOpen, updateItemQuantity, removeItem, clearCart } = useCart();

  if (!drawerOpen) return null;

  const items = cart?.items || [];
  const pricing = cart?.pricing;
  const budget = cart?.effective_budget_inr;
  const totalNum = Number(pricing?.total_inr || 0);
  const overBudget = budget != null && totalNum > Number(budget);

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-label="Shopping cart"
    >
      <div
        className="fixed inset-0 bg-stone-900/40 backdrop-blur-xs"
        onClick={() => setDrawerOpen(false)}
      />
      <aside className="relative z-10 flex h-full w-full max-w-md flex-col bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-stone-200 px-5 py-4">
          <div className="flex items-center gap-2">
            <ShoppingBag className="h-5 w-5 text-orange-600" />
            <h2 className="text-base font-bold text-stone-900">Your Cart</h2>
            {cart?.total_quantity > 0 && (
              <span className="rounded-full bg-orange-100 px-2 py-0.5 text-xs font-bold text-orange-700">
                {cart.total_quantity}
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={() => setDrawerOpen(false)}
            aria-label="Close cart"
            className="rounded-lg p-1.5 text-stone-500 hover:bg-stone-100 hover:text-stone-900"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-5 py-4">
          {items.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center py-12 text-center">
              <div className="rounded-2xl bg-orange-50 p-4 text-orange-500">
                <ShoppingBag className="h-8 w-8" />
              </div>
              <p className="mt-4 text-sm font-semibold text-stone-900">Your cart is empty</p>
              <p className="mt-1 max-w-xs text-xs text-stone-500">
                Browse restaurants or ask Twiggy Genie to recommend safe dishes within your budget.
              </p>
              <div className="mt-5 flex gap-2">
                <Link
                  to="/restaurants"
                  onClick={() => setDrawerOpen(false)}
                  className="rounded-xl bg-orange-600 px-4 py-2 text-xs font-semibold text-white hover:bg-orange-700"
                >
                  Discover food
                </Link>
                <Link
                  to="/genie"
                  onClick={() => setDrawerOpen(false)}
                  className="rounded-xl border border-stone-200 px-4 py-2 text-xs font-semibold text-stone-700 hover:bg-stone-50"
                >
                  Ask Genie
                </Link>
              </div>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="flex items-center justify-between rounded-xl border border-orange-100 bg-orange-50/60 px-3.5 py-2.5 text-xs">
                <div>
                  <p className="font-bold text-stone-900">{cart.restaurant_name}</p>
                  <p className="text-stone-500">ID: {cart.restaurant_id}</p>
                </div>
                <button
                  type="button"
                  onClick={clearCart}
                  className="inline-flex items-center gap-1 rounded-lg px-2 py-1 font-medium text-rose-600 hover:bg-rose-50"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Clear
                </button>
              </div>

              <ul className="divide-y divide-stone-100">
                {items.map((item) => (
                  <li key={item.dish_id} className="flex items-start gap-3 py-3">
                    <DishImage
                      name={item.name}
                      vegType={item.veg_type}
                      jainFriendly={Boolean(item.jain_friendly)}
                      className="h-14 w-14 shrink-0"
                      roundedClass="rounded-lg"
                    />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-semibold text-stone-900">{item.name}</p>
                      <p className="text-xs text-stone-500">
                        <span className="font-mono">{item.dish_id}</span> · {formatINR(item.unit_price_inr)} each
                      </p>
                      <div className="mt-2 inline-flex items-center rounded-lg border border-stone-200 bg-stone-50">
                        <button
                          type="button"
                          onClick={() =>
                            item.quantity <= 1
                              ? removeItem(item.dish_id)
                              : updateItemQuantity(item.dish_id, item.quantity - 1)
                          }
                          aria-label={`Decrease quantity of ${item.name}`}
                          className="p-1 text-stone-600 hover:text-stone-900"
                        >
                          <Minus className="h-3.5 w-3.5" />
                        </button>
                        <span className="min-w-6 text-center text-xs font-bold">{item.quantity}</span>
                        <button
                          type="button"
                          onClick={() => updateItemQuantity(item.dish_id, item.quantity + 1)}
                          aria-label={`Increase quantity of ${item.name}`}
                          className="p-1 text-stone-600 hover:text-stone-900"
                        >
                          <Plus className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                    <div className="flex flex-col items-end gap-2">
                      <span className="text-sm font-bold text-stone-900">
                        {formatINR(item.line_total_inr)}
                      </span>
                      <button
                        type="button"
                        onClick={() => removeItem(item.dish_id)}
                        aria-label={`Remove ${item.name}`}
                        className="text-stone-400 hover:text-rose-600"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        {items.length > 0 && (
          <div className="border-t border-stone-200 bg-stone-50/70 px-5 py-4">
            <div className="space-y-1.5 text-xs text-stone-600">
              <div className="flex justify-between">
                <span>Subtotal</span>
                <span className="font-medium text-stone-900">{formatINR(pricing?.subtotal_inr)}</span>
              </div>
              <div className="flex justify-between">
                <span>Delivery fee</span>
                <span className="font-medium text-stone-900">{formatINR(pricing?.delivery_fee_inr)}</span>
              </div>
              <div className="flex justify-between">
                <span>GST</span>
                <span className="font-medium text-stone-900">{formatINR(pricing?.gst_inr)}</span>
              </div>
              <div className="flex justify-between border-t border-stone-200 pt-2 text-sm font-bold text-stone-900">
                <span>Total</span>
                <span>{formatINR(pricing?.total_inr)}</span>
              </div>
              {budget != null && (
                <p className={`pt-1 text-[11px] font-medium ${overBudget ? 'text-rose-600' : 'text-emerald-700'}`}>
                  Effective budget: {formatINR(budget)} {overBudget ? '(Exceeded)' : '(Within budget)'}
                </p>
              )}
            </div>

            <div className="mt-4 grid grid-cols-2 gap-2">
              <Link
                to="/cart"
                onClick={() => setDrawerOpen(false)}
                className="rounded-xl border border-stone-300 bg-white px-4 py-2.5 text-center text-xs font-semibold text-stone-800 hover:bg-stone-50"
              >
                View Cart
              </Link>
              <Link
                to="/checkout"
                onClick={() => setDrawerOpen(false)}
                className="inline-flex items-center justify-center gap-1 rounded-xl bg-orange-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-orange-700"
              >
                Checkout
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </div>
        )}
      </aside>
    </div>
  );
}
