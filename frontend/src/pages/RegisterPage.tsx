import { useState, type FormEvent } from 'react';
import { Link, Navigate, useSearchParams } from 'react-router-dom';
import { Eye, EyeOff } from 'lucide-react';
import { AuthShell } from '../components/layout/AuthShell';
import { Alert } from '../components/ui/Alert';
import { Spinner } from '../components/ui/Spinner';
import { useAuth } from '../lib/auth/AuthContext';
import { useI18n } from '../lib/i18n/I18nContext';
import { errorText } from '../lib/api/errorText';
import { api, USE_MOCK } from '../lib/api/endpoints';
import { EMAIL_CODE_COOLDOWN_SECONDS } from '../lib/countdown';
import { useCountdown } from '../lib/hooks/useCountdown';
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
  const [emailCode, setEmailCode] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [sendingCode, setSendingCode] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const countdown = useCountdown(EMAIL_CODE_COOLDOWN_SECONDS);

  if (isAuthenticated) return <Navigate to={redirect} replace />;

  const handleSendCode = async () => {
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
    setSendingCode(true);
    try {
      await api.auth.sendEmailCode({ email: trimmedEmail, purpose: 'register' });
      countdown.start();
      setNotice(t('auth.codeSent'));
    } catch (err) {
      setError(errorText(err, t) || t('auth.emailSendFailed'));
    } finally {
      setSendingCode(false);
    }
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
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
    if (!/^\d{4}$/.test(emailCode)) {
      setError(t('auth.codeRequired'));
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
      await register({ email: trimmedEmail, password, nickname: nickname.trim(), email_code: emailCode });
    } catch (err) {
      setError(errorText(err, t) || t('auth.registerFailed'));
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
          <label htmlFor="register-email-code" className="field-label">
            {t('auth.emailCode')}
          </label>
          <div className="flex items-stretch gap-3">
            <input
              id="register-email-code"
              type="text"
              inputMode="numeric"
              pattern="[0-9]*"
              autoComplete="one-time-code"
              value={emailCode}
              onChange={(event) => setEmailCode(event.target.value.replace(/\D/g, '').slice(0, 4))}
              placeholder={t('auth.emailCodePlaceholder')}
              className="field min-w-0 flex-1 text-center font-mono text-lg tracking-[0.35em] placeholder:font-sans placeholder:text-base placeholder:tracking-normal sm:text-left"
              disabled={submitting}
              maxLength={4}
            />
            <button
              type="button"
              onClick={() => void handleSendCode()}
              disabled={submitting || sendingCode || !countdown.canSend}
              className="btn btn-secondary min-h-12 shrink-0 whitespace-nowrap px-4 text-sm"
            >
              {sendingCode ? (
                <>
                  <Spinner />
                  {t('auth.sendingCode')}
                </>
              ) : countdown.isRunning ? (
                t('auth.resendIn', { seconds: countdown.remaining })
              ) : (
                t('auth.sendCode')
              )}
            </button>
          </div>
          <p className="field-hint" aria-live="polite">{t('auth.emailCodeHint')}</p>
          {USE_MOCK ? <p className="mt-1 text-[11px] leading-relaxed text-fg-tertiary">{t('auth.mockCodeHint')}</p> : null}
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

        {notice ? <Alert variant="info">{notice}</Alert> : null}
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
