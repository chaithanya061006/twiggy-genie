import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Sparkles, ShieldCheck, Loader2 } from 'lucide-react';
import { Navbar } from './Navbar';
import { CartDrawer } from './CartDrawer';
import { ReplaceCartModal } from './ReplaceCartModal';
import { BrandLogo } from './BrandLogo';
import { subscribeWakeup } from '../api/client';

export function Layout({ children }) {
  const { pathname } = useLocation();
  const isChatPage = pathname.startsWith('/genie');
  const [wakingUp, setWakingUp] = useState(false);

  useEffect(() => subscribeWakeup(setWakingUp), []);

  return (
    <div className="flex min-h-screen flex-col bg-stone-50 text-stone-900">
      <Navbar />

      {wakingUp && (
        <div
          role="status"
          aria-live="polite"
          className="border-b border-amber-200 bg-amber-50 px-4 py-2 text-center text-xs font-medium text-amber-900"
        >
          <span className="inline-flex items-center gap-2">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-amber-700" />
            Twiggy Genie is waking up. Your first request may take a little longer.
          </span>
        </div>
      )}

      <main className="flex-1">{children}</main>

      {!isChatPage && (
        <footer className="mt-16 border-t border-stone-200 bg-white">
          <div className="mx-auto flex max-w-7xl flex-col items-start justify-between gap-6 px-4 py-10 sm:flex-row sm:items-center sm:px-6 lg:px-8">
            <div className="space-y-2">
              <BrandLogo size="sm" showTagline />
              <p className="max-w-md text-xs leading-relaxed text-stone-500">
                Built for IndiaAI Open Round 2. Orders and payments are simulated — no real
                payment services are connected. Restaurant descriptions are treated strictly as
                untrusted third-party data.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-4 text-xs font-medium text-stone-600">
              <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-emerald-700">
                <ShieldCheck className="h-3.5 w-3.5" />
                Hard-blocked allergens & diet
              </span>
              <Link to="/restaurants" className="hover:text-orange-600">
                Discover
              </Link>
              <Link to="/genie" className="hover:text-orange-600">
                Genie AI
              </Link>
            </div>
          </div>
        </footer>
      )}

      {/* Floating quick-access Genie launcher on non-chat pages */}
      {!isChatPage && (
        <Link
          to="/genie"
          aria-label="Ask Twiggy Genie AI"
          className="fixed right-5 bottom-5 z-30 inline-flex items-center gap-2 rounded-full bg-gradient-to-r from-orange-500 to-orange-600 px-4 py-3 text-sm font-semibold text-white shadow-lg shadow-orange-600/30 transition hover:scale-[1.02] hover:from-orange-600 hover:to-orange-700"
        >
          <Sparkles className="h-4 w-4" />
          <span className="hidden sm:inline">Ask Genie</span>
        </Link>
      )}

      <CartDrawer />
      <ReplaceCartModal />
    </div>
  );
}
