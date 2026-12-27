import type { ReactNode } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { ShieldAlert } from 'lucide-react';
import { useAuth } from '../lib/auth/AuthContext';
import { useI18n } from '../lib/i18n/I18nContext';

export function ProtectedRoute({ children, requireAdmin = false }: { children: ReactNode; requireAdmin?: boolean }) {
  const { isAuthenticated, isAdmin } = useAuth();
  const location = useLocation();
  const { t } = useI18n();

  if (!isAuthenticated) {
    const target = encodeURIComponent(`${location.pathname}${location.search}`);
    return <Navigate to={`/login?redirect=${target}`} replace />;
  }

  if (requireAdmin && !isAdmin) {
    return (
      <section className="mx-auto flex w-full max-w-2xl flex-col items-center px-4 py-20 text-center md:px-6">
        <span className="mb-5 flex h-14 w-14 items-center justify-center rounded-full border border-hairline bg-subtle text-fg-secondary">
          <ShieldAlert aria-hidden="true" size={24} strokeWidth={1.5} />
        </span>
        <h1 className="text-2xl font-semibold text-fg md:text-3xl">{t('admin.forbiddenTitle')}</h1>
        <p className="mt-3 max-w-md text-sm leading-relaxed text-fg-secondary">{t('admin.forbiddenDesc')}</p>
        <div className="mt-6 flex flex-wrap justify-center gap-2">
          <Link to="/" className="btn btn-primary">
            {t('admin.backHome')}
          </Link>
          <Link to="/account" className="btn btn-secondary">
            {t('nav.account')}
          </Link>
        </div>
      </section>
    );
  }

  return <>{children}</>;
}
