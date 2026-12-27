import { useState, type FormEvent } from 'react';
import { Link, Navigate, useSearchParams } from 'react-router-dom';
import { Eye, EyeOff } from 'lucide-react';
import { AuthShell } from '../components/layout/AuthShell';
import { Alert } from '../components/ui/Alert';
import { Spinner } from '../components/ui/Spinner';
import { useAuth } from '../lib/auth/AuthContext';
import { useI18n } from '../lib/i18n/I18nContext';
import { isApiError } from '../lib/api/errors';
import { USE_MOCK } from '../lib/api/endpoints';
import { MOCK_ADMIN_USER, MOCK_DEMO_USER } from '../lib/mock/data';

export function safeRedirect(raw: string | null): string {
  if (!raw) return '/account';
  if (!raw.startsWith('/') || raw.startsWith('//')) return '/account';
  if (raw.startsWith('/login') || raw.startsWith('/register')) return '/account';
  return raw;
}

export function LoginPage() {
  const { t } = useI18n();
  const { login, isAuthenticated } = useAuth();
  const [searchParams] = useSearchParams();
  const redirect = safeRedirect(searchParams.get('redirect'));
  const hasRedirect = !!searchParams.get('redirect');

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  if (isAuthenticated) return <Navigate to={redirect} replace />;

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    const trimmedEmail = email.trim();
    if (!trimmedEmail) {
      setError(t('auth.emailRequired'));
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      setError(t('auth.invalidEmail'));
      return;
    }
    if (!password) {
      setError(t('auth.passwordRequired'));
      return;
    }
    setSubmitting(true);
    try {
      await login({ email: trimmedEmail, password });
    } catch (err) {
      if (isApiError(err) && (err.code === 'AUTH_INVALID_CREDENTIALS' || err.code === 'AUTH_REQUIRED' || err.code === 'AUTH_TOKEN_INVALID' || err.code === 'AUTH_TOKEN_EXPIRED')) {
        setError(t('auth.invalidCredentials'));
      } else if (isApiError(err) && err.code === 'NETWORK_ERROR') {
        setError(t('errors.network'));
      } else {
        setError(t('auth.loginFailed'));
      }
    } finally {
      setSubmitting(false);
    }
  };

  const fillDemo = (kind: 'user' | 'admin') => {
    const account = kind === 'admin' ? MOCK_ADMIN_USER : MOCK_DEMO_USER;
    setEmail(account.email);
    setPassword(account.password);
    setError(null);
  };

  const registerHref = hasRedirect ? `/register?redirect=${encodeURIComponent(redirect)}` : '/register';

  return (
    <AuthShell title={t('auth.loginTitle')} subtitle={t('auth.loginSubtitle')}>
      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        {hasRedirect ? <Alert variant="info">{t('auth.redirectHint')}</Alert> : null}

        <div>
          <label htmlFor="login-email" className="field-label">
            {t('auth.email')}
          </label>
          <input
            id="login-email"
            type="email"
            inputMode="email"
            autoComplete="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder={t('auth.emailPlaceholder')}
            className="field"
            disabled={submitting}
          />
        </div>

        <div>
          <div className="flex items-center justify-between gap-2">
            <label htmlFor="login-password" className="field-label">
              {t('auth.password')}
            </label>
            <button
              type="button"
              onClick={() => setNotice(t('auth.forgotUnavailable'))}
              className="mb-1 text-xs text-fg-tertiary underline-offset-2 hover:underline"
            >
              {t('auth.forgotPassword')}
            </button>
          </div>
          <div className="relative">
            <input
              id="login-password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder={t('auth.passwordPlaceholder')}
              className="field pr-14"
              disabled={submitting}
            />
            <button
              type="button"
              onClick={() => setShowPassword((value) => !value)}
              aria-label={showPassword ? t('auth.hidePassword') : t('auth.showPassword')}
              className="btn btn-ghost btn-icon absolute right-1 top-1/2 -translate-y-1/2"
            >
              {showPassword ? (
                <EyeOff aria-hidden="true" size={18} strokeWidth={1.5} />
              ) : (
                <Eye aria-hidden="true" size={18} strokeWidth={1.5} />
              )}
            </button>
          </div>
        </div>

        {error ? <Alert variant="error">{error}</Alert> : null}
        {notice ? <Alert variant="info">{notice}</Alert> : null}

        <button type="submit" className="btn btn-primary min-h-12 w-full text-[15px]" disabled={submitting}>
          {submitting ? (
            <>
              <Spinner />
              {t('auth.loggingIn')}
            </>
          ) : (
            t('auth.login')
          )}
        </button>

        <p className="text-xs leading-relaxed text-fg-tertiary">{t('auth.loginNote')}</p>

        <p className="text-center text-sm text-fg-secondary">
          {t('auth.noAccount')}{' '}
          <Link to={registerHref} className="font-medium text-fg underline underline-offset-4">
            {t('auth.goRegister')}
          </Link>
        </p>

        {USE_MOCK ? (
          <div className="rounded-2xl border border-hairline bg-subtle p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-medium text-fg-secondary">{t('auth.mockTitle')}</p>
              <span className="chip chip-lavender">{t('common.mockBadge')}</span>
            </div>
            <div className="mt-2 grid gap-2">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[color-mix(in_srgb,var(--bg-surface-solid)_70%,transparent)] px-3 py-2">
                <div className="min-w-0">
                  <p className="text-xs font-medium text-fg">{t('auth.mockUserLabel')}</p>
                  <p className="truncate font-mono text-[11px] text-fg-tertiary">
                    {MOCK_DEMO_USER.email} · {MOCK_DEMO_USER.password}
                  </p>
                </div>
                <button type="button" onClick={() => fillDemo('user')} className="btn btn-secondary btn-sm">
                  {t('auth.fillDemo')}
                </button>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[color-mix(in_srgb,var(--bg-surface-solid)_70%,transparent)] px-3 py-2">
                <div className="min-w-0">
                  <p className="text-xs font-medium text-fg">{t('auth.mockAdminLabel')}</p>
                  <p className="truncate font-mono text-[11px] text-fg-tertiary">
                    {MOCK_ADMIN_USER.email} · {MOCK_ADMIN_USER.password}
                  </p>
                </div>
                <button type="button" onClick={() => fillDemo('admin')} className="btn btn-secondary btn-sm">
                  {t('auth.fillDemo')}
                </button>
              </div>
            </div>
            <p className="mt-2 text-[11px] leading-relaxed text-fg-tertiary">{t('auth.demoHint')}</p>
          </div>
        ) : null}
      </form>
    </AuthShell>
  );
}
