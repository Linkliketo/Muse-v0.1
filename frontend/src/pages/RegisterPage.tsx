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
import { safeRedirect } from './LoginPage';

const PASSWORD_PATTERN = /^(?=.*[A-Za-z])(?=.*\d).{8,64}$/;

export function RegisterPage() {
  const { t } = useI18n();
  const { register, isAuthenticated } = useAuth();
  const [searchParams] = useSearchParams();
  const redirect = safeRedirect(searchParams.get('redirect'));
  const hasRedirect = !!searchParams.get('redirect');

  const [nickname, setNickname] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (isAuthenticated) return <Navigate to={redirect} replace />;

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!nickname.trim()) {
      setError(t('auth.nicknameRequired'));
      return;
    }
    const trimmedEmail = email.trim();
    if (!trimmedEmail) {
      setError(t('auth.emailRequired'));
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      setError(t('auth.invalidEmail'));
      return;
    }
    if (!PASSWORD_PATTERN.test(password)) {
      setError(t('auth.passwordRule'));
      return;
    }
    if (password !== confirmPassword) {
      setError(t('auth.passwordMismatch'));
      return;
    }
    setSubmitting(true);
    try {
      await register({ email: trimmedEmail, password, nickname: nickname.trim() });
    } catch (err) {
      if (isApiError(err) && err.code === 'AUTH_EMAIL_TAKEN') {
        setError(t('auth.emailTaken'));
      } else if (isApiError(err) && err.code === 'NETWORK_ERROR') {
        setError(t('errors.network'));
      } else {
        setError(t('auth.registerFailed'));
      }
    } finally {
      setSubmitting(false);
    }
  };

  const loginHref = hasRedirect ? `/login?redirect=${encodeURIComponent(redirect)}` : '/login';

  return (
    <AuthShell title={t('auth.registerTitle')} subtitle={t('auth.registerSubtitle')}>
      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        {hasRedirect ? <Alert variant="info">{t('auth.redirectHint')}</Alert> : null}

        <div>
          <label htmlFor="register-nickname" className="field-label">
            {t('auth.nickname')}
          </label>
          <input
            id="register-nickname"
            type="text"
            autoComplete="nickname"
            value={nickname}
            onChange={(event) => setNickname(event.target.value)}
            placeholder={t('auth.nicknamePlaceholder')}
            className="field"
            disabled={submitting}
            maxLength={40}
          />
        </div>

        <div>
          <label htmlFor="register-email" className="field-label">
            {t('auth.email')}
          </label>
          <input
            id="register-email"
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
          <label htmlFor="register-password" className="field-label">
            {t('auth.password')}
          </label>
          <div className="relative">
            <input
              id="register-password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="new-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder={t('auth.passwordPlaceholder')}
              className="field pr-14"
              disabled={submitting}
              maxLength={64}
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
          <p className="field-hint">{t('auth.passwordRule')}</p>
        </div>

        <div>
          <label htmlFor="register-confirm-password" className="field-label">
            {t('auth.confirmPassword')}
          </label>
          <input
            id="register-confirm-password"
            type={showPassword ? 'text' : 'password'}
            autoComplete="new-password"
            value={confirmPassword}
            onChange={(event) => setConfirmPassword(event.target.value)}
            placeholder={t('auth.confirmPasswordPlaceholder')}
            className="field"
            disabled={submitting}
            maxLength={64}
          />
        </div>

        {error ? <Alert variant="error">{error}</Alert> : null}

        <button type="submit" className="btn btn-primary min-h-12 w-full text-[15px]" disabled={submitting}>
          {submitting ? (
            <>
              <Spinner />
              {t('auth.registering')}
            </>
          ) : (
            t('auth.register')
          )}
        </button>

        <p className="text-center text-sm text-fg-secondary">
          {t('auth.hasAccount')}{' '}
          <Link to={loginHref} className="font-medium text-fg underline underline-offset-4">
            {t('auth.goLogin')}
          </Link>
        </p>

        {USE_MOCK ? <p className="text-[11px] leading-relaxed text-fg-tertiary">{t('auth.mockRegisterHint')}</p> : null}
      </form>
    </AuthShell>
  );
}
