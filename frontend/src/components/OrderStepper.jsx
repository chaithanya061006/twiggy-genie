import { Check, XCircle } from 'lucide-react';
import { ORDER_LIFECYCLE_STEPS, formatDateTime } from '../utils/constants';

export function OrderStepper({ status, timeline = {} }) {
  if (status === 'CANCELLED') {
    return (
      <div className="rounded-2xl border border-rose-200 bg-rose-50 p-5">
        <div className="flex items-center gap-3 text-rose-700">
          <XCircle className="h-6 w-6 shrink-0" />
          <div>
            <p className="text-sm font-bold">Order Cancelled (Simulated Lifecycle)</p>
            <p className="text-xs text-rose-600">
              Cancelled at {formatDateTime(timeline.cancelled_at)}
            </p>
          </div>
        </div>
      </div>
    );
  }

  const activeIdx = ORDER_LIFECYCLE_STEPS.findIndex((s) => s.key === status);

  return (
    <div className="rounded-2xl border border-stone-200 bg-white p-5">
      <div className="mb-4 flex items-center justify-between">
        <p className="text-xs font-semibold tracking-wide text-stone-500 uppercase">
          Simulated Delivery Lifecycle
        </p>
        <span className="rounded-full bg-orange-50 px-2.5 py-0.5 text-[11px] font-bold text-orange-700">
          {status}
        </span>
      </div>
      <ol className="grid grid-cols-1 gap-4 sm:grid-cols-5 sm:gap-2">
        {ORDER_LIFECYCLE_STEPS.map((step, idx) => {
          const completed = idx <= activeIdx;
          const isCurrent = idx === activeIdx;
          const ts = timeline?.[step.timeField];

          return (
            <li key={step.key} className="relative flex items-start gap-3 sm:flex-col sm:items-center sm:text-center">
              <span
                className={`relative z-10 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border-2 text-xs font-bold transition ${
                  completed
                    ? isCurrent
                      ? 'border-orange-600 bg-orange-600 text-white shadow-md shadow-orange-500/30'
                      : 'border-emerald-600 bg-emerald-600 text-white'
                    : 'border-stone-200 bg-stone-50 text-stone-400'
                }`}
              >
                {completed && !isCurrent ? <Check className="h-4 w-4" /> : idx + 1}
              </span>
              <div className="min-w-0">
                <p
                  className={`text-xs font-bold ${
                    completed ? 'text-stone-900' : 'text-stone-400'
                  }`}
                >
                  {step.label}
                </p>
                <p className="mt-0.5 text-[11px] text-stone-500">{formatDateTime(ts)}</p>
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
