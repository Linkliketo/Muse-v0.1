import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, Check, Copy, Download, Plus, RefreshCw, Ticket } from 'lucide-react';
import { Alert } from '../components/ui/Alert';
import { Modal } from '../components/ui/Modal';
import { Spinner } from '../components/ui/Spinner';
import { AdminNav } from '../components/layout/AdminNav';
import { api, USE_MOCK } from '../lib/api/endpoints';
import { errorText } from '../lib/api/errorText';
import type {
  AdminPassGenerationResponse,
  PassBatch,
  PassBatchCreateRequest,
  PassCreated,
  ModelVersion,
  PassListItem,
  PassStatus,
  TicketType,
} from '../lib/api/types';
import { SERIES_LIST } from '../lib/constants/series';
import { buildPassCsv, describePassScope, downloadTextFile } from '../lib/pass';
import { useI18n } from '../lib/i18n/I18nContext';
import { cn } from '../lib/cn';
import type { TranslationKey } from '../lib/i18n/translations';

type Translate = ReturnType<typeof useI18n>['t'];

interface PassFormState {
  batchName: string;
  note: string;
  scopeType: 'restricted' | 'unrestricted';
  allowedTargets: string[];
  quantity: string;
  maxActivations: string;
  durationHours: string;
  redeemDeadline: string;
  isUnlimitedQuota: boolean;
  dailyTurns: string;
  dailyVideoSeconds: string;
  maxConcurrency: string;
  isCanaryAllowed: boolean;
}

function defaultForm(ticketType: TicketType): PassFormState {
  const isTide = ticketType === 'tide_pass';
  return {
    batchName: '',
    note: '',
    scopeType: 'restricted',
    allowedTargets: ['series:muse'],
    quantity: '10',
    maxActivations: '1',
    durationHours: '168',
    redeemDeadline: '',
    isUnlimitedQuota: isTide,
    dailyTurns: '50',
    dailyVideoSeconds: '300',
    maxConcurrency: isTide ? '3' : '1',
    isCanaryAllowed: false,
  };
}

function parseIntegerStrict(value: string): number | null {
  const trimmed = value.trim();
  if (!/^\d+$/.test(trimmed)) return null;
  const parsed = Number(trimmed);
  return Number.isSafeInteger(parsed) ? parsed : null;
}

function buildRequest(
  form: PassFormState,
  ticketType: TicketType,
  t: Translate,
): { ok: true; request: PassBatchCreateRequest } | { ok: false; error: string } {
  if (!form.batchName.trim()) return { ok: false, error: t('adminPasses.nameRequired') };
  if (form.scopeType === 'restricted' && form.allowedTargets.length === 0) {
    return { ok: false, error: t('adminPasses.scopeRequired') };
  }
  const quantity = parseIntegerStrict(form.quantity);
  if (quantity === null || quantity < 1 || quantity > 5000) {
    return { ok: false, error: t('adminPasses.quantityInvalid') };
  }
  const maxActivations = parseIntegerStrict(form.maxActivations);
  if (maxActivations === null || maxActivations < 1 || maxActivations > 100) {
    return { ok: false, error: t('adminPasses.maxActivationsInvalid') };
  }
  const durationRaw = form.durationHours.trim();
  const duration = durationRaw === '' && ticketType === 'swell_pass' ? 168 : parseIntegerStrict(durationRaw);
  if (duration === null || duration < 1 || duration > 8760) {
    return { ok: false, error: t('adminPasses.durationRequired') };
  }
  const maxConcurrency = parseIntegerStrict(form.maxConcurrency);
  if (maxConcurrency === null || maxConcurrency < 1 || maxConcurrency > 10) {
    return { ok: false, error: t('adminPasses.concurrencyInvalid') };
  }

  let redeemDeadlineAt: string | null = null;
  if (form.redeemDeadline) {
    const parsed = new Date(form.redeemDeadline);
    if (Number.isNaN(parsed.getTime()) || parsed.getTime() <= Date.now()) {
      return { ok: false, error: t('adminPasses.deadlineInvalid') };
    }
    redeemDeadlineAt = parsed.toISOString();
  }

  let quotaConfig: PassBatchCreateRequest['quota_config'] = null;
  if (!form.isUnlimitedQuota) {
    const turns = form.dailyTurns.trim() === '' ? 0 : parseIntegerStrict(form.dailyTurns);
    const seconds = form.dailyVideoSeconds.trim() === '' ? 0 : parseIntegerStrict(form.dailyVideoSeconds);
    if (turns === null || seconds === null || turns < 0 || seconds < 0 || (turns === 0 && seconds === 0)) {
      return { ok: false, error: t('adminPasses.quotaInvalid') };
    }
    quotaConfig = { daily_turns: turns, daily_video_seconds: seconds, max_concurrency: maxConcurrency };
  }

  return {
    ok: true,
    request: {
      batch_name: form.batchName.trim(),
      note: form.note.trim() ? form.note.trim() : null,
      ticket_type: ticketType,
      scope_type: form.scopeType,
      allowed_targets: form.scopeType === 'restricted' ? form.allowedTargets : [],
      quantity,
      max_activations: maxActivations,
      duration_hours: duration,
      redeem_deadline_at: redeemDeadlineAt,
      is_unlimited_quota: form.isUnlimitedQuota,
      max_concurrency: maxConcurrency,
      quota_config: quotaConfig,
      is_canary_allowed: form.isCanaryAllowed,
    },
  };
}

