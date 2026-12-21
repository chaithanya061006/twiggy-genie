import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Clock3, XCircle, Radio, ShoppingBag } from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { formatDateTime, formatINR, getOrderStatusBadgeClass } from '../utils/constants';
import { ErrorAlert } from '../components/ErrorAlert';

export function OrdersPage() {
  const { token } = useAuth();
  const toast = useToast();
  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [cancelTarget, setCancelTarget] = useState(null);
  const [cancelling, setCancelling] = useState(false);

  const loadOrders = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await apiRequest('/orders', { token });
      setOrders(res.items || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    loadOrders();
  }, [loadOrders]);

  const handleConfirmCancel = async () => {
    if (!cancelTarget || cancelling) return;
    setCancelling(true);
    try {
      await apiRequest(`/orders/${cancelTarget.id}/cancel`, {
        method: 'POST',
        token,
        body: { reason: 'Cancelled by user from order history.' },
      });
      toast.info('Order cancelled.');
      setCancelTarget(null);
      await loadOrders();
    } catch (err) {
      toast.error(err.message);
      setCancelTarget(null);
    } finally {
      setCancelling(false);
    }
  };

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6 lg:px-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-3xl font-extrabold tracking-tight text-stone-900">Your Orders</h1>
          <p className="mt-1 text-sm text-stone-500">
            Simulated delivery lifecycle synced deterministically from the server
          </p>
        </div>
        <button
          type="button"
          onClick={loadOrders}
          className="rounded-xl border border-stone-300 bg-white px-3.5 py-2 text-xs font-semibold text-stone-700 hover:bg-stone-50"
        >
          Refresh
        </button>
      </div>

      <div className="mt-4">
        <ErrorAlert message={error} onRetry={loadOrders} />
      </div>

      {loading ? (
        <div className="mt-6 space-y-4">
          {[1, 2].map((n) => (
            <div key={n} className="skeleton h-36 rounded-2xl" />
          ))}
        </div>
      ) : orders.length === 0 ? (
        <div className="mt-8 flex flex-col items-center rounded-3xl border border-stone-200 bg-white px-6 py-16 text-center">
          <span className="rounded-2xl bg-orange-50 p-4 text-orange-500">
            <ShoppingBag className="h-8 w-8" />
          </span>
          <h2 className="mt-4 text-lg font-bold text-stone-900">No orders yet</h2>
          <p className="mt-1 text-sm text-stone-500">
            Place your first simulated order via browsing or Twiggy Genie chat.
          </p>
          <Link
            to="/restaurants"
            className="mt-5 rounded-xl bg-orange-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-orange-700"
          >
            Discover Restaurants
          </Link>
        </div>
      ) : (
        <div className="mt-6 space-y-4">
          {orders.map((order) => (
            <article
              key={order.id}
              className="rounded-2xl border border-stone-200 bg-white p-5 shadow-xs"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-base font-bold text-stone-900">
                      {order.restaurant_name || order.restaurant_id}
                    </h2>
                    <span
                      className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${getOrderStatusBadgeClass(
                        order.status
                      )}`}
                    >
                      {order.status}
                    </span>
                    {order.high_value_reconfirmed && (
                      <span className="rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] font-bold text-amber-800">
                        High-Value Approved
                      </span>
                    )}
                  </div>
                  <p className="mt-1 font-mono text-[11px] text-stone-500">
                    Order ID: {order.id}
                  </p>
                  <p className="mt-0.5 inline-flex items-center gap-1 text-xs text-stone-500">
                    <Clock3 className="h-3.5 w-3.5" />
                    {formatDateTime(order.created_at)} · ETA ~{order.eta_minutes}m
                  </p>
                </div>

                <div className="text-right">
                  <p className="text-lg font-extrabold text-stone-900">
                    {formatINR(order.total_inr)}
                  </p>
                  <p className="text-xs text-stone-500">{order.items?.length || 0} line items</p>
                </div>
              </div>

              <ul className="mt-3 flex flex-wrap gap-2 border-t border-stone-100 pt-3 text-xs text-stone-700">
                {(order.items || []).map((item) => (
                  <li
                    key={item.dish_id}
                    className="rounded-lg bg-stone-50 px-2.5 py-1 font-medium"
                  >
                    {item.quantity}× {item.dish_name}{' '}
                    <span className="font-mono text-[10px] text-stone-400">({item.dish_id})</span>
                  </li>
                ))}
              </ul>

              <div className="mt-4 flex flex-wrap items-center justify-end gap-2.5">
                {order.can_cancel && (
                  <button
                    type="button"
                    onClick={() => setCancelTarget(order)}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-white px-3.5 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50"
                  >
                    <XCircle className="h-3.5 w-3.5" />
                    Cancel Order
                  </button>
                )}
                <Link
                  to={`/orders/${order.id}/track`}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-orange-600 px-4 py-2 text-xs font-semibold text-white hover:bg-orange-700"
                >
                  <Radio className="h-3.5 w-3.5" />
                  Live Track
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}

      {/* Cancel Confirmation Modal */}
      {cancelTarget && (
        <div
          className="fixed inset-0 z-[80] flex items-center justify-center p-4"
          role="alertdialog"
          aria-modal="true"
        >
          <div
            className="fixed inset-0 bg-stone-900/50 backdrop-blur-xs"
            onClick={() => !cancelling && setCancelTarget(null)}
          />
          <div className="relative z-10 w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl">
            <h2 className="text-base font-bold text-stone-900">Cancel this order?</h2>
            <p className="mt-2 text-sm text-stone-600">
              Order <strong className="font-mono">{cancelTarget.id.slice(0, 8)}…</strong> from{' '}
              <strong>{cancelTarget.restaurant_name || cancelTarget.restaurant_id}</strong> will be
              permanently marked <strong>CANCELLED</strong>.
            </p>
            <div className="mt-5 flex justify-end gap-2.5">
              <button
                type="button"
                disabled={cancelling}
                onClick={() => setCancelTarget(null)}
                className="rounded-xl border border-stone-300 px-4 py-2 text-sm font-semibold text-stone-700 hover:bg-stone-50"
              >
                Keep order
              </button>
              <button
                type="button"
                disabled={cancelling}
                onClick={handleConfirmCancel}
                className="rounded-xl bg-rose-600 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-700 disabled:opacity-60"
              >
                {cancelling ? 'Cancelling…' : 'Yes, cancel order'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
