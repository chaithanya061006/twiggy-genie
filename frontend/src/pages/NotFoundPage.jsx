import { Link } from 'react-router-dom';
import { Home, UtensilsCrossed } from 'lucide-react';

export function NotFoundPage() {
  return (
    <div className="mx-auto flex max-w-lg flex-col items-center justify-center px-4 py-24 text-center">
      <p className="text-6xl font-extrabold text-orange-600">404</p>
      <h1 className="mt-3 text-2xl font-bold text-stone-900">Page not found</h1>
      <p className="mt-2 text-sm text-stone-500">
        We couldn&apos;t find that page. Head back home or discover open restaurants.
      </p>
      <div className="mt-6 flex gap-3">
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 rounded-xl bg-orange-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-orange-700"
        >
          <Home className="h-4 w-4" />
          Home
        </Link>
        <Link
          to="/restaurants"
          className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 bg-white px-4 py-2.5 text-sm font-semibold text-stone-700 hover:bg-stone-50"
        >
          <UtensilsCrossed className="h-4 w-4" />
          Restaurants
        </Link>
      </div>
    </div>
  );
}