function statusChipClass(status: PassStatus): string {
  if (status === 'unused') return 'chip-tint-blue';
  if (status === 'partial') return 'chip-tint-yellow';
  if (status === 'used') return 'chip-reject';
  return 'chip-reject';
}

function formatDuration(hours: number, t: Translate): string {
  if (hours > 0 && hours % 24 === 0) return t('redeem.daysUnit', { count: hours / 24 });
  return t('redeem.hoursUnit', { count: hours });
}

function formatScope(item: { scope_type: 'restricted' | 'unrestricted'; allowed_targets: string[] }, t: Translate): string {
  const raw = describePassScope(item.scope_type, item.allowed_targets);
  return raw === 'unrestricted' ? t('redeem.scopeUnrestricted') : raw;
}

export function AdminPassesPage() {
  const { t, formatDate } = useI18n();
  const [passes, setPasses] = useState<PassListItem[]>([]);
  const [batches, setBatches] = useState<PassBatch[]>([]);
  const [models, setModels] = useState<ModelVersion[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filterType, setFilterType] = useState<'' | TicketType>('');
  const [filterStatus, setFilterStatus] = useState<'' | PassStatus>('');

  const [createMode, setCreateMode] = useState<TicketType | null>(null);
  const [form, setForm] = useState<PassFormState>(() => defaultForm('tide_pass'));
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [generationResult, setGenerationResult] = useState<AdminPassGenerationResponse | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const load = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setError(null);
      try {
        const [passResponse, batchList, modelList] = await Promise.all([
          api.admin.listPasses({ limit: 200 }),
          api.admin.listPassBatches(),
          api.models.list(),
        ]);
        setPasses(passResponse.items);
        setBatches(batchList);
        setModels(modelList);
      } catch (err) {
        setError(errorText(err, t));
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [t],
  );

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const batchMap = useMemo(() => new Map(batches.map((batch) => [batch.id, batch])), [batches]);
  const filteredPasses = useMemo(
    () =>
      passes.filter(
        (item) =>
          (!filterType || item.ticket_type === filterType) && (!filterStatus || item.status === filterStatus),
      ),
    [passes, filterType, filterStatus],
  );

  const openCreate = (ticketType: TicketType) => {
    setCreateMode(ticketType);
    setForm(defaultForm(ticketType));
    setFormError(null);
    setGenerationResult(null);
    setCopiedId(null);
  };

  const closeModal = () => {
    if (submitting) return;
    setCreateMode(null);
    setFormError(null);
    setGenerationResult(null);
    setCopiedId(null);
  };

  const updateForm = (patch: Partial<PassFormState>) => setForm((current) => ({ ...current, ...patch }));

  const toggleTarget = (target: string) => {
    setForm((current) => ({
      ...current,
      allowedTargets: current.allowedTargets.includes(target)
        ? current.allowedTargets.filter((item) => item !== target)
        : [...current.allowedTargets, target],
    }));
  };

  const handleSubmit = async () => {
    if (!createMode || submitting) return;
    setFormError(null);
    const built = buildRequest(form, createMode, t);
    if (!built.ok) {
      setFormError(built.error);
      return;
    }
    setSubmitting(true);
    try {
      const result = await api.admin.createPassBatch(built.request);
      setGenerationResult(result);
      void load(true);
    } catch (err) {
      setFormError(errorText(err, t));
    } finally {
      setSubmitting(false);
    }
  };

  const handleDownloadCsv = () => {
    if (!generationResult) return;
    const csv = buildPassCsv(generationResult.batch, generationResult.passes);
    downloadTextFile(`sentiluna-passes-${generationResult.batch.id.slice(0, 8)}.csv`, csv);
  };

  const handleCopyInvite = async (item: PassCreated) => {
    try {
      await navigator.clipboard.writeText(item.invite_url);
      setCopiedId(item.id);
      window.setTimeout(() => setCopiedId((current) => (current === item.id ? null : current)), 1600);
    } catch {
      /* clipboard unavailable */
    }
  };

  const modalOpen = createMode !== null;
  const modalTitle = generationResult
    ? t('adminPasses.generatedTitle')
    : createMode === 'tide_pass'
      ? t('adminPasses.formTitleTide')
      : t('adminPasses.formTitleSwell');

  return (
    <div className="mx-auto w-full max-w-6xl px-4 py-8 md:px-6 md:py-12">
      <Link to="/" className="btn btn-ghost -ml-2 min-h-11 px-3 text-sm">
        <ArrowLeft aria-hidden="true" size={16} strokeWidth={1.5} />
        {t('admin.backPortal')}
      </Link>

      <div className="mt-3 mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.16em] text-fg-tertiary">{t('admin.title')}</p>
          <h1 className="mt-1 text-[28px] font-medium leading-tight tracking-[-0.02em] text-fg md:text-[36px]">{t('adminPasses.title')}</h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-fg-secondary md:text-[15px]">{t('adminPasses.subtitle')}</p>
        </div>
        {USE_MOCK ? <span className="chip chip-outline">{t('common.mockBadge')}</span> : null}
      </div>

      <AdminNav />

      {USE_MOCK ? (
        <Alert variant="info" className="mb-5">
          {t('adminPasses.mockHint')}
        </Alert>
      ) : null}

      <div className="mb-6 flex flex-col gap-3 sm:flex-row">
        <button type="button" onClick={() => openCreate('swell_pass')} className="btn btn-secondary min-h-12 sm:w-auto">
          <Plus aria-hidden="true" size={16} strokeWidth={1.5} />
          {t('adminPasses.generateSwell')}
        </button>
        <button type="button" onClick={() => openCreate('tide_pass')} className="btn btn-primary min-h-12 sm:w-auto">
          <Ticket aria-hidden="true" size={16} strokeWidth={1.5} />
          {t('adminPasses.generateTide')}
        </button>
      </div>

      {error ? (
        <Alert
          variant="error"
          className="mb-4"
          action={
            <button type="button" onClick={() => void load()} className="btn btn-secondary btn-sm">
              <RefreshCw aria-hidden="true" size={14} strokeWidth={1.5} />
              {t('common.retry')}
            </button>
          }
        >
          {error}
        </Alert>
      ) : null}

      <section className="card-hairline rounded-[24px] p-4 md:p-5">
        <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <h2 className="text-lg font-medium text-fg">{t('adminPasses.listTitle')}</h2>
          <div className="flex flex-wrap items-center gap-3">
            <select
              aria-label={t('adminPasses.filterType')}
              className="field min-h-11 w-full min-w-[150px] py-2 text-base sm:w-auto sm:text-sm"
              value={filterType}
              onChange={(event) => setFilterType(event.target.value as '' | TicketType)}
            >
              <option value="">{t('adminPasses.filterAll')}</option>
              <option value="swell_pass">{t('adminPasses.swellBadge')}</option>
              <option value="tide_pass">{t('adminPasses.tideBadge')}</option>
            </select>
            <select
              aria-label={t('adminPasses.filterStatus')}
              className="field min-h-11 w-full min-w-[140px] py-2 text-base sm:w-auto sm:text-sm"
              value={filterStatus}
              onChange={(event) => setFilterStatus(event.target.value as '' | PassStatus)}
            >
              <option value="">{t('adminPasses.filterAll')}</option>
              {(['unused', 'partial', 'used', 'expired', 'revoked'] as PassStatus[]).map((status) => (
                <option key={status} value={status}>
                  {t(`adminPasses.status.${status}` as TranslationKey)}
                </option>
              ))}
            </select>
            {loading ? <Spinner className="text-fg-tertiary" /> : null}
          </div>
        </div>

        {!loading && filteredPasses.length === 0 ? (
          <p className="soft-flat rounded-2xl px-4 py-6 text-sm text-fg-secondary">{t('adminPasses.empty')}</p>
        ) : null}

        {filteredPasses.length > 0 ? (
          <>
            {/* Desktop table */}
            <div className="hidden overflow-x-auto p-4 md:block">
              <table className="w-full min-w-[980px] border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-hairline text-xs text-fg-tertiary">
                    <th scope="col" className="px-3 py-2.5 font-medium">{t('adminPasses.colPass')}</th>
                    <th scope="col" className="px-3 py-2.5 font-medium">{t('adminPasses.colType')}</th>
                    <th scope="col" className="px-3 py-2.5 font-medium">{t('adminPasses.colScope')}</th>
                    <th scope="col" className="px-3 py-2.5 font-medium">{t('adminPasses.colQuota')}</th>
                    <th scope="col" className="px-3 py-2.5 font-medium">{t('adminPasses.colUsage')}</th>
                    <th scope="col" className="px-3 py-2.5 font-medium">{t('adminPasses.colStatus')}</th>
                    <th scope="col" className="px-3 py-2.5 font-medium">{t('adminPasses.colCreated')}</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredPasses.map((item) => (
                    <tr key={item.id} className="border-b border-hairline align-top last:border-b-0">
                      <td className="px-3 py-3.5">
                        <p className="font-mono text-xs text-fg">{item.masked_pass}</p>
                        <p className="mt-1 text-[11px] text-fg-tertiary">
                          {batchMap.get(item.batch_id)?.batch_name ?? item.batch_id.slice(0, 8)}
                        </p>
                      </td>
                      <td className="px-3 py-3.5">
                        <span className={cn('chip', item.ticket_type === 'tide_pass' ? 'chip-tint-blue' : 'chip-tint-pink')}>
                          {item.ticket_type === 'tide_pass' ? t('adminPasses.tideBadge') : t('adminPasses.swellBadge')}
                        </span>
                      </td>
                      <td className="max-w-[180px] px-3 py-3.5 text-xs text-fg-secondary">{formatScope(item, t)}</td>
                      <td className="px-3 py-3.5 text-xs text-fg-secondary">
                        <p>{formatDuration(item.duration_hours, t)}</p>
                        <p className="mt-0.5 text-fg-tertiary">
                          {item.is_unlimited_quota
                            ? `${t('adminPasses.quotaUnlimited')} · ${t('redeem.concurrency', { count: item.max_concurrency })}`
                            : t('redeem.concurrency', { count: item.max_concurrency })}
                        </p>
                      </td>
                      <td className="px-3 py-3.5 font-mono text-xs text-fg-secondary">
                        {item.activated_count} / {item.max_activations}
                      </td>
                      <td className="px-3 py-3.5">
                        <span className={cn('chip', statusChipClass(item.status))}>
                          {t(`adminPasses.status.${item.status}` as TranslationKey)}
                        </span>
                      </td>
                      <td className="px-3 py-3.5 text-xs text-fg-tertiary">{formatDate(item.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Mobile cards */}
            <div className="grid gap-4 md:hidden">
              {filteredPasses.map((item) => (
                <article key={item.id} className="soft-flat rounded-2xl p-4">
                  <div className="flex flex-wrap items-center gap-3">
                    <span className={cn('chip', item.ticket_type === 'tide_pass' ? 'chip-tint-blue' : 'chip-tint-pink')}>
                      {item.ticket_type === 'tide_pass' ? t('adminPasses.tideBadge') : t('adminPasses.swellBadge')}
                    </span>
                    <span className={cn('chip', statusChipClass(item.status))}>
                      {t(`adminPasses.status.${item.status}` as TranslationKey)}
                    </span>
                  </div>
                  <p className="mt-2.5 font-mono text-sm text-fg">{item.masked_pass}</p>
                  <p className="mt-0.5 text-xs text-fg-tertiary">
                    {batchMap.get(item.batch_id)?.batch_name ?? item.batch_id.slice(0, 8)}
                  </p>
                  <dl className="mt-3 space-y-1.5 text-xs text-fg-secondary">
                    <div className="flex justify-between gap-3">
                      <dt className="text-fg-tertiary">{t('adminPasses.colScope')}</dt>
                      <dd className="text-right">{formatScope(item, t)}</dd>
                    </div>
                    <div className="flex justify-between gap-3">
                      <dt className="text-fg-tertiary">{t('adminPasses.colQuota')}</dt>
                      <dd className="text-right">
                        {formatDuration(item.duration_hours, t)} ·{' '}
                        {item.is_unlimited_quota
                          ? t('adminPasses.quotaUnlimited')
                          : t('redeem.concurrency', { count: item.max_concurrency })}
                      </dd>
                    </div>
                    <div className="flex justify-between gap-3">
                      <dt className="text-fg-tertiary">{t('adminPasses.colUsage')}</dt>
                      <dd className="font-mono">
                        {item.activated_count} / {item.max_activations}
                      </dd>
                    </div>
                    <div className="flex justify-between gap-3">
                      <dt className="text-fg-tertiary">{t('adminPasses.colCreated')}</dt>
                      <dd>{formatDate(item.created_at)}</dd>
                    </div>
                  </dl>
                </article>
              ))}
            </div>
          </>
        ) : null}
      </section>

      <Modal
        open={modalOpen}
        onClose={closeModal}
        title={modalTitle}
        footer={
          generationResult ? (
            <>
              <button type="button" onClick={closeModal} className="btn btn-secondary">
                {t('adminPasses.finish')}
              </button>
              <button type="button" onClick={handleDownloadCsv} className="btn btn-primary min-h-12 px-6">
                <Download aria-hidden="true" size={16} strokeWidth={1.5} />
                {t('adminPasses.downloadCsv')}
              </button>
            </>
          ) : (
            <>
              <button type="button" onClick={closeModal} className="btn btn-secondary" disabled={submitting}>
                {t('adminPasses.cancel')}
              </button>
              <button
                type="button"
                onClick={() => void handleSubmit()}
                className="btn btn-primary min-h-12 px-6"
                disabled={submitting}
              >
                {submitting ? (
                  <>
                    <Spinner />
                    {t('adminPasses.generating')}
                  </>
                ) : (
                  t('adminPasses.generate')
                )}
              </button>
            </>
          )
        }
      >
        {generationResult ? (
          <div className="space-y-4">
            <Alert variant="warning">{t('adminPasses.generatedDesc', { count: generationResult.passes.length })}</Alert>
            <dl className="soft-flat grid gap-1.5 rounded-2xl px-4 py-3 text-xs text-fg-secondary sm:grid-cols-2">
              <div className="flex justify-between gap-3">
                <dt className="text-fg-tertiary">{t('adminPasses.batchName')}</dt>
                <dd className="text-fg">{generationResult.batch.batch_name}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-fg-tertiary">{t('adminPasses.colType')}</dt>
                <dd className="text-fg">
                  {generationResult.batch.ticket_type === 'tide_pass'
                    ? t('adminPasses.tideBadge')
                    : t('adminPasses.swellBadge')}
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-fg-tertiary">{t('adminPasses.quantityShort')}</dt>
                <dd className="text-fg">{generationResult.batch.quantity}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-fg-tertiary">{t('redeem.duration')}</dt>
                <dd className="text-fg">{formatDuration(generationResult.batch.duration_hours, t)}</dd>
              </div>
            </dl>

            <ul className="-mx-4 max-h-72 space-y-3 overflow-y-auto px-4 py-4">
              {generationResult.passes.slice(0, 20).map((item) => (
                <li key={item.id} className="soft-flat rounded-2xl p-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <span className="text-[11px] text-fg-tertiary">{t('adminPasses.maskedLabel')}</span>
                    <span className="font-mono text-xs text-fg">{item.masked_pass}</span>
                  </div>
                  <div className="mt-2">
                    <span className="text-[11px] text-fg-tertiary">{t('adminPasses.plainLabel')}</span>
                    <p className="mt-0.5 break-all font-mono text-sm text-fg">{item.pass_plain}</p>
                  </div>
                  <div className="mt-2">
                    <span className="text-[11px] text-fg-tertiary">{t('adminPasses.inviteLabel')}</span>
                    <div className="mt-1 flex items-center gap-3">
                      <code className="soft-flat min-w-0 flex-1 truncate rounded-lg px-2 py-1.5 font-mono text-[11px] text-fg-secondary">
                        {item.invite_url}
                      </code>
                      <button
                        type="button"
                        onClick={() => void handleCopyInvite(item)}
                        className="btn btn-secondary btn-sm shrink-0"
                      >
                        {copiedId === item.id ? (
                          <Check aria-hidden="true" size={13} strokeWidth={1.75} />
                        ) : (
                          <Copy aria-hidden="true" size={13} strokeWidth={1.5} />
                        )}
                        {copiedId === item.id ? t('adminPasses.copied') : t('adminPasses.copy')}
                      </button>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
            {generationResult.passes.length > 20 ? (
              <p className="text-xs text-fg-tertiary">{t('adminPasses.previewMore', { count: 20 })}</p>
            ) : null}
          </div>
        ) : (
          <div className="space-y-4">
            {createMode === 'tide_pass' ? (
              <Alert variant="info">{t('adminPasses.durationTideHint')}</Alert>
            ) : null}

            <div>
              <label htmlFor="pass-batch-name" className="field-label">
                {t('adminPasses.batchName')}
              </label>
              <input
                id="pass-batch-name"
                type="text"
                value={form.batchName}
                onChange={(event) => updateForm({ batchName: event.target.value })}
                placeholder={t('adminPasses.batchNamePlaceholder')}
                className="field"
                maxLength={100}
                disabled={submitting}
              />
            </div>

            <div>
              <label htmlFor="pass-batch-note" className="field-label">
                {t('adminPasses.note')}
              </label>
              <input
                id="pass-batch-note"
                type="text"
                value={form.note}
                onChange={(event) => updateForm({ note: event.target.value })}
                className="field"
                maxLength={500}
                disabled={submitting}
              />
            </div>

            <div>
              <p className="field-label">{t('adminPasses.scopeLabel')}</p>
              <div className="grid gap-3 sm:grid-cols-2">
                <ScopeOption
                  selected={form.scopeType === 'restricted'}
                  onClick={() => updateForm({ scopeType: 'restricted' })}
                  disabled={submitting}
                >
                  {t('adminPasses.scopeRestricted')}
                </ScopeOption>
                <ScopeOption
                  selected={form.scopeType === 'unrestricted'}
                  onClick={() => updateForm({ scopeType: 'unrestricted' })}
                  disabled={submitting}
                >
                  {t('adminPasses.scopeUnrestricted')}
                </ScopeOption>
              </div>
              {form.scopeType === 'restricted' ? (
                <div className="mt-3">
                  <p className="field-label">{t('adminPasses.scopeTargetsLabel')}</p>
                  <div className="flex flex-wrap gap-3">
                    {SERIES_LIST.map((series) => {
                      const target = `series:${series.slug}`;
                      const selected = form.allowedTargets.includes(target);
                      return (
                        <button
                          key={target}
                          type="button"
                          role="checkbox"
                          aria-checked={selected}
                          onClick={() => toggleTarget(target)}
                          disabled={submitting}
                          className="soft-choice inline-flex min-h-11 items-center gap-1.5 rounded-full px-3.5 text-sm"
                        >
                          {selected ? <Check aria-hidden="true" size={13} strokeWidth={2} /> : null}
                          {series.name}
                        </button>
                      );
                    })}
                  </div>
                  {models.length > 0 ? (
                    <div className="mt-3">
                      <p className="field-label">{t('adminPasses.scopeModelTargetsLabel')}</p>
                      <div className="flex flex-wrap gap-3">
                        {models.map((model) => {
                          const target = `model:${model.model_key}`;
                          const selected = form.allowedTargets.includes(target);
                          return (
                            <button
                              key={target}
                              type="button"
                              role="checkbox"
                              aria-checked={selected}
                              onClick={() => toggleTarget(target)}
                              disabled={submitting}
                              className="soft-choice inline-flex min-h-11 items-center gap-1.5 rounded-full px-3.5 text-xs"
                            >
                              {selected ? <Check aria-hidden="true" size={13} strokeWidth={2} /> : null}
                              <span>{model.display_name_zh}</span>
                              <span className="font-mono opacity-70">{model.model_key}</span>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  ) : null}
                </div>
              ) : null}
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="pass-quantity" className="field-label">
                  {t('adminPasses.quantity')}
                </label>
                <input
                  id="pass-quantity"
                  type="number"
                  inputMode="numeric"
                  min={1}
                  max={5000}
                  value={form.quantity}
                  onChange={(event) => updateForm({ quantity: event.target.value })}
                  className="field"
                  disabled={submitting}
                />
              </div>
              <div>
                <label htmlFor="pass-max-activations" className="field-label">
                  {t('adminPasses.maxActivations')}
                </label>
                <input
                  id="pass-max-activations"
                  type="number"
                  inputMode="numeric"
                  min={1}
                  max={100}
                  value={form.maxActivations}
                  onChange={(event) => updateForm({ maxActivations: event.target.value })}
                  className="field"
                  disabled={submitting}
                />
              </div>
              <div>
                <label htmlFor="pass-duration" className="field-label">
                  {t('adminPasses.durationHours')}
                </label>
                <input
                  id="pass-duration"
                  type="number"
                  inputMode="numeric"
                  min={1}
                  max={8760}
                  value={form.durationHours}
                  onChange={(event) => updateForm({ durationHours: event.target.value })}
                  className="field"
                  disabled={submitting}
                  aria-describedby="pass-duration-hint"
                />
                {createMode === 'tide_pass' ? (
                  <p id="pass-duration-hint" className="field-hint">
                    {t('adminPasses.durationTideHint')}
                  </p>
                ) : null}
              </div>
              <div>
                <label htmlFor="pass-deadline" className="field-label">
                  {t('adminPasses.redeemDeadline')}
                </label>
                <input
                  id="pass-deadline"
                  type="datetime-local"
                  value={form.redeemDeadline}
                  onChange={(event) => updateForm({ redeemDeadline: event.target.value })}
                  className="field"
                  disabled={submitting}
                />
              </div>
            </div>

            <div className="soft-flat rounded-2xl p-4">
              <label className="flex min-h-11 cursor-pointer items-start gap-3">
                <input
                  type="checkbox"
                  checked={form.isUnlimitedQuota}
                  onChange={(event) => updateForm({ isUnlimitedQuota: event.target.checked })}
                  className="soft-checkbox mt-0.5"
                  disabled={submitting}
                />
                <span className="text-sm leading-relaxed text-fg">{t('adminPasses.unlimitedQuota')}</span>
              </label>
              {!form.isUnlimitedQuota ? (
                <div className="mt-3 grid gap-3 sm:grid-cols-2">
                  <div>
                    <label htmlFor="pass-daily-turns" className="field-label">
                      {t('adminPasses.dailyTurns')}
                    </label>
                    <input
                      id="pass-daily-turns"
                      type="number"
                      inputMode="numeric"
                      min={0}
                      value={form.dailyTurns}
                      onChange={(event) => updateForm({ dailyTurns: event.target.value })}
                      className="field"
                      disabled={submitting}
                    />
                  </div>
                  <div>
                    <label htmlFor="pass-daily-seconds" className="field-label">
                      {t('adminPasses.dailyVideoSeconds')}
                    </label>
                    <input
                      id="pass-daily-seconds"
                      type="number"
                      inputMode="numeric"
                      min={0}
                      value={form.dailyVideoSeconds}
                      onChange={(event) => updateForm({ dailyVideoSeconds: event.target.value })}
                      className="field"
                      disabled={submitting}
                    />
                  </div>
                </div>
              ) : null}
              <div className="mt-4 grid gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="pass-concurrency" className="field-label">
                    {t('adminPasses.maxConcurrency')}
                  </label>
                  <input
                    id="pass-concurrency"
                    type="number"
                    inputMode="numeric"
                    min={1}
                    max={10}
                    value={form.maxConcurrency}
                    onChange={(event) => updateForm({ maxConcurrency: event.target.value })}
                    className="field"
                    disabled={submitting}
                  />
                </div>
              </div>
              <label className="mt-3 flex min-h-11 cursor-pointer items-start gap-3">
                <input
                  type="checkbox"
                  checked={form.isCanaryAllowed}
                  onChange={(event) => updateForm({ isCanaryAllowed: event.target.checked })}
                  className="soft-checkbox mt-0.5"
                  disabled={submitting}
                />
                <span className="text-sm leading-relaxed text-fg">{t('adminPasses.canaryAllowed')}</span>
              </label>
            </div>

            {formError ? <Alert variant="error">{formError}</Alert> : null}
          </div>
        )}
      </Modal>
    </div>
  );
}

function ScopeOption({
  selected,
  onClick,
  disabled,
  children,
}: {
  selected: boolean;
  onClick: () => void;
  disabled?: boolean;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-pressed={selected}
      className="soft-choice inline-flex min-h-11 items-center justify-center rounded-2xl px-3 text-center text-xs leading-snug disabled:opacity-50"
    >
      {children}
    </button>
  );
}
