import { ShieldAlert, ShieldCheck, X, Clock, MapPin } from 'lucide-react';
import { formatINR } from '../utils/constants';

/**
 * Explicit two-stage human consent modal:
 * - stage = 'initial': displays exact preview (items, qty, total, address, ETA)
 *   and requires explicit click on Confirm Order (for <= INR 2000) or
 *   Continue to High-Value Approval (for > INR 2000).
 * - stage = 'high_value': separate second modal clearly displaying the exact
 *   > INR 2000 total and requiring a second explicit approval click.
 */
export function OrderConfirmationModal({
  open,
  stage = 'initial',
  preview,
  submitting = false,
  onClose,
  onConfirmInitial,
  onApproveHighValueAndPlace,
}) {
  if (!open || !preview) return null;

  const isHighValue = Boolean(preview.requires_high_value_reconfirm);
  const total = preview.pricing?.total_inr ?? preview.quoted_total_inr ?? 0;

  return (
    <div
      className="fixed inset-0 z-[80] flex items-center justify-center p-4"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="order-confirm-title"
    >
      <div
        className="fixed inset-0 bg-stone-900/55 backdrop-blur-xs"
        onClick={() => !submitting && onClose()}
      />

      <div className="relative z-10 w-full max-w-lg animate-fade-in-up rounded-2xl border border-stone-200 bg-white p-6 shadow-2xl">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <span
              className={`rounded-xl p-2.5 ${
                stage === 'high_value'
                  ? 'bg-amber-100 text-amber-700'
                  : 'bg-orange-100 text-orange-700'
              }`}
            >
              {stage === 'high_value' ? (
                <ShieldAlert className="h-5 w-5" />
              ) : (
                <ShieldCheck className="h-5 w-5" />
              )}
            </span>
            <div>
              <h2 id="order-confirm-title" className="text-lg font-bold text-stone-900">
                {stage === 'high_value'
                  ? 'High-Value Order Approval (Step 2 of 2)'
                  : isHighValue
                    ? 'Review Order Preview (Step 1 of 2)'
                    : 'Confirm Your Order'}
              </h2>
              <p className="text-xs text-stone-500">
                {stage === 'high_value'
                  ? 'Additional approval required for orders above ₹2,000'
                  : 'Simulated order — no real payment will be charged'}
              </p>
            </div>
          </div>
          <button
            type="button"
            disabled={submitting}
            onClick={onClose}
            aria-label="Cancel confirmation"
            className="rounded-lg p-1.5 text-stone-400 hover:bg-stone-100 hover:text-stone-700 disabled:opacity-40"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {stage === 'high_value' ? (
          <div className="mt-5 space-y-4">
            <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-center">
              <p className="text-xs font-semibold tracking-wide text-amber-800 uppercase">
                Final Payable Total
              </p>
              <p className="mt-1 text-3xl font-extrabold text-amber-950">{formatINR(total)}</p>
              <p className="mt-1 text-xs text-amber-800">
                from <strong>{preview.restaurant_name}</strong> ({preview.restaurant_id})
              </p>
            </div>
            <p className="text-sm leading-relaxed text-stone-600">
              This order exceeds the ₹2,000 high-value safety threshold. Click{' '}
              <strong>Approve &amp; Place Order</strong> below to submit your separate second
              approval to the server.
            </p>
            <div className="flex flex-col-reverse gap-2.5 sm:flex-row sm:justify-end">
              <button
                type="button"
                disabled={submitting}
                onClick={onClose}
                className="rounded-xl border border-stone-300 bg-white px-4 py-2.5 text-sm font-semibold text-stone-700 hover:bg-stone-50 disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={onApproveHighValueAndPlace}
                className="rounded-xl bg-amber-600 px-5 py-2.5 text-sm font-bold text-white shadow-sm hover:bg-amber-700 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {submitting ? 'Approving & placing…' : `Approve & Place (${formatINR(total)})`}
              </button>
            </div>
          </div>
        ) : (
          <div className="mt-5 space-y-4">
            <div className="rounded-xl border border-stone-200 bg-stone-50 p-3.5 text-sm">
              <div className="flex items-center justify-between font-bold text-stone-900">
                <span>{preview.restaurant_name}</span>
                <span className="font-mono text-xs text-stone-500">{preview.restaurant_id}</span>
              </div>
              <ul className="mt-2.5 space-y-1.5 border-t border-stone-200 pt-2.5 text-xs text-stone-700">
                {(preview.items || []).map((item) => (
                  <li key={item.dish_id} className="flex justify-between gap-2">
                    <span>
                      {item.quantity}× {item.name}{' '}
                      <span className="font-mono text-stone-400">({item.dish_id})</span>
                    </span>
                    <span className="font-semibold text-stone-900">
                      {formatINR(item.line_total_inr)}
                    </span>
                  </li>
                ))}
              </ul>
              <div className="mt-2.5 space-y-1 border-t border-stone-200 pt-2.5 text-xs text-stone-600">
                <div className="flex justify-between">
                  <span>Subtotal</span>
                  <span>{formatINR(preview.pricing?.subtotal_inr)}</span>
                </div>
                <div className="flex justify-between">
                  <span>Delivery fee</span>
                  <span>{formatINR(preview.pricing?.delivery_fee_inr)}</span>
                </div>
                <div className="flex justify-between">
                  <span>GST</span>
                  <span>{formatINR(preview.pricing?.gst_inr)}</span>
                </div>
                <div className="flex justify-between pt-1 text-sm font-extrabold text-stone-900">
                  <span>Total</span>
                  <span>{formatINR(total)}</span>
                </div>
              </div>
            </div>

            <div className="flex flex-col gap-1.5 text-xs text-stone-600">
              <p className="inline-flex items-start gap-1.5">
                <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-orange-500" />
                <span>
                  Deliver to: <strong className="text-stone-900">{preview.delivery_address}</strong>{' '}
                  ({preview.delivery_city})
                </span>
              </p>
              <p className="inline-flex items-center gap-1.5">
                <Clock className="h-3.5 w-3.5 shrink-0 text-orange-500" />
                <span>
                  Estimated arrival: <strong className="text-stone-900">~{preview.eta_minutes} mins</strong>
                </span>
              </p>
            </div>

            {isHighValue && (
              <div className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs font-medium text-amber-800">
                Because this order exceeds ₹2,000, clicking Continue opens a separate second
                high-value approval screen. Your order is not placed yet.
              </div>
            )}

            <div className="flex flex-col-reverse gap-2.5 sm:flex-row sm:justify-end">
              <button
                type="button"
                disabled={submitting}
                onClick={onClose}
                className="rounded-xl border border-stone-300 bg-white px-4 py-2.5 text-sm font-semibold text-stone-700 hover:bg-stone-50 disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={onConfirmInitial}
                className="rounded-xl bg-orange-600 px-5 py-2.5 text-sm font-bold text-white shadow-sm hover:bg-orange-700 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {submitting
                  ? 'Placing order…'
                  : isHighValue
                    ? 'Continue to High-Value Approval'
                    : `Confirm Order (${formatINR(total)})`}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
