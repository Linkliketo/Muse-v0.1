import { useCallback, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { CheckCircle2, ClipboardPaste, RefreshCw, Ticket } from 'lucide-react';
import { Alert } from '../components/ui/Alert';
import { Spinner } from '../components/ui/Spinner';
import { api, USE_MOCK } from '../lib/api/endpoints';
import { isApiError } from '../lib/api/errors';
import type { PassPreview, PassRedeemResult } from '../lib/api/types';
import { SERIES, isSeriesSlug } from '../lib/constants/series';
import { useI18n } from '../lib/i18n/I18nContext';
import { useAuth } from '../lib/auth/AuthContext';
import { cn } from '../lib/cn';
import type { TranslationKey } from '../lib/i18n/translations';

type Step = 'input' | 'confirm' | 'success';

const MOCK_CODE_CHIPS: Array<{ key: TranslationKey; code: string }> = [
  { key: 'redeem.mockValidTide', code: 'SL-MUSE-7K9P-2XQ8-M4RN' },
  { key: 'redeem.mockValidSwell', code: 'SL-MUSE-SWLG-2XQ8-M4RN' },
  { key: 'redeem.mockExpired', code: 'SL-MUSE-EXPD-2XQ8-M4RN' },
  { key: 'redeem.mockUsed', code: 'SL-MUSE-USED-2XQ8-M4RN' },
  { key: 'redeem.mockRevoked', code: 'SL-MUSE-REVK-2XQ8-M4RN' },
  { key: 'redeem.mockNotFound', code: 'SL-MUSE-NOPE-2XQ8-M4RN' },
];

function normalizeCode(raw: string): string {
  const cleaned = raw.toUpperCase().replace(/[^A-Z0-9-]/g, '');
  if (!cleaned.includes('-')) {
    const compact = cleaned.replace(/[^A-Z0-9]/g, '');
    if (compact.length === 18 && compact.startsWith('SLMUSE')) {
      return `SL-MUSE-${compact.slice(6, 10)}-${compact.slice(10, 14)}-${compact.slice(14, 18)}`;
    }
  }
  return cleaned;
}

function generateIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  return `idem-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

export function RedeemPage() {
  const { t, formatDate } = useI18n();
  const { user } = useAuth();
  const [searchParams] = useSearchParams();

  const [code, setCode] = useState(() => normalizeCode(searchParams.get('pass') ?? ''));
  const [step, setStep] = useState<Step>('input');
  const [preview, setPreview] = useState<PassPreview | null>(null);
  const [result, setResult] = useState<PassRedeemResult | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [activating, setActivating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const idempotencyKeyRef = useRef<string | null>(null);

  const resetToInput = useCallback(() => {
    setStep('input');
    setPreview(null);
    setResult(null);
    setError(null);
    setNotice(null);
    setActivating(false);
    idempotencyKeyRef.current = null;
  }, []);

  const errorMessage = useCallback(
    (err: unknown): string => {
      if (isApiError(err)) {
        const known: Record<string, string> = {
          AUTH_REQUIRED: t('redeem.error.AUTH_REQUIRED'),
          AUTH_TOKEN_INVALID: t('redeem.error.AUTH_REQUIRED'),
          AUTH_TOKEN_EXPIRED: t('redeem.error.AUTH_REQUIRED'),
          AUTH_FORBIDDEN: t('redeem.error.AUTH_FORBIDDEN'),
          RESOURCE_NOT_FOUND: t('redeem.error.pendingContract'),
          HTTP_404: t('redeem.error.pendingContract'),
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
    const normalized = normalizeCode(code);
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
      setStep('confirm');
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setPreviewing(false);
    }
  };

  const handleActivate = async () => {
    if (!preview) return;
    setError(null);
    setActivating(true);
    if (!idempotencyKeyRef.current) idempotencyKeyRef.current = generateIdempotencyKey();
    try {
      const data = await api.passes.redeem(normalizeCode(code), idempotencyKeyRef.current);
      setResult(data);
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
      const normalized = normalizeCode(text ?? '');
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

  const steps: Array<{ id: Step; label: string }> = [
    { id: 'input', label: t('redeem.stepCode') },
    { id: 'confirm', label: t('redeem.stepConfirm') },
    { id: 'success', label: t('redeem.stepDone') },
  ];
  const currentStepIndex = step === 'input' ? 0 : step === 'confirm' ? 1 : 2;

  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-8 md:px-6 md:py-14">
      <div className="mb-6">
        <div className="flex items-center gap-2 text-fg-tertiary">
          <Ticket aria-hidden="true" size={18} strokeWidth={1.5} />
          <span className="text-xs font-medium uppercase tracking-[0.16em]">Pass</span>
          {USE_MOCK ? <span className="chip chip-lavender ml-auto">{t('common.mockBadge')}</span> : null}
        </div>
        <h1 className="mt-3 text-[28px] font-medium leading-tight tracking-[-0.02em] text-fg md:text-[36px]">{t('redeem.title')}</h1>
        <p className="mt-2 text-sm leading-relaxed text-fg-secondary md:text-[15px]">{t('redeem.subtitle')}</p>
        {user ? <p className="mt-2 text-xs text-fg-tertiary">{t('settings.signedInAs', { email: user.email })}</p> : null}
      </div>

      <ol className="mb-6 flex items-center gap-1.5 overflow-x-auto no-scrollbar md:gap-3" aria-label="steps">
        {steps.map((item, index) => {
          const active = index === currentStepIndex;
          const done = index < currentStepIndex;
          return (
            <li key={item.id} className="flex shrink-0 items-center gap-1.5 md:gap-3">
              <span
                className={cn(
                  'inline-flex min-h-8 items-center gap-2 rounded-full border px-3 text-xs',
                  active
                    ? 'border-transparent bg-ink text-ink-fg'
                    : done
                      ? 'border-transparent bg-subtle text-fg'
                      : 'border-hairline text-fg-tertiary',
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

      {error ? <Alert variant="error" className="mb-4">{error}</Alert> : null}
      {notice ? <Alert variant="info" className="mb-4">{notice}</Alert> : null}

      {step === 'input' ? (
        <section className="card-hairline animate-fade-up rounded-[24px] p-5 md:p-7">
          <form onSubmit={handlePreview} className="space-y-4" noValidate>
            <div>
              <label htmlFor="pass-code" className="field-label">
                {t('redeem.codeLabel')}
              </label>
              <div className="flex flex-col gap-2 sm:flex-row">
                <input
                  id="pass-code"
                  type="text"
                  value={code}
                  onChange={(event) => setCode(normalizeCode(event.target.value))}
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
            <div className="mt-6 rounded-2xl border border-hairline bg-subtle p-3.5">
              <p className="text-xs font-medium text-fg-secondary">{t('redeem.mockHint')}</p>
              <div className="mt-2.5 flex flex-wrap gap-2">
                {MOCK_CODE_CHIPS.map((item) => (
                  <button
                    key={item.code}
                    type="button"
                    onClick={() => handleMockChip(item.code)}
                    className="inline-flex min-h-11 flex-col items-start justify-center rounded-xl border border-hairline bg-[color-mix(in_srgb,var(--bg-surface-solid)_72%,transparent)] px-3 py-1.5 text-left transition-colors hover:border-[var(--btn-secondary-border)]"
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

      {step === 'confirm' && preview ? (
        <section className="card-hairline animate-fade-up rounded-[24px] p-5 md:p-7">
          <h2 className="text-xl font-medium text-fg">{t('redeem.previewTitle')}</h2>
          <p className="mt-1.5 text-sm leading-relaxed text-fg-secondary">{t('redeem.previewDesc')}</p>

          <dl className="mt-5 divide-y divide-[var(--border-hairline)] rounded-2xl border border-hairline px-4">
            <InfoRow label={t('redeem.codeLabel')}>
              <span className="font-mono text-sm">{normalizeCode(code)}</span>
            </InfoRow>
            <InfoRow label={t('redeem.ticketType')}>
              <span className="chip chip-rose">
                {preview.ticket_type === 'tide_pass' ? t('redeem.passTypeTide') : t('redeem.passTypeSwell')}
              </span>
            </InfoRow>
            <InfoRow label={t('redeem.scope')}>{describeScope(preview, t)}</InfoRow>
            <InfoRow label={t('redeem.duration')}>{formatDuration(preview.duration_hours, t)}</InfoRow>
            <InfoRow label={t('redeem.quota')}>{describeQuota(preview, t)}</InfoRow>
          </dl>

          <p className="mt-3 text-xs leading-relaxed text-fg-tertiary">{t('redeem.idempotentNote')}</p>

          <div className="mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <button type="button" onClick={resetToInput} className="btn btn-secondary" disabled={activating}>
              {t('redeem.backEdit')}
            </button>
            <button type="button" onClick={() => void handleActivate()} className="btn btn-primary min-h-12 px-6 text-[15px]" disabled={activating}>
              {activating ? (
                <>
                  <Spinner />
                  {t('redeem.activating')}
                </>
              ) : (
                t('redeem.confirmActivate')
              )}
            </button>
          </div>
        </section>
      ) : null}

      {step === 'success' && result ? (
        <section className="glass-card animate-fade-up rounded-[24px] p-6 text-center md:p-8">
          <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-[color-mix(in_srgb,#3fae87_14%,transparent)] text-[#1f7a5c] dark:text-[#7cd9b6]">
            <CheckCircle2 aria-hidden="true" size={26} strokeWidth={1.5} />
          </span>
          <h2 className="mt-4 text-2xl font-medium text-fg">{t('redeem.successTitle')}</h2>
          <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-fg-secondary">{t('redeem.successDesc')}</p>
          <div className="mx-auto mt-5 inline-flex flex-wrap items-center justify-center gap-2 rounded-full border border-hairline bg-subtle px-4 py-2 text-sm">
            <span className="chip chip-rose">
              {result.ticket_type === 'tide_pass' ? t('redeem.passTypeTide') : t('redeem.passTypeSwell')}
            </span>
            <span className="text-fg-secondary">{t('redeem.expiresAt', { date: formatDate(result.expires_at) })}</span>
          </div>
          <div className="mt-6 flex flex-col justify-center gap-2 sm:flex-row">
            <Link to="/account" className="btn btn-primary min-h-12 px-6 text-[15px]">
              {t('redeem.goAccount')}
            </Link>
            <Link to="/muse" className="btn btn-secondary min-h-12 px-5 text-[15px]">
              {t('redeem.goStudio')}
            </Link>
            <button type="button" onClick={resetToInput} className="btn btn-ghost min-h-12">
              <RefreshCw aria-hidden="true" size={15} strokeWidth={1.5} />
              {t('redeem.redeemAnother')}
            </button>
          </div>
        </section>
      ) : null}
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

function describeScope(preview: PassPreview, t: Translate): string {
  if (preview.scope_type === 'unrestricted' || preview.allowed_targets.length === 0) {
    return t('redeem.scopeUnrestricted');
  }
  const items = preview.allowed_targets.map((target) => {
    if (target.startsWith('series:')) {
      const slug = target.slice('series:'.length);
      const name = isSeriesSlug(slug) ? SERIES[slug].name : slug;
      return t('redeem.scopeTargetSeries', { series: name });
    }
    if (target.startsWith('model:')) {
      return t('redeem.scopeTargetModel', { model: target.slice('model:'.length) });
    }
    return target;
  });
  return items.join(' · ');
}

function describeQuota(preview: PassPreview, t: Translate): string {
  if (preview.is_unlimited_quota) {
    return `${t('redeem.unlimited')} · ${t('redeem.concurrency', { count: preview.max_concurrency })}`;
  }
  const parts: string[] = [];
  if (typeof preview.quota_config.daily_turns === 'number') {
    parts.push(t('redeem.turnsPerDay', { count: preview.quota_config.daily_turns }));
  }
  if (typeof preview.quota_config.daily_video_seconds === 'number') {
    parts.push(t('redeem.secondsPerDay', { count: preview.quota_config.daily_video_seconds }));
  }
  if (parts.length === 0) parts.push(t('redeem.unlimited'));
  parts.push(t('redeem.concurrency', { count: preview.max_concurrency }));
  return parts.join(' · ');
}
