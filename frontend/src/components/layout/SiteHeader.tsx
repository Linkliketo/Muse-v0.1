import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  ChevronDown,
  LayoutDashboard,
  LogOut,
  Menu,
  Settings,
  ShieldCheck,
  Ticket,
  UserRound,
  X,
} from 'lucide-react';
import { useAuth } from '../../lib/auth/AuthContext';
import { userDisplayName, userInitial } from '../../lib/auth/display';
import { useI18n } from '../../lib/i18n/I18nContext';
import { cn } from '../../lib/cn';
import { LanguageButton, ThemeButton } from '../AppearanceControls';

function BrandMark() {
  return (
    <Link to="/" className="flex min-h-11 items-center gap-2.5 rounded-full pr-1" aria-label="Sentiluna">
      <span
        aria-hidden="true"
        className="inline-block h-7 w-7 rounded-full"
        style={{
          background: 'radial-gradient(circle at 32% 28%, #ffffff 0%, #E4EEFF 34%, #9DBBF7 70%, #7f9fe6 100%)',
          boxShadow: 'inset -3px -4px 8px rgba(157,187,247,0.45), 0 4px 14px rgba(157,187,247,0.35)',
        }}
      />
      <span className="font-serif text-[23px] leading-none tracking-[-0.01em] text-fg">Sentiluna</span>
    </Link>
  );
}

