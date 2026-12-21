import { AlertTriangle, X } from 'lucide-react';
import { useCart } from '../context/CartContext';

export function ReplaceCartModal() {
  const { replaceConflict, confirmReplaceCart, cancelReplaceCart } = useCart();

  if (!replaceConflict) return null;

  return (
    <div
      className="fixed inset-0 z-[80] flex items-center justify-center p-4"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="replace-cart-title"
    >
      <div className="fixed inset-0 bg-stone-900/50 backdrop-blur-xs" onClick={cancelReplaceCart} />
      <div className="relative z-10 w-full max-w-md rounded-2xl border border-stone-200 bg-white p-6 shadow-2xl">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="rounded-xl bg-amber-100 p-2.5 text-amber-700">
              <AlertTriangle className="h-5 w-5" />
            </span>
            <div>
              <h2 id="replace-cart-title" className="text-base font-bold text-stone-900">
                Replace existing cart?
              </h2>
              <p className="text-xs text-stone-500">Single-restaurant cart policy</p>
            </div>
          </div>
          <button
            type="button"
            onClick={cancelReplaceCart}
            aria-label="Close modal"
            className="rounded-lg p-1 text-stone-400 hover:bg-stone-100 hover:text-stone-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <p className="mt-4 text-sm leading-relaxed text-stone-600">
          Your cart currently contains items from{' '}
          <strong className="font-mono text-stone-900">{replaceConflict.currentRestaurantId}</strong>.
          Adding{' '}
          <strong className="text-stone-900">
            {replaceConflict.quantity}× {replaceConflict.dishName || replaceConflict.dishId}
          </strong>{' '}
          from{' '}
          <strong className="font-mono text-stone-900">{replaceConflict.requestedRestaurantId}</strong>{' '}
          will clear your current cart.
        </p>

        <div className="mt-6 flex justify-end gap-2.5">
          <button
            type="button"
            onClick={cancelReplaceCart}
            className="rounded-xl border border-stone-300 bg-white px-4 py-2 text-sm font-semibold text-stone-700 hover:bg-stone-50"
          >
            Keep current cart
          </button>
          <button
            type="button"
            onClick={confirmReplaceCart}
            className="rounded-xl bg-orange-600 px-4 py-2 text-sm font-semibold text-white hover:bg-orange-700"
          >
            Yes, replace cart
          </button>
        </div>
      </div>
    </div>
  );
}
