import { useState, type FormEvent } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { AuthShell } from '../components/layout/AuthShell';
import { Alert } from '../components/ui/Alert';
import { Spinner } from '../components/ui/Spinner';
import { useAuth } from '../lib/auth/AuthContext';
import { useI18n } from '../lib/i18n/I18nContext';
import { api, USE_MOCK } from '../lib/api/endpoints';
import { errorText } from '../lib/api/errorText';
import { EMAIL_CODE_COOLDOWN_SECONDS } from '../lib/countdown';
import { useCountdown } from '../lib/hooks/useCountdown';

const PASSWORD_PATTERN = /^(?=.*[A-Za-z])(?=.*\d).{8,64}$/;

export function ForgotPasswordPage() {
  const { t } = useI18n();
  const { isAuthenticated } = useAuth();
  const navigate = useNavigate();
  const countdown = useCountdown(EMAIL_CODE_COOLDOWN_SECONDS);
  const [email, setEmail] = useState('');
  const [code, setCode] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [requested, setRequested] = useState(false);
  const [sending, setSending] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  if (isAuthenticated) return <Navigate to="/account" replace />;

  const validateEmail = (): string | null => {
    const trimmed = email.trim();
    if (!trimmed) return t('auth.emailRequired');
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)) return t('auth.invalidEmail');
    return null;
  };

  const handleRequestCode = async () => {
    setError(null);
    setNotice(null);
    const emailError = validateEmail();
    if (emailError) {
      setError(emailError);
      return;
    }
    setSending(true);
    try {
      await api.auth.requestPasswordReset({ email: email.trim() });
      setRequested(true);
      countdown.start();
      setNotice(t('auth.resetCodeSent'));
    } catch (err) {
      setError(errorText(err, t) || t('auth.emailSendFailed'));
    } finally {
      setSending(false);
    }
  };

  const handleConfirm = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    const emailError = validateEmail();
    if (emailError) {
      setError(emailError);
      return;
    }
    if (!/^\d{4}$/.test(code)) {
      setError(t('auth.codeRequired'));
      return;
    }
    if (!PASSWORD_PATTERN.test(newPassword)) {
      setError(t('auth.passwordRule'));
      return;
    }
    if (newPassword !== confirmPassword) {
      setError(t('auth.passwordMismatch'));
      return;
    }
    setSubmitting(true);
    try {
      await api.auth.confirmPasswordReset({ email: email.trim(), code, new_password: newPassword });
      navigate('/login?reset=1', { replace: true });
    } catch (err) {
      setError(errorText(err, t) || t('auth.resetFailed'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthShell title={t('auth.resetTitle')} subtitle={t('auth.resetSubtitle')}>
      <form onSubmit={handleConfirm} className="space-y-4" noValidate>
        <div>
          <label htmlFor="forgot-email" className="field-label">
            {t('auth.email')}
          </label>
          <input
            id="forgot-email"
            type="email"
            inputMode="email"
            autoComplete="email"
            value={email}
            onChange={(event) => {
              setEmail(event.target.value);
              setError(null);
            }}
            placeholder={t('auth.emailPlaceholder')}
            className="field"
            disabled={sending || submitting}
          />
          {!requested ? (
            <div className="mt-3">
              <button
                type="button"
                onClick={() => void handleRequestCode()}
                disabled={sending || submitting || !countdown.canSend}
                className="btn btn-secondary min-h-12 w-full text-[15px]"
              >
                {sending ? (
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
          ) : null}
        </div>

        {notice ? <Alert variant="info">{notice}</Alert> : null}

        {requested ? (
          <>
            <div>
              <label htmlFor="forgot-code" className="field-label">
                {t('auth.emailCode')}
              </label>
              <div className="flex items-stretch gap-3">
                <input
                  id="forgot-code"
                  type="text"
                  inputMode="numeric"
                  pattern="[0-9]*"
                  autoComplete="one-time-code"
                  value={code}
                  onChange={(event) => setCode(event.target.value.replace(/\D/g, '').slice(0, 4))}
                  placeholder={t('auth.emailCodePlaceholder')}
                  className="field min-w-0 flex-1 text-center font-mono text-lg tracking-[0.35em] placeholder:font-sans placeholder:text-base placeholder:tracking-normal sm:text-left"
                  disabled={submitting}
                  maxLength={4}
                />
                <button
                  type="button"
                  onClick={() => void handleRequestCode()}
                  disabled={sending || submitting || !countdown.canSend}
                  className="btn btn-secondary min-h-12 shrink-0 whitespace-nowrap px-4 text-sm"
                >
                  {sending ? (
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
              <p className="field-hint">{t('auth.emailCodeHint')}</p>
              {USE_MOCK ? <p className="mt-1 text-[11px] leading-relaxed text-fg-tertiary">{t('auth.mockCodeHint')}</p> : null}
            </div>

            <div>
              <label htmlFor="forgot-new-password" className="field-label">
                {t('auth.newPassword')}
              </label>
              <input
                id="forgot-new-password"
                type="password"
                autoComplete="new-password"
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
                placeholder={t('auth.newPasswordPlaceholder')}
                className="field"
                disabled={submitting}
                maxLength={64}
              />
              <p className="field-hint">{t('auth.passwordRule')}</p>
            </div>

            <div>
              <label htmlFor="forgot-confirm-password" className="field-label">
                {t('auth.confirmNewPassword')}
              </label>
              <input
                id="forgot-confirm-password"
                type="password"
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(event) => setConfirmPassword(event.target.value)}
                placeholder={t('auth.confirmNewPasswordPlaceholder')}
                className="field"
                disabled={submitting}
                maxLength={64}
              />
            </div>
          </>
        ) : null}

        {error ? <Alert variant="error">{error}</Alert> : null}

        {requested ? (
          <button type="submit" className="btn btn-primary min-h-12 w-full text-[15px]" disabled={submitting || sending}>
            {submitting ? (
              <>
                <Spinner />
                {t('auth.resetting')}
              </>
            ) : (
              t('auth.resetPassword')
            )}
          </button>
        ) : null}

        <p className="text-center text-sm text-fg-secondary">
          <Link to="/login" className="font-medium text-fg underline underline-offset-4">
            {t('auth.backToLogin')}
          </Link>
        </p>
      </form>
    </AuthShell>
  );
}
