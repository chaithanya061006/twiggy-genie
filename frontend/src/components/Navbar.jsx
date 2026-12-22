import { Link, NavLink, useNavigate } from 'react-router-dom';
import {
  Sparkles,
  ShoppingBag,
  User,
  LogOut,
  Menu,
  X,
  UtensilsCrossed,
  Clock3,
  Users,
} from 'lucide-react';
import { useState } from 'react';
import { BrandLogo } from './BrandLogo';
import { useAuth } from '../context/AuthContext';
import { useCart } from '../context/CartContext';

export function Navbar() {
  const { user, isAuthenticated, logout } = useAuth();
  const { itemCount, setDrawerOpen } = useCart();
  const navigate = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);

  const navLinkClass = ({ isActive }) =>
    `inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
      isActive
        ? 'bg-orange-50 text-orange-700'
        : 'text-stone-600 hover:bg-stone-100 hover:text-stone-900'
    }`;

  const handleLogout = () => {
    logout('Signed out safely.');
    setMobileOpen(false);
    navigate('/');
  };

  return (
    <header className="sticky top-0 z-40 border-b border-stone-200/80 bg-white/90 backdrop-blur-md">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        <Link to="/" className="shrink-0 rounded-lg focus:outline-none">
          <BrandLogo />
        </Link>

        {/* Desktop nav */}
        <nav className="hidden items-center gap-1 lg:flex" aria-label="Primary navigation">
          <NavLink to="/restaurants" className={navLinkClass}>
            <UtensilsCrossed className="h-4 w-4" />
            Discover
          </NavLink>
          <NavLink to="/genie" className={navLinkClass}>
            <Sparkles className="h-4 w-4" />
            Genie AI
          </NavLink>
          {isAuthenticated && (
            <NavLink to="/groups" className={navLinkClass}>
              <Users className="h-4 w-4" />
              Groups
            </NavLink>
          )}
          {isAuthenticated && (
            <NavLink to="/orders" className={navLinkClass}>
              <Clock3 className="h-4 w-4" />
              Orders
            </NavLink>
          )}
        </nav>

        {/* Right actions */}
        <div className="flex items-center gap-2">
          {isAuthenticated ? (
            <>
              <button
                type="button"
                onClick={() => setDrawerOpen(true)}
                aria-label={`Open cart (${itemCount} items)`}
                className="relative inline-flex items-center gap-1.5 rounded-xl border border-stone-200 bg-white px-3 py-2 text-sm font-semibold text-stone-800 shadow-xs transition hover:border-orange-300 hover:bg-orange-50/60"
              >
                <ShoppingBag className="h-4 w-4 text-orange-600" />
                <span className="hidden sm:inline">Cart</span>
                {itemCount > 0 && (
                  <span className="ml-0.5 inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-orange-600 px-1.5 text-[11px] font-bold text-white">
                    {itemCount}
                  </span>
                )}
              </button>

              <Link
                to="/profile"
                className="hidden items-center gap-2 rounded-xl border border-stone-200 bg-stone-50 px-3 py-2 text-sm font-medium text-stone-700 transition hover:border-stone-300 hover:bg-stone-100 lg:inline-flex"
              >
                <User className="h-4 w-4 text-stone-500" />
                <span className="max-w-[120px] truncate">
                  {user?.full_name || user?.email?.split('@')[0] || 'Profile'}
                </span>
              </Link>

              <button
                type="button"
                onClick={handleLogout}
                title="Sign out"
                aria-label="Sign out"
                className="hidden rounded-xl p-2 text-stone-500 transition hover:bg-rose-50 hover:text-rose-600 lg:inline-flex"
              >
                <LogOut className="h-4 w-4" />
              </button>
            </>
          ) : (
            <div className="hidden items-center gap-2 lg:flex">
              <Link
                to="/login"
                className="rounded-xl px-4 py-2 text-sm font-semibold text-stone-700 transition hover:bg-stone-100"
              >
                Sign in
              </Link>
              <Link
                to="/register"
                className="rounded-xl bg-orange-600 px-4 py-2 text-sm font-semibold text-white shadow-sm shadow-orange-600/20 transition hover:bg-orange-700"
              >
                Create account
              </Link>
            </div>
          )}

          {/* Mobile / tablet menu button */}
          <button
            type="button"
            onClick={() => setMobileOpen((v) => !v)}
            aria-label="Toggle navigation menu"
            aria-expanded={mobileOpen}
            className="inline-flex rounded-xl border border-stone-200 p-2 text-stone-700 lg:hidden"
          >
            {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>
      </div>

      {/* Mobile / tablet drawer */}
      {mobileOpen && (
        <div className="border-t border-stone-200 bg-white px-4 py-3 lg:hidden">
          <div className="flex flex-col gap-1">
            <NavLink to="/restaurants" className={navLinkClass} onClick={() => setMobileOpen(false)}>
              <UtensilsCrossed className="h-4 w-4" />
              Discover Restaurants
            </NavLink>
            <NavLink to="/genie" className={navLinkClass} onClick={() => setMobileOpen(false)}>
              <Sparkles className="h-4 w-4" />
              Genie AI Chat
            </NavLink>
            {isAuthenticated ? (
              <>
                <NavLink to="/cart" className={navLinkClass} onClick={() => setMobileOpen(false)}>
                  <ShoppingBag className="h-4 w-4" />
                  Cart ({itemCount})
                </NavLink>
                <NavLink to="/groups" className={navLinkClass} onClick={() => setMobileOpen(false)}>
                  <Users className="h-4 w-4" />
                  Group Orders
                </NavLink>
                <NavLink to="/orders" className={navLinkClass} onClick={() => setMobileOpen(false)}>
                  <Clock3 className="h-4 w-4" />
                  Orders
                </NavLink>
                <NavLink to="/profile" className={navLinkClass} onClick={() => setMobileOpen(false)}>
                  <User className="h-4 w-4" />
                  Profile
                </NavLink>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-left text-sm font-medium text-rose-600 hover:bg-rose-50"
                >
                  <LogOut className="h-4 w-4" />
                  Sign out
                </button>
              </>
            ) : (
              <div className="mt-2 flex flex-col gap-2 border-t border-stone-100 pt-3">
                <Link
                  to="/login"
                  onClick={() => setMobileOpen(false)}
                  className="rounded-xl border border-stone-200 px-4 py-2.5 text-center text-sm font-semibold text-stone-800"
                >
                  Sign in
                </Link>
                <Link
                  to="/register"
                  onClick={() => setMobileOpen(false)}
                  className="rounded-xl bg-orange-600 px-4 py-2.5 text-center text-sm font-semibold text-white"
                >
                  Create account
                </Link>
              </div>
            )}
          </div>
        </div>
      )}
    </header>
  );
}
