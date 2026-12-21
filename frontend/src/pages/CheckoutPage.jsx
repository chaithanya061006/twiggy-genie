import { useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ShieldCheck, MapPin, ArrowLeft, AlertTriangle } from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useCart } from '../context/CartContext';
import { useToast } from '../context/ToastContext';
import { CITIES, formatINR } from '../utils/constants';
import { OrderConfirmationModal } from '../components/OrderConfirmationModal';
import { ErrorAlert } from '../components/ErrorAlert';

export function CheckoutPage() {
  const { token, profile } = useAuth();
  const { cart, refreshCart } = useCart();
  const toast = useToast();
  const navigate = useNavigate();

  const [address, setAddress] = useState(profile?.address || '');
  const [city, setCity] = useState(profile?.city || 'Bengaluru');
  const [preview, setPreview] = useState(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [modalStage, setModalStage] = useState('initial'); // 'initial' | 'high_value'
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  // Prevent duplicate clicks or accidental double submission
  const submitLockRef = useRef(false);

  const items = cart?.items || [];

  const handleRequestPreview = async (e) => {
    e.preventDefault();
    if (loadingPreview || submitLockRef.current) return;
    setError('');
    if (!address.trim() || address.trim().length < 3) {
      setError('Please enter a valid delivery address before previewing your order.');
      return;
    }
    setLoadingPreview(true);
    try {
      const res = await apiRequest('/orders/preview', {
        method: 'POST',
        token,
        body: {
          delivery_address: address.trim(),
          delivery_city: city,
        },
      });
      setPreview(res);
      setModalStage('initial');
      setModalOpen(true);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingPreview(false);
    }
  };

  // Stage 1 click: either opens Stage 2 high-value modal (> ₹2,000) or places normal order
  const handleConfirmInitial = async () => {
    if (!preview || submitLockRef.current) return;
    if (preview.requires_high_value_reconfirm) {
      // Do NOT call approve-high-value or place_order yet — require a separate second click!
      setModalStage('high_value');
      return;
    }

    submitLockRef.current = true;
    setSubmitting(true);
    setError('');
    try {
      const order = await apiRequest('/orders', {
        method: 'POST',
        token,
        body: { confirmation_id: preview.confirmation_id },
      });
      setModalOpen(false);
      setPreview(null);
      await refreshCart();
      toast.success(`Order ${order.id.slice(0, 8)} placed!`);
      navigate(`/orders/${order.id}/track`);
    } catch (err) {
      // Never auto-retry order placement on failure/network uncertainty
      setModalOpen(false);
      setPreview(null);
      setError(
        err.status === 0
          ? 'Network error while placing order. To avoid duplicates, we did NOT retry. Please check Orders before trying again.'
          : err.message
      );
    } finally {
      setSubmitting(false);
      submitLockRef.current = false;
    }
  };

  // Stage 2 click (orders > ₹2,000): calls separate approve-high-value endpoint, then places order
  const handleApproveHighValueAndPlace = async () => {
    if (!preview || submitLockRef.current) return;
    submitLockRef.current = true;
    setSubmitting(true);
    setError('');
    try {
      const expectedTotal = String(preview.pricing?.total_inr || '0.00');
      const approval = await apiRequest(
        `/orders/confirmations/${encodeURIComponent(preview.confirmation_id)}/approve-high-value`,
        {
          method: 'POST',
          token,
          body: { expected_total_inr: expectedTotal },
        }
      );

      const order = await apiRequest('/orders', {
        method: 'POST',
        token,
        body: {
          confirmation_id: preview.confirmation_id,
          high_value_approval_id: approval.high_value_approval_id,
        },
      });
      setModalOpen(false);
      setPreview(null);
      await refreshCart();
      toast.success(`High-value order ${order.id.slice(0, 8)} approved & placed!`);
      navigate(`/orders/${order.id}/track`);
    } catch (err) {
      setModalOpen(false);
      setPreview(null);
      setError(
        err.status === 0
          ? 'Network error while placing high-value order. To avoid duplicates, we did NOT retry. Please check Orders before trying again.'
          : err.message
      );
    } finally {
      setSubmitting(false);
      submitLockRef.current = false;
    }
  };

  if (items.length === 0) {
    return (
      <div className="mx-auto max-w-2xl px-4 py-16 text-center">
        <h1 className="text-2xl font-bold text-stone-900">Your cart is empty</h1>
        <p className="mt-2 text-sm text-stone-500">Add items before proceeding to checkout.</p>
        <Link
          to="/restaurants"
          className="mt-5 inline-flex rounded-xl bg-orange-600 px-5 py-2.5 text-sm font-semibold text-white"
        >
          Browse Restaurants
        </Link>
      </div>
    );
  }

  const totalNum = Number(cart.pricing?.total_inr || 0);
  const willRequireHighValue = totalNum > 2000;

  return (
    <div className="mx-auto max-w-4xl px-4 py-8 sm:px-6 lg:px-8">
      <Link
        to="/cart"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-stone-600 hover:text-orange-600"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to cart
      </Link>

      <h1 className="mt-4 text-3xl font-extrabold tracking-tight text-stone-900">
        Checkout &amp; Confirmation
      </h1>
      <p className="mt-1 text-sm text-stone-500">
        Simulated checkout — no real payment is processed. Orders require explicit confirmation.
      </p>

      <div className="mt-6">
        <ErrorAlert message={error} />
      </div>

      <form onSubmit={handleRequestPreview} className="mt-6 grid gap-6 lg:grid-cols-12">
        <section className="space-y-4 lg:col-span-7">
          <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-xs">
            <h2 className="flex items-center gap-2 text-base font-bold text-stone-900">
              <MapPin className="h-4 w-4 text-orange-600" />
              Delivery Details
            </h2>
            <div className="mt-4 space-y-4">
              <div>
                <label htmlFor="co-address" className="block text-xs font-semibold text-stone-700">
                  Delivery address *
                </label>
                <textarea
                  id="co-address"
                  required
                  rows={2}
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  placeholder="Enter your full delivery address"
                  className="mt-1.5 w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 focus:outline-none"
                />
              </div>
              <div>
                <label htmlFor="co-city" className="block text-xs font-semibold text-stone-700">
                  City *
                </label>
                <select
                  id="co-city"
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  className="mt-1.5 w-full rounded-xl border border-stone-300 bg-white px-3.5 py-2.5 text-sm focus:border-orange-500 focus:outline-none"
                >
                  {CITIES.map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          {willRequireHighValue && (
            <div className="flex items-start gap-2.5 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
              <div>
                <p className="font-bold">High-value order safety enabled (&gt; ₹2,000)</p>
                <p className="mt-0.5">
                  You will review the preview first, then approve the exact total in a second
                  separate confirmation modal before the order is placed.
                </p>
              </div>
            </div>
          )}
        </section>

        <aside className="lg:col-span-5">
          <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-xs">
            <h2 className="text-base font-bold text-stone-900">{cart.restaurant_name}</h2>
            <ul className="mt-3 space-y-2 border-b border-stone-100 pb-3 text-xs text-stone-700">
              {items.map((item) => (
                <li key={item.dish_id} className="flex justify-between gap-2">
                  <span>
                    {item.quantity}× {item.name}
                  </span>
                  <span className="font-semibold text-stone-900">
                    {formatINR(item.line_total_inr)}
                  </span>
                </li>
              ))}
            </ul>
            <dl className="mt-3 space-y-1.5 text-xs text-stone-600">
              <div className="flex justify-between">
                <dt>Subtotal</dt>
                <dd>{formatINR(cart.pricing?.subtotal_inr)}</dd>
              </div>
              <div className="flex justify-between">
                <dt>Delivery fee</dt>
                <dd>{formatINR(cart.pricing?.delivery_fee_inr)}</dd>
              </div>
              <div className="flex justify-between">
                <dt>GST</dt>
                <dd>{formatINR(cart.pricing?.gst_inr)}</dd>
              </div>
              <div className="flex justify-between pt-2 text-base font-extrabold text-stone-900">
                <dt>Total</dt>
                <dd>{formatINR(cart.pricing?.total_inr)}</dd>
              </div>
            </dl>

            <button
              type="submit"
              disabled={loadingPreview}
              className="mt-5 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-orange-600 px-4 py-3 text-sm font-bold text-white shadow-sm hover:bg-orange-700 disabled:opacity-60"
            >
              <ShieldCheck className="h-4 w-4" />
              {loadingPreview ? 'Preparing preview…' : 'Preview Order (No Charge)'}
            </button>
            <p className="mt-2.5 text-center text-[11px] text-stone-500">
              Preview issues a 5-minute single-use server confirmation token
            </p>
          </div>
        </aside>
      </form>

      <OrderConfirmationModal
        open={modalOpen}
        stage={modalStage}
        preview={preview}
        submitting={submitting}
        onClose={() => {
          setModalOpen(false);
          setPreview(null);
        }}
        onConfirmInitial={handleConfirmInitial}
        onApproveHighValueAndPlace={handleApproveHighValueAndPlace}
      />
    </div>
  );
}
