import { useState, type FormEvent } from 'react';
import { Link, Navigate, useSearchParams } from 'react-router-dom';
import { Eye, EyeOff } from 'lucide-react';
import { AuthShell } from '../components/layout/AuthShell';
import { Alert } from '../components/ui/Alert';
import { Spinner } from '../components/ui/Spinner';
import { HelpTip } from '../components/ui/HelpTip';
import { useAuth } from '../lib/auth/AuthContext';
import { useI18n } from '../lib/i18n/I18nContext';
import { errorText } from '../lib/api/errorText';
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
  const [notice, setNotice] = useState<string | null>(searchParams.get('reset') === '1' ? t('auth.resetSuccess') : null);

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
      setError(errorText(err, t) || t('auth.loginFailed'));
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
            <Link
              to="/forgot-password"
              className="mb-1 inline-flex min-h-8 items-center text-xs text-fg-tertiary underline-offset-2 hover:underline"
            >
              {t('auth.forgotPassword')}
            </Link>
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

        <div className="flex items-center justify-center gap-2">
          <p className="text-center text-sm text-fg-secondary">
            {t('auth.noAccount')}{' '}
            <Link to={registerHref} className="font-medium text-fg underline underline-offset-4">
              {t('auth.goRegister')}
            </Link>
          </p>
          <HelpTip label={t('common.helpLabel')} content={t('auth.loginNote')} />
        </div>

        {USE_MOCK ? (
          <div className="soft-flat rounded-2xl p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-medium text-fg-secondary">{t('auth.mockTitle')}</p>
              <span className="chip chip-outline">{t('common.mockBadge')}</span>
            </div>
            <div className="mt-2 grid gap-3">
              <div className="soft-flat flex flex-wrap items-center justify-between gap-3 rounded-xl px-4 py-3">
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
              <div className="soft-flat flex flex-wrap items-center justify-between gap-3 rounded-xl px-4 py-3">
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
