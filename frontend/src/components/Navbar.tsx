import React, { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Ticket, Globe, LogOut, LogIn, Menu, X, ShieldCheck, BarChart3 } from 'lucide-react';
import { useI18n } from '../lib/i18n';
import { useAuth } from '../lib/auth';

export const Navbar: React.FC = () => {
  const { locale, setLocale, t } = useI18n();
  const { authenticated, user, hasRole, login, logout } = useAuth();
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);

  const isActive = (path: string) =>
    location.pathname === path
      ? 'text-ocean font-semibold bg-bluebadge/70'
      : 'text-[#3E5363] hover:text-ocean hover:bg-bluebg';

  const links = (
    <>
      <Link to="/" onClick={() => setMobileOpen(false)} className={`px-3.5 py-2 rounded-lg text-sm transition ${isActive('/')}`}>
        {t.nav.home}
      </Link>
      <Link to="/events" onClick={() => setMobileOpen(false)} className={`px-3.5 py-2 rounded-lg text-sm transition ${isActive('/events')}`}>
        {t.nav.catalog}
      </Link>
      {authenticated && (
        <Link to="/orders" onClick={() => setMobileOpen(false)} className={`px-3.5 py-2 rounded-lg text-sm transition ${isActive('/orders')}`}>
          {t.nav.orders}
        </Link>
      )}
      {hasRole('organizer', 'admin') && (
        <Link
          to="/organizer"
          onClick={() => setMobileOpen(false)}
          className={`px-3.5 py-2 rounded-lg text-sm transition inline-flex items-center gap-1.5 ${isActive('/organizer')}`}
        >
          <BarChart3 className="w-4 h-4" />
          {t.nav.organizer}
        </Link>
      )}
      {hasRole('admin') && (
        <Link
          to="/admin"
          onClick={() => setMobileOpen(false)}
          className={`px-3.5 py-2 rounded-lg text-sm transition inline-flex items-center gap-1.5 ${isActive('/admin')}`}
        >
          <ShieldCheck className="w-4 h-4" />
          {t.nav.admin}
        </Link>
      )}
    </>
  );

  return (
    <header className="sticky top-0 z-40 bg-white/95 backdrop-blur border-b border-bluebadge">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
        <Link to="/" className="flex items-center gap-2.5 group shrink-0">
          <div className="w-9 h-9 rounded-xl bg-ocean text-white flex items-center justify-center shadow-sm group-hover:bg-ocean-hover transition">
            <Ticket className="w-5 h-5" />
          </div>
          <span className="text-xl font-extrabold tracking-tight text-ocean">EventHub</span>
        </Link>

        <nav className="hidden md:flex items-center gap-1">{links}</nav>

        <div className="flex items-center gap-2.5">
          {/* Dynamic FR / EN Switcher */}
          <button
            type="button"
            onClick={() => setLocale(locale === 'fr' ? 'en' : 'fr')}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-bluebadge bg-bluebg text-xs font-semibold text-ocean hover:bg-bluebadge transition"
            aria-label="Toggle language"
          >
            <Globe className="w-3.5 h-3.5" />
            <span>{locale === 'fr' ? 'FR' : 'EN'}</span>
          </button>

          {authenticated && user ? (
            <div className="hidden sm:flex items-center gap-2.5">
              <div className="text-right leading-tight">
                <div className="text-xs font-semibold text-[#172A3A]">{user.name || user.username}</div>
                <div className="text-[11px] text-ocean font-medium uppercase tracking-wide">
                  {user.roles.includes('admin')
                    ? 'admin'
                    : user.roles.includes('organizer')
                      ? 'organizer'
                      : 'attendee'}
                </div>
              </div>
              <button
                onClick={logout}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold text-[#3E5363] border border-bluebadge hover:bg-bluebg hover:text-ocean transition"
              >
                <LogOut className="w-3.5 h-3.5" />
                {t.nav.logout}
              </button>
            </div>
          ) : (
            <button
              onClick={login}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-sm font-semibold bg-ocean text-white hover:bg-ocean-hover shadow-sm transition"
            >
              <LogIn className="w-4 h-4" />
              {t.nav.login}
            </button>
          )}

          <button
            onClick={() => setMobileOpen((v) => !v)}
            className="md:hidden p-2 rounded-lg text-ocean hover:bg-bluebg"
            aria-label="Menu"
          >
            {mobileOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
          </button>
        </div>
      </div>

      {mobileOpen && (
        <div className="md:hidden border-t border-bluebadge bg-white px-4 py-3 flex flex-col gap-1">
          {links}
          {authenticated && (
            <button
              onClick={() => {
                setMobileOpen(false);
                logout();
              }}
              className="mt-2 inline-flex items-center justify-center gap-2 px-4 py-2 rounded-xl text-sm font-semibold border border-bluebadge text-ocean"
            >
              <LogOut className="w-4 h-4" />
              {t.nav.logout}
            </button>
          )}
        </div>
      )}
    </header>
  );
};
