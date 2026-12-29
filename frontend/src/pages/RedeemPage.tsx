import { useCallback, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { CheckCircle2, ClipboardPaste, RefreshCw, Ticket } from 'lucide-react';
import { Alert } from '../components/ui/Alert';
import { HelpTip } from '../components/ui/HelpTip';
import { Modal } from '../components/ui/Modal';
import { Spinner } from '../components/ui/Spinner';
import { api, USE_MOCK } from '../lib/api/endpoints';
import { isApiError } from '../lib/api/errors';
import type { PassPreview, RedeemResult } from '../lib/api/types';
import { createIdempotencyKey, normalizePassCode } from '../lib/pass';
import { useI18n } from '../lib/i18n/I18nContext';
import { useAuth } from '../lib/auth/AuthContext';
import { cn } from '../lib/cn';
import type { TranslationKey } from '../lib/i18n/translations';

type Step = 'input' | 'success';

const MOCK_CODE_CHIPS: Array<{ key: TranslationKey; code: string }> = [
  { key: 'redeem.mockValidTide', code: 'SL-MUSE-7K9P-2XQ8-M4RN' },
  { key: 'redeem.mockValidSwell', code: 'SL-MUSE-SWLG-2XQ8-M4RN' },
  { key: 'redeem.mockExpired', code: 'SL-MUSE-EXPD-2XQ8-M4RN' },
  { key: 'redeem.mockUsed', code: 'SL-MUSE-USED-2XQ8-M4RN' },
  { key: 'redeem.mockRevoked', code: 'SL-MUSE-REVK-2XQ8-M4RN' },
  { key: 'redeem.mockNotFound', code: 'SL-MUSE-NOPE-2XQ8-M4RN' },
];

export function RedeemPage() {
  const { t, locale, formatDate } = useI18n();
  const { user } = useAuth();
  const [searchParams] = useSearchParams();

  const [code, setCode] = useState(() => normalizePassCode(searchParams.get('pass') ?? ''));
  const [step, setStep] = useState<Step>('input');
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [preview, setPreview] = useState<PassPreview | null>(null);
  const [result, setResult] = useState<RedeemResult | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [activating, setActivating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const idempotencyKeyRef = useRef<string | null>(null);

  const resetToInput = useCallback(() => {
    setStep('input');
    setConfirmOpen(false);
    setPreview(null);
    setResult(null);
    setError(null);
    setNotice(null);
    setActivating(false);
    idempotencyKeyRef.current = null;
  }, []);

  const handleBackEdit = useCallback(() => {
    if (activating) return;
    setConfirmOpen(false);
    setPreview(null);
    setError(null);
    idempotencyKeyRef.current = null;
  }, [activating]);

  const errorMessage = useCallback(
    (err: unknown): string => {
      if (isApiError(err)) {
        const known: Record<string, string> = {
          AUTH_REQUIRED: t('redeem.error.AUTH_REQUIRED'),
          AUTH_TOKEN_INVALID: t('redeem.error.AUTH_REQUIRED'),
          AUTH_TOKEN_EXPIRED: t('redeem.error.AUTH_REQUIRED'),
          AUTH_FORBIDDEN: t('redeem.error.AUTH_FORBIDDEN'),
          PASS_LOGIN_REQUIRED: t('redeem.error.PASS_LOGIN_REQUIRED'),
          RESOURCE_NOT_FOUND: t('redeem.error.PASS_NOT_FOUND'),
          HTTP_404: t('redeem.error.PASS_NOT_FOUND'),
          PASS_NOT_FOUND: t('redeem.error.PASS_NOT_FOUND'),
          PASS_ALREADY_REDEEMED: t('redeem.error.PASS_ALREADY_REDEEMED'),
          PASS_EXPIRED: t('redeem.error.PASS_EXPIRED'),
          PASS_EXHAUSTED: t('redeem.error.PASS_EXHAUSTED'),
          PASS_REVOKED: t('redeem.error.PASS_REVOKED'),
        };
        if (known[err.code]) return known[err.code];
        if (err.code === 'NETWORK_ERROR') return t('errors.network');
      }
      return t('redeem.error.generic');
    },
    [t],
  );

  const handlePreview = async (event?: FormEvent) => {
    event?.preventDefault();
    setError(null);
    setNotice(null);
    const normalized = normalizePassCode(code);
    if (!normalized) {
      setError(t('redeem.codeRequired'));
      return;
    }
    setCode(normalized);
    setPreviewing(true);
    idempotencyKeyRef.current = null;
    try {
      const data = await api.passes.preview(normalized);
      setPreview(data);
      setConfirmOpen(true);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setPreviewing(false);
    }
  };

  const handleActivate = async () => {
    if (!preview || activating) return;
    setError(null);
    setActivating(true);
    // One Idempotency-Key per confirmation attempt; network retries reuse the same key.
    if (!idempotencyKeyRef.current) idempotencyKeyRef.current = createIdempotencyKey();
    try {
      const data = await api.passes.redeem(normalizePassCode(code), idempotencyKeyRef.current);
      setResult(data);
      setConfirmOpen(false);
      setStep('success');
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setActivating(false);
    }
  };

  const handlePaste = async () => {
    setNotice(null);
    setError(null);
    try {
      if (!navigator.clipboard?.readText) {
        setNotice(t('redeem.pasteEmpty'));
        return;
      }
      const text = await navigator.clipboard.readText();
      const normalized = normalizePassCode(text ?? '');
      if (!normalized) {
        setNotice(t('redeem.pasteEmpty'));
        return;
      }
      setCode(normalized);
      if (step !== 'input') resetToInput();
    } catch {
      setNotice(t('redeem.pasteEmpty'));
    }
  };

  const handleMockChip = (value: string) => {
    setCode(value);
    resetToInput();
  };

  const steps: Array<{ id: string; label: string }> = [
    { id: 'input', label: t('redeem.stepCode') },
    { id: 'confirm', label: t('redeem.stepConfirm') },
    { id: 'success', label: t('redeem.stepDone') },
  ];
  const currentStepIndex = step === 'success' ? 2 : confirmOpen ? 1 : 0;
  const modalOpen = confirmOpen && !!preview && step === 'input';

  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-8 md:px-6 md:py-14">
      <div className="mb-6">
        <div className="flex flex-wrap items-center gap-3 text-fg-tertiary">
          <Ticket aria-hidden="true" size={18} strokeWidth={1.5} />
          <span className="text-xs font-medium uppercase tracking-[0.16em]">Pass</span>
          <div className="ml-auto flex flex-wrap items-center gap-3">
            {USE_MOCK ? <span className="chip chip-outline">{t('common.mockBadge')}</span> : null}
            <Link to="/apply-pass" className="btn btn-ghost btn-sm">
              {t('apply.entry')}
            </Link>
          </div>
        </div>
        <h1 className="mt-3 text-[28px] font-medium leading-tight tracking-[-0.02em] text-fg md:text-[36px]">{t('redeem.title')}</h1>
        <p className="mt-2 text-sm leading-relaxed text-fg-secondary md:text-[15px]">{t('redeem.subtitle')}</p>
        {user ? <p className="mt-2 text-xs text-fg-tertiary">{t('settings.signedInAs', { email: user.email })}</p> : null}
      </div>

      <ol className="no-scrollbar -mx-4 mb-6 flex items-center gap-3 overflow-x-auto px-4 py-4" aria-label="steps">
        {steps.map((item, index) => {
          const active = index === currentStepIndex;
          const done = index < currentStepIndex;
          return (
            <li key={item.id} className="flex shrink-0 items-center gap-3">
              <span
                className={cn(
                  'inline-flex min-h-8 items-center gap-2 rounded-full px-3 text-xs',
                  active ? 'soft-flat font-medium text-fg' : done ? 'soft-chip text-fg-secondary' : 'soft-flat text-fg-tertiary',
                )}
              >
                <span className="font-mono">{index + 1}</span>
                {item.label}
              </span>
              {index < steps.length - 1 ? <span aria-hidden="true" className="h-px w-4 bg-hairline md:w-8" /> : null}
            </li>
          );
        })}
      </ol>

      {!modalOpen && error ? <Alert variant="error" className="mb-4">{error}</Alert> : null}
      {notice ? <Alert variant="info" className="mb-4">{notice}</Alert> : null}

      {step === 'input' ? (
        <section className="card-hairline animate-fade-up rounded-[24px] p-5 md:p-7">
          <form onSubmit={handlePreview} className="space-y-4" noValidate>
            <div>
              <label htmlFor="pass-code" className="field-label">
                {t('redeem.codeLabel')}
              </label>
              <div className="flex flex-col gap-3 sm:flex-row">
                <input
                  id="pass-code"
                  type="text"
                  value={code}
                  onChange={(event) => setCode(normalizePassCode(event.target.value))}
                  placeholder={t('redeem.codePlaceholder')}
                  className="field flex-1 font-mono uppercase tracking-wide"
                  autoCapitalize="characters"
                  autoComplete="off"
                  spellCheck={false}
                  inputMode="text"
                  disabled={previewing}
                  aria-describedby="pass-code-hint"
                />
                <button
                  type="button"
                  onClick={() => void handlePaste()}
                  className="btn btn-secondary shrink-0"
                  aria-label={t('redeem.pasteButtonAria')}
                >
                  <ClipboardPaste aria-hidden="true" size={17} strokeWidth={1.5} />
                  {t('redeem.paste')}
                </button>
              </div>
              <p id="pass-code-hint" className="field-hint">
                {t('redeem.previewNote')}
              </p>
            </div>

            <button type="submit" className="btn btn-primary min-h-12 w-full text-[15px]" disabled={previewing}>
              {previewing ? (
                <>
                  <Spinner />
                  {t('redeem.previewing')}
                </>
              ) : (
                t('redeem.preview')
              )}
            </button>
          </form>

          {USE_MOCK ? (
            <div className="soft-flat mt-6 rounded-2xl p-4">
              <p className="text-xs font-medium text-fg-secondary">{t('redeem.mockHint')}</p>
              <div className="mt-2.5 flex flex-wrap gap-3">
                {MOCK_CODE_CHIPS.map((item) => (
                  <button
                    key={item.code}
                    type="button"
                    onClick={() => handleMockChip(item.code)}
                    className="soft-choice inline-flex min-h-11 flex-col items-start justify-center rounded-xl px-3 py-1.5 text-left"
                    title={item.code}
                  >
                    <span className="text-[11px] font-medium text-fg">{t(item.key)}</span>
                    <span className="font-mono text-[11px] text-fg-tertiary">{item.code}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : null}
        </section>
      ) : null}

      {step === 'success' && result ? (
        <section className="glass-card animate-fade-up rounded-[24px] p-6 text-center md:p-8">
          <span className="soft-flat mx-auto flex h-14 w-14 items-center justify-center rounded-full text-fg">
            <CheckCircle2 aria-hidden="true" size={26} strokeWidth={1.5} />
          </span>
          <h2 className="mt-4 text-2xl font-medium text-fg">{t('redeem.successTitle')}</h2>
          <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-fg-secondary">{t('redeem.successDesc')}</p>
          <div className="soft-flat mx-auto mt-5 inline-flex flex-wrap items-center justify-center gap-3 rounded-full px-4 py-3 text-sm">
            <span className={`chip ${result.entitlement.ticket_type === 'tide_pass' ? 'chip-tint-blue' : 'chip-tint-pink'}`}>
              {result.entitlement.ticket_type === 'tide_pass' ? t('redeem.passTypeTide') : t('redeem.passTypeSwell')}
            </span>
            <span className="text-fg-secondary">{t('redeem.expiresAt', { date: formatDate(result.entitlement.expires_at) })}</span>
          </div>
          <div className="mt-6 flex flex-col justify-center gap-3 sm:flex-row">
            <Link to="/account" className="btn btn-primary min-h-12 px-6 text-[15px]">
              {t('redeem.goAccount')}
            </Link>
            <Link to="/studio/muse" className="btn btn-secondary min-h-12 px-5 text-[15px]">
              {t('redeem.goStudio')}
            </Link>
            <button type="button" onClick={resetToInput} className="btn btn-ghost min-h-12">
              <RefreshCw aria-hidden="true" size={15} strokeWidth={1.5} />
              {t('redeem.redeemAnother')}
            </button>
          </div>
        </section>
      ) : null}

      <Modal
        open={modalOpen}
        onClose={handleBackEdit}
        title={t('redeem.previewTitle')}
        description={t('redeem.previewDesc')}
        footer={
          <>
            <button type="button" onClick={handleBackEdit} className="btn btn-secondary" disabled={activating}>
              {t('redeem.backEdit')}
            </button>
            <button
              type="button"
              onClick={() => void handleActivate()}
              className="btn btn-primary min-h-12 px-6 text-[15px]"
              disabled={activating}
            >
              {activating ? (
                <>
                  <Spinner />
                  {t('redeem.activating')}
                </>
              ) : (
                t('redeem.confirmActivate')
              )}
            </button>
          </>
        }
      >
        {preview ? (
          <>
            {error ? <Alert variant="error" className="mb-4">{error}</Alert> : null}
            <dl className="soft-flat divide-y divide-[var(--border-hairline)] rounded-2xl px-4">
              <InfoRow label={t('redeem.codeLabel')}>
                <span className="font-mono text-sm">{normalizePassCode(code)}</span>
              </InfoRow>
              <InfoRow label={t('redeem.ticketType')}>
                <span className={`chip ${preview.ticket_type === 'tide_pass' ? 'chip-tint-blue' : 'chip-tint-pink'}`}>
                  {preview.ticket_type === 'tide_pass' ? t('redeem.passTypeTide') : t('redeem.passTypeSwell')}
                </span>
              </InfoRow>
              <InfoRow label={t('redeem.scope')}>{describeScope(preview, locale, t)}</InfoRow>
              <InfoRow label={t('redeem.duration')}>{formatDuration(preview.duration_hours, t)}</InfoRow>
              <InfoRow label={t('redeem.quota')}>{describeQuota(preview, t)}</InfoRow>
            </dl>
            <div className="mt-3 flex items-center gap-2">
              <HelpTip label={t('redeem.idempotentHelpLabel')} content={t('redeem.idempotentNote')} />
            </div>
          </>
        ) : null}
      </Modal>
    </div>
  );
}

function InfoRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1 py-3.5 sm:flex-row sm:items-center sm:justify-between sm:gap-6">
      <dt className="text-xs font-medium text-fg-tertiary">{label}</dt>
      <dd className="text-sm text-fg sm:text-right">{children}</dd>
    </div>
  );
}

type Translate = ReturnType<typeof useI18n>['t'];

function formatDuration(hours: number, t: Translate): string {
  if (hours > 0 && hours % 24 === 0) return t('redeem.daysUnit', { count: hours / 24 });
  return t('redeem.hoursUnit', { count: hours });
}

function describeScope(preview: PassPreview, locale: 'zh-CN' | 'en-US', t: Translate): string {
  if (preview.scope_type === 'unrestricted' || preview.applicable_models.length === 0) {
    return t('redeem.scopeUnrestricted');
  }
  const items = preview.applicable_models.map((model) => (locale === 'zh-CN' ? model.name_zh : model.name_en));
  return [...new Set(items)].join(' · ');
}

function describeQuota(preview: PassPreview, t: Translate): string {
  if (preview.is_unlimited_quota) {
    return `${t('redeem.unlimited')} · ${t('redeem.concurrency', { count: preview.max_concurrency })}`;
  }
  const parts: string[] = [];
  if (typeof preview.quota_config?.daily_turns === 'number') {
    parts.push(t('redeem.turnsPerDay', { count: preview.quota_config.daily_turns }));
  }
  if (typeof preview.quota_config?.daily_video_seconds === 'number') {
    parts.push(t('redeem.secondsPerDay', { count: preview.quota_config.daily_video_seconds }));
  }
  if (parts.length === 0) parts.push(t('redeem.unlimited'));
  parts.push(t('redeem.concurrency', { count: preview.max_concurrency }));
  return parts.join(' · ');
}