export function SiteHeader() {
  const { t } = useI18n();
  const { user, isAuthenticated, isAdmin, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const userMenuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setMobileOpen(false);
    setUserMenuOpen(false);
  }, [location.pathname, location.search, location.hash]);

  useEffect(() => {
    if (!userMenuOpen) return;
    const onPointerDown = (event: MouseEvent) => {
      if (userMenuRef.current && !userMenuRef.current.contains(event.target as Node)) setUserMenuOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setUserMenuOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [userMenuOpen]);

  useEffect(() => {
    if (!mobileOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMobileOpen(false);
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [mobileOpen]);

  const currentPath = location.pathname;
  const redirectParam = encodeURIComponent(`${location.pathname}${location.search}`);
  const loginTo = `/login?redirect=${redirectParam}`;
  const registerTo = `/register?redirect=${redirectParam}`;
  const seriesLabel = t('nav.series');
  const redeemLabel = t('redeem.title');

  const handleLogout = () => {
    logout();
    setMobileOpen(false);
    setUserMenuOpen(false);
    navigate('/');
  };

  const navLinkClass = (active: boolean) =>
    cn(
      'inline-flex min-h-11 items-center rounded-full px-4 text-sm transition-colors',
      active ? 'bg-subtle text-fg' : 'text-fg-secondary hover:text-fg',
    );

  return (
    <header className="safe-top sticky top-0 z-40 border-b border-hairline bg-[color-mix(in_srgb,var(--bg-page-from)_82%,transparent)] backdrop-blur-xl">
      <div className="mx-auto flex h-14 w-full max-w-6xl items-center justify-between gap-2 px-4 md:h-[72px] md:px-6">
        <div className="flex min-w-0 items-center gap-6">
          <BrandMark />
          <nav aria-label={t('nav.menu')} className="hidden items-center gap-1 lg:flex">
            <Link to="/#series" className={navLinkClass(currentPath === '/')}>
              {seriesLabel}
            </Link>
            <Link to="/muse" className={navLinkClass(currentPath.startsWith('/muse'))}>
              {t('nav.studio')}
            </Link>
            <Link to="/redeem" className={navLinkClass(currentPath.startsWith('/redeem'))}>
              {redeemLabel}
            </Link>
          </nav>
        </div>

        <div className="flex items-center gap-0.5 sm:gap-1">
          <LanguageButton />
          <ThemeButton />

          {isAuthenticated && user ? (
            <div ref={userMenuRef} className="relative hidden lg:block">
              <button
                type="button"
                onClick={() => setUserMenuOpen((open) => !open)}
                aria-haspopup="menu"
                aria-expanded={userMenuOpen}
                aria-label={t('nav.userMenu')}
                className="btn btn-ghost min-h-11 gap-1.5 px-1.5"
              >
                <span
                  aria-hidden="true"
                  className="flex h-8 w-8 items-center justify-center rounded-full border border-hairline bg-subtle text-sm font-medium text-fg"
                >
                  {userInitial(user)}
                </span>
                <ChevronDown aria-hidden="true" size={14} strokeWidth={1.5} className="text-fg-tertiary" />
              </button>
              {userMenuOpen ? (
                <div
                  role="menu"
                  className="glass-card animate-fade-up absolute right-0 top-[calc(100%+8px)] z-50 w-56 rounded-2xl p-1.5 shadow-soft"
                >
                  <div className="px-3 py-2">
                    <p className="truncate text-sm font-medium text-fg">{userDisplayName(user)}</p>
                    <p className="truncate text-xs text-fg-tertiary">{user.email}</p>
                  </div>
                  <div className="hairline-divider my-1" />
                  <Link
                    role="menuitem"
                    to="/account"
                    className="flex min-h-11 items-center gap-2.5 rounded-xl px-3 text-sm text-fg-secondary hover:bg-subtle hover:text-fg"
                  >
                    <UserRound aria-hidden="true" size={17} strokeWidth={1.5} />
                    {t('nav.account')}
                  </Link>
                  <Link
                    role="menuitem"
                    to="/settings"
                    className="flex min-h-11 items-center gap-2.5 rounded-xl px-3 text-sm text-fg-secondary hover:bg-subtle hover:text-fg"
                  >
                    <Settings aria-hidden="true" size={17} strokeWidth={1.5} />
                    {t('nav.settings')}
                  </Link>
                  {isAdmin ? (
                    <Link
                      role="menuitem"
                      to="/admin/models"
                      className="flex min-h-11 items-center gap-2.5 rounded-xl px-3 text-sm text-fg-secondary hover:bg-subtle hover:text-fg"
                    >
                      <LayoutDashboard aria-hidden="true" size={17} strokeWidth={1.5} />
                      {t('nav.admin')}
                    </Link>
                  ) : null}
                  <div className="hairline-divider my-1" />
                  <button
                    role="menuitem"
                    type="button"
                    onClick={handleLogout}
                    className="flex min-h-11 w-full items-center gap-2.5 rounded-xl px-3 text-left text-sm text-fg-secondary hover:bg-subtle hover:text-fg"
                  >
                    <LogOut aria-hidden="true" size={17} strokeWidth={1.5} />
                    {t('nav.logout')}
                  </button>
                </div>
              ) : null}
            </div>
          ) : (
            <div className="hidden items-center gap-2 lg:flex">
              <Link to={loginTo} className="btn btn-ghost px-3 text-sm">
                {t('nav.login')}
              </Link>
              <Link to={registerTo} className="btn btn-primary px-4 text-sm">
                {t('nav.register')}
              </Link>
            </div>
          )}

          <button
            type="button"
            onClick={() => setMobileOpen((open) => !open)}
            aria-label={mobileOpen ? t('nav.closeMenu') : t('nav.openMenu')}
            aria-expanded={mobileOpen}
            className="btn btn-ghost btn-icon lg:hidden"
          >
            {mobileOpen ? (
              <X aria-hidden="true" size={20} strokeWidth={1.5} />
            ) : (
              <Menu aria-hidden="true" size={20} strokeWidth={1.5} />
            )}
          </button>
        </div>
      </div>

      {mobileOpen ? (
        <div className="animate-fade-up border-t border-hairline bg-[var(--bg-surface-solid)] px-4 pb-4 pt-3 lg:hidden">
          <nav aria-label={t('nav.menu')} className="flex flex-col gap-1">
            <Link
              to="/#series"
              onClick={() => setMobileOpen(false)}
              className="flex min-h-12 items-center rounded-xl px-3 text-[15px] text-fg hover:bg-subtle"
            >
              {seriesLabel}
            </Link>
            <Link
              to="/muse"
              onClick={() => setMobileOpen(false)}
              className="flex min-h-12 items-center rounded-xl px-3 text-[15px] text-fg hover:bg-subtle"
            >
              {t('nav.studio')}
            </Link>
            <Link
              to="/redeem"
              onClick={() => setMobileOpen(false)}
              className="flex min-h-12 items-center gap-2 rounded-xl px-3 text-[15px] text-fg hover:bg-subtle"
            >
              <Ticket aria-hidden="true" size={17} strokeWidth={1.5} />
              {redeemLabel}
            </Link>
            {isAuthenticated && user ? (
              <>
                <div className="hairline-divider my-2" />
                <div className="flex items-center gap-3 rounded-xl px-3 py-2">
                  <span
                    aria-hidden="true"
                    className="flex h-9 w-9 items-center justify-center rounded-full border border-hairline bg-subtle text-sm font-medium text-fg"
                  >
                    {userInitial(user)}
                  </span>
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium text-fg">{userDisplayName(user)}</p>
                    <p className="truncate text-xs text-fg-tertiary">{user.email}</p>
                  </div>
                </div>
                <Link
                  to="/muse/personas"
                  onClick={() => setMobileOpen(false)}
                  className="flex min-h-12 items-center gap-2.5 rounded-xl px-3 text-[15px] text-fg hover:bg-subtle"
                >
                  <UserRound aria-hidden="true" size={17} strokeWidth={1.5} />
                  {t('nav.personas')}
                </Link>
                <Link
                  to="/account"
                  onClick={() => setMobileOpen(false)}
                  className="flex min-h-12 items-center gap-2.5 rounded-xl px-3 text-[15px] text-fg hover:bg-subtle"
                >
                  <UserRound aria-hidden="true" size={17} strokeWidth={1.5} />
                  {t('nav.account')}
                </Link>
                <Link
                  to="/settings"
                  onClick={() => setMobileOpen(false)}
                  className="flex min-h-12 items-center gap-2.5 rounded-xl px-3 text-[15px] text-fg hover:bg-subtle"
                >
                  <Settings aria-hidden="true" size={17} strokeWidth={1.5} />
                  {t('nav.settings')}
                </Link>
                {isAdmin ? (
                  <Link
                    to="/admin/models"
                    onClick={() => setMobileOpen(false)}
                    className="flex min-h-12 items-center gap-2.5 rounded-xl px-3 text-[15px] text-fg hover:bg-subtle"
                  >
                    <ShieldCheck aria-hidden="true" size={17} strokeWidth={1.5} />
                    {t('nav.admin')}
                  </Link>
                ) : null}
                <button
                  type="button"
                  onClick={handleLogout}
                  className="flex min-h-12 items-center gap-2.5 rounded-xl px-3 text-left text-[15px] text-fg-secondary hover:bg-subtle"
                >
                  <LogOut aria-hidden="true" size={17} strokeWidth={1.5} />
                  {t('nav.logout')}
                </button>
              </>
            ) : (
              <>
                <div className="hairline-divider my-2" />
                <div className="grid grid-cols-2 gap-2">
                  <Link to={loginTo} onClick={() => setMobileOpen(false)} className="btn btn-secondary">
                    {t('nav.login')}
                  </Link>
                  <Link to={registerTo} onClick={() => setMobileOpen(false)} className="btn btn-primary">
                    {t('nav.register')}
                  </Link>
                </div>
              </>
            )}
          </nav>
        </div>
      ) : null}
    </header>
  );
}
