import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, Radio, MapPin, XCircle } from 'lucide-react';
import { apiRequest } from '../api/client';
import { streamSseRequest } from '../api/sse';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { formatINR } from '../utils/constants';
import { OrderStepper } from '../components/OrderStepper';
import { ErrorAlert } from '../components/ErrorAlert';

export function OrderTrackingPage() {
  const { orderId } = useParams();
  const { token, logout } = useAuth();
  const toast = useToast();

  const [order, setOrder] = useState(null);
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState('');
  const [cancelOpen, setCancelOpen] = useState(false);
  const [cancelling, setCancelling] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setError('');
    setStreaming(true);

    streamSseRequest(
      `/orders/${encodeURIComponent(orderId)}/stream?poll_interval_seconds=2&max_duration_seconds=300`,
      {
        method: 'GET',
        token,
        signal: controller.signal,
        onUnauthorized: (msg) => logout(msg),
        onEvent: (eventName, payload) => {
          if (controller.signal.aborted) return;
          if (eventName === 'order_status' && payload?.id) {
            setOrder(payload);
          } else if (eventName === 'stream_end') {
            setStreaming(false);
          }
        },
      }
    )
      .catch((err) => {
        if (err?.name !== 'AbortError' && !controller.signal.aborted) {
          setError(err.message);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setStreaming(false);
        }
      });

    return () => controller.abort();
  }, [orderId, token, logout]);

  const handleCancel = async () => {
    if (!order || cancelling) return;
    setCancelling(true);
    try {
      const updated = await apiRequest(`/orders/${encodeURIComponent(order.id)}/cancel`, {
        method: 'POST',
        token,
        body: { reason: 'Cancelled from live tracking screen.' },
      });
      setOrder(updated);
      setStreaming(false);
      setCancelOpen(false);
      toast.info('Order cancelled.');
    } catch (err) {
      toast.error(err.message);
      setCancelOpen(false);
    } finally {
      setCancelling(false);
    }
  };

  return (
    <div className="mx-auto max-w-4xl px-4 py-8 sm:px-6 lg:px-8">
      <Link
        to="/orders"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-stone-600 hover:text-orange-600"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to orders
      </Link>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-3xl font-extrabold tracking-tight text-stone-900">
            Live Order Tracking
          </h1>
          <p className="mt-1 font-mono text-xs text-stone-500">Order ID: {orderId}</p>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${
            streaming
              ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
              : 'border-stone-200 bg-stone-100 text-stone-600'
          }`}
        >
          <Radio className={`h-3.5 w-3.5 ${streaming ? 'animate-pulse' : ''}`} />
          {streaming ? 'Live SSE connected' : 'Stream closed'}
        </span>
      </div>

      <div className="mt-4">
        <ErrorAlert message={error} />
      </div>

      {!order && !error ? (
        <div className="mt-6 space-y-4">
          <div className="skeleton h-32 rounded-2xl" />
          <div className="skeleton h-48 rounded-2xl" />
        </div>
      ) : order ? (
        <div className="mt-6 space-y-6">
          <OrderStepper status={order.status} timeline={order.timeline} />

          <div className="grid gap-5 sm:grid-cols-2">
            <section className="rounded-2xl border border-stone-200 bg-white p-5 shadow-xs">
              <h2 className="text-sm font-bold text-stone-900">Items Ordered</h2>
              <p className="mt-0.5 text-xs text-stone-500">
                {order.restaurant_name || order.restaurant_id}
              </p>
              <ul className="mt-3 space-y-2 border-t border-stone-100 pt-3 text-xs text-stone-700">
                {(order.items || []).map((i) => (
                  <li key={i.dish_id} className="flex justify-between">
                    <span>
                      {i.quantity}× {i.dish_name}{' '}
                      <span className="font-mono text-stone-400">({i.dish_id})</span>
                    </span>
                    <span className="font-semibold text-stone-900">
                      {formatINR(i.line_total_inr)}
                    </span>
                  </li>
                ))}
              </ul>
              <div className="mt-3 flex justify-between border-t border-stone-200 pt-3 text-sm font-extrabold text-stone-900">
                <span>Total</span>
                <span>{formatINR(order.total_inr)}</span>
              </div>
            </section>

            <section className="flex flex-col justify-between rounded-2xl border border-stone-200 bg-white p-5 shadow-xs">
              <div>
                <h2 className="text-sm font-bold text-stone-900">Delivery Info</h2>
                <p className="mt-3 inline-flex items-start gap-2 text-sm text-stone-700">
                  <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-orange-500" />
                  <span>
                    {order.delivery_address} ({order.delivery_city})
                  </span>
                </p>
                <p className="mt-2 text-xs text-stone-500">
                  Estimated delivery window: <strong>~{order.eta_minutes} minutes</strong>.
                  Lifecycle transitions are simulated automatically using server timestamps (zero
                  Gemini API calls).
                </p>
              </div>

              {order.can_cancel && (
                <button
                  type="button"
                  onClick={() => setCancelOpen(true)}
                  className="mt-4 inline-flex w-full items-center justify-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                >
                  <XCircle className="h-4 w-4" />
                  Cancel Order
                </button>
              )}
            </section>
          </div>
        </div>
      ) : null}

      {cancelOpen && (
        <div
          className="fixed inset-0 z-[80] flex items-center justify-center p-4"
          role="alertdialog"
          aria-modal="true"
        >
          <div
            className="fixed inset-0 bg-stone-900/50 backdrop-blur-xs"
            onClick={() => !cancelling && setCancelOpen(false)}
          />
          <div className="relative z-10 w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl">
            <h2 className="text-base font-bold text-stone-900">Confirm cancellation</h2>
            <p className="mt-2 text-sm text-stone-600">
              Are you sure you want to cancel this order? Cancellation is only allowed before food
              preparation starts.
            </p>
            <div className="mt-5 flex justify-end gap-2.5">
              <button
                type="button"
                disabled={cancelling}
                onClick={() => setCancelOpen(false)}
                className="rounded-xl border border-stone-300 px-4 py-2 text-sm font-semibold text-stone-700"
              >
                Keep order
              </button>
              <button
                type="button"
                disabled={cancelling}
                onClick={handleCancel}
                className="rounded-xl bg-rose-600 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-700 disabled:opacity-60"
              >
                {cancelling ? 'Cancelling…' : 'Yes, cancel'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
