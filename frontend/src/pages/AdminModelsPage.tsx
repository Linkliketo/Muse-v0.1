import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, RefreshCw } from 'lucide-react';
import { Alert } from '../components/ui/Alert';
import { Modal } from '../components/ui/Modal';
import { Spinner } from '../components/ui/Spinner';
import { AccessChip, StatusChip } from '../components/ModelBadges';
import { AdminNav } from '../components/layout/AdminNav';
import { api, USE_MOCK } from '../lib/api/endpoints';
import { errorText } from '../lib/api/errorText';
import type { AdminModel, AdminModelPatch } from '../lib/api/types';
import {
  MODEL_STATUSES,
  SERIES,
  isSeriesSlug,
  type AccessType,
  type ModelStatus,
} from '../lib/constants/series';
import { localizedModelName } from '../lib/models';
import { useI18n } from '../lib/i18n/I18nContext';
import { cn } from '../lib/cn';

type PendingChange =
  | { kind: 'access'; model: AdminModel; next: AccessType; guestAllowed: boolean }
  | { kind: 'status'; model: AdminModel; next: ModelStatus }
  | null;

export function AdminModelsPage() {
  const { t, locale } = useI18n();
  const [models, setModels] = useState<AdminModel[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingChange>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setModels(await api.admin.listModels());
    } catch {
      setError(t('admin.loadError'));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const stats = useMemo(
    () => ({
      total: models.length,
      online: models.filter((item) => item.status === 'trial' || item.status === 'released' || item.status === 'canary').length,
      free: models.filter((item) => item.access_type === 'free').length,
    }),
    [models],
  );

  const applyPatch = async (model: AdminModel, patch: AdminModelPatch, noticeText: string) => {
    setBusyId(model.id);
    setError(null);
    setNotice(null);
    try {
      const updated = await api.admin.patchModel(model.id, { ...patch, reason: patch.reason ?? 'admin models console' });
      try {
        setModels(await api.admin.listModels());
      } catch {
        setModels((current) => current.map((item) => (item.id === updated.id ? updated : item)));
      }
      setNotice(noticeText);
      setPending(null);
    } catch (err) {
      setError(errorText(err, t));
    } finally {
      setBusyId(null);
    }
  };

  const requestAccessChange = (model: AdminModel, next: AccessType) => {
    if (next === model.access_type) return;
    setPending({
      kind: 'access',
      model,
      next,
      guestAllowed: next === 'free' ? (model.is_guest_allowed ?? true) : false,
    });
  };

  const requestStatusChange = (model: AdminModel, next: ModelStatus) => {
    if (next === model.status) return;
    setPending({ kind: 'status', model, next });
  };

  const toggleGuest = (model: AdminModel) => {
    const next = !(model.is_guest_allowed ?? false);
    void applyPatch(model, { is_guest_allowed: next }, t('admin.updatedGuest'));
  };

  const toggleDownload = (model: AdminModel) => {
    void applyPatch(model, { is_download_allowed: !model.is_download_allowed }, t('admin.updatedDownload'));
  };

  const confirmPending = () => {
    if (!pending) return;
    if (pending.kind === 'access') {
      const accessLabel = pending.next === 'free' ? t('admin.accessFree') : t('admin.accessPass');
      const patch: AdminModelPatch =
        pending.next === 'free'
          ? { access_type: 'free', is_guest_allowed: pending.guestAllowed }
          : { access_type: 'pass_required' };
      void applyPatch(
        pending.model,
        patch,
        t('admin.accessUpdatedDetail', {
          name: localizedModelName(pending.model, locale),
          access: accessLabel,
        }),
      );
    } else {
      void applyPatch(
        pending.model,
        { status: pending.next },
        t('admin.statusUpdatedDetail', {
          name: localizedModelName(pending.model, locale),
          status: t(`modelStatus.${pending.next}`),
        }),
      );
    }
  };

  const pendingBusy = !!pending && busyId === pending.model.id;

  return (
    <div className="mx-auto w-full max-w-6xl px-4 py-8 md:px-6 md:py-12">
      <Link to="/" className="btn btn-ghost -ml-2 min-h-11 px-3 text-sm">
        <ArrowLeft aria-hidden="true" size={16} strokeWidth={1.5} />
        {t('admin.backPortal')}
      </Link>

      <div className="mt-3 mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.16em] text-fg-tertiary">{t('admin.title')}</p>
          <h1 className="mt-1 text-[28px] font-medium leading-tight tracking-[-0.02em] text-fg md:text-[36px]">{t('admin.navModels')}</h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-fg-secondary md:text-[15px]">{t('admin.subtitle')}</p>
        </div>
        {USE_MOCK ? <span className="chip chip-outline">{t('common.mockBadge')}</span> : null}
      </div>

      <AdminNav />

      {USE_MOCK ? (
        <Alert variant="info" className="mb-5">
          {t('admin.mockHint')}
        </Alert>
      ) : null}

      <div className="mb-6 grid grid-cols-3 gap-3">
        <StatCard label={t('admin.statsTotal')} value={stats.total} />
        <StatCard label={t('admin.statsOnline')} value={stats.online} />
        <StatCard label={t('admin.statsFree')} value={stats.free} />
      </div>

      {notice ? (
        <Alert variant="success" className="mb-4">
          {notice}
        </Alert>
      ) : null}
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

      {loading ? (
        <div className="flex items-center justify-center py-16 text-fg-tertiary">
          <Spinner size={22} />
          <span className="ml-2 text-sm">{t('common.loading')}</span>
        </div>
      ) : models.length === 0 ? (
        <div className="card-hairline rounded-[20px] p-6 text-sm text-fg-secondary">{t('admin.noModels')}</div>
      ) : (
        <>
          {/* Desktop table */}
          <div className="card-hairline hidden overflow-hidden rounded-[20px] md:block">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[1010px] border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-hairline text-xs text-fg-tertiary">
                    <th scope="col" className="px-5 py-3 font-medium">{t('admin.tableModel')}</th>
                    <th scope="col" className="px-5 py-3 font-medium">{t('admin.tableSeries')}</th>
                    <th scope="col" className="px-5 py-3 font-medium">{t('admin.tableAccess')}</th>
                    <th scope="col" className="px-5 py-3 font-medium">{t('admin.tableGuest')}</th>
                    <th scope="col" className="px-5 py-3 font-medium">{t('admin.tableDownload')}</th>
                    <th scope="col" className="px-5 py-3 font-medium">{t('admin.tableStatus')}</th>
                  </tr>
                </thead>
                <tbody>
                  {models.map((model) => (
                    <ModelRow
                      key={model.id}
                      model={model}
                      busy={busyId === model.id}
                      onAccessChange={requestAccessChange}
                      onToggleGuest={toggleGuest}
                      onToggleDownload={toggleDownload}
                      onStatusChange={requestStatusChange}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Mobile cards */}
          <div className="grid gap-4 md:hidden">
            {models.map((model) => (
              <ModelCard
                key={model.id}
                model={model}
                busy={busyId === model.id}
                onAccessChange={requestAccessChange}
                onToggleGuest={toggleGuest}
                onToggleDownload={toggleDownload}
                onStatusChange={requestStatusChange}
              />
            ))}
          </div>
        </>
      )}

      <Modal
        open={!!pending}
        onClose={() => {
          if (!pendingBusy) setPending(null);
        }}
        title={
          pending?.kind === 'access'
            ? pending.next === 'free'
              ? t('admin.confirmAccessFreeTitle')
              : t('admin.confirmAccessPassTitle')
            : t('admin.confirmStatusTitle')
        }
        description={
          pending?.kind === 'access'
            ? pending.next === 'free'
              ? t('admin.confirmAccessFreeDesc')
              : t('admin.confirmAccessPassDesc')
            : pending
              ? t('admin.confirmStatusDesc', {
                  name: localizedModelName(pending.model, locale),
                  from: t(`modelStatus.${pending.model.status}`),
                  to: t(`modelStatus.${pending.next}`),
                })
              : undefined
        }
        footer={
          <>
            <button type="button" className="btn btn-secondary" onClick={() => setPending(null)} disabled={pendingBusy}>
              {t('common.cancel')}
            </button>
            <button type="button" className="btn btn-primary" onClick={confirmPending} disabled={pendingBusy}>
              {pendingBusy ? (
                <>
                  <Spinner />
                  {t('admin.updating')}
                </>
              ) : (
                t('admin.confirmApply')
              )}
            </button>
          </>
        }
      >
        {pending?.kind === 'access' && pending.next === 'free' ? (
          <div className="space-y-3">
            <label className="flex min-h-11 cursor-pointer items-start gap-3 rounded-2xl border border-hairline bg-subtle px-3.5 py-3">
              <input
                type="checkbox"
                checked={pending.guestAllowed}
                onChange={(event) =>
                  setPending((current) =>
                    current && current.kind === 'access' ? { ...current, guestAllowed: event.target.checked } : current,
                  )
                }
                className="mt-0.5 h-5 w-5 shrink-0 accent-[var(--text-primary)]"
                disabled={pendingBusy}
              />
              <span className="text-sm leading-relaxed text-fg">{t('admin.confirmGuestLabel')}</span>
            </label>
            <p className="text-xs leading-relaxed text-fg-tertiary">{t('admin.marketAccessFreeHint')}</p>
          </div>
        ) : null}
        {pending?.kind === 'status' && (pending.next === 'maintenance' || pending.next === 'archived') ? (
          <Alert variant="warning">
            {pending.next === 'maintenance' ? t('admin.maintenanceWarning') : t('admin.archivedWarning')}
          </Alert>
        ) : null}
      </Modal>
    </div>
  );
}

function StatCard({ label, value }: { label: string; value: number }) {
  return (
    <div className="card-hairline rounded-2xl px-4 py-3">
      <p className="text-xs text-fg-tertiary">{label}</p>
      <p className="mt-1 text-2xl font-medium text-fg">{value}</p>
    </div>
  );
}

interface RowProps {
  model: AdminModel;
  busy: boolean;
  onAccessChange: (model: AdminModel, next: AccessType) => void;
  onToggleGuest: (model: AdminModel) => void;
  onToggleDownload: (model: AdminModel) => void;
  onStatusChange: (model: AdminModel, next: ModelStatus) => void;
}

function ModelIdentity({ model }: { model: AdminModel }) {
  const { t, locale } = useI18n();
  const series = isSeriesSlug(model.series_slug) ? SERIES[model.series_slug] : null;
  return (
    <div className="min-w-0">
      <div className="flex flex-wrap items-center gap-2">
        <p className="font-medium text-fg">{localizedModelName(model, locale)}</p>
      </div>
      <p className="mt-0.5 truncate font-mono text-[11px] text-fg-tertiary">
        {model.model_key}
        {model.version_tag ? ` · ${t('admin.versionLabel', { version: model.version_tag })}` : ''}
      </p>
      <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-fg-tertiary md:hidden">
        <span>{series ? series.name : model.series_slug}</span>
        <span aria-hidden="true">·</span>
        <span className="font-mono">v{model.version_tag}</span>
      </div>
    </div>
  );
}

function AccessControl({ model, busy, onAccessChange }: { model: AdminModel; busy: boolean; onAccessChange: RowProps['onAccessChange'] }) {
  const { t, locale } = useI18n();
  const name = localizedModelName(model, locale);
  return (
    <div className="inline-flex rounded-full bg-subtle p-1" role="group" aria-label={t('admin.accessSelectLabel', { name })}>
      <button
        type="button"
        onClick={() => onAccessChange(model, 'free')}
        aria-pressed={model.access_type === 'free'}
        disabled={busy}
        className={cn(
          'inline-flex min-h-11 items-center rounded-full px-3 text-xs font-medium transition-colors',
          model.access_type === 'free' ? 'bg-ink text-ink-fg' : 'text-fg-secondary hover:text-fg',
        )}
      >
        {t('admin.accessFree')}
      </button>
      <button
        type="button"
        onClick={() => onAccessChange(model, 'pass_required')}
        aria-pressed={model.access_type === 'pass_required'}
        disabled={busy}
        className={cn(
          'inline-flex min-h-11 items-center rounded-full px-3 text-xs font-medium transition-colors',
          model.access_type === 'pass_required' ? 'bg-ink text-ink-fg' : 'text-fg-secondary hover:text-fg',
        )}
      >
        {t('admin.accessPass')}
      </button>
    </div>
  );
}

function GuestSwitch({ model, busy, onToggleGuest }: { model: AdminModel; busy: boolean; onToggleGuest: RowProps['onToggleGuest'] }) {
  const { t, locale } = useI18n();
  const isFree = model.access_type === 'free';
  const allowed = isFree && !!model.is_guest_allowed;
  const name = localizedModelName(model, locale);
  return (
    <div className="flex items-center gap-2.5">
      <button
        type="button"
        role="switch"
        aria-checked={allowed}
        aria-label={t('admin.guestToggleLabel', { name })}
        disabled={busy || !isFree}
        onClick={() => onToggleGuest(model)}
        className="inline-flex h-11 w-12 shrink-0 items-center justify-center rounded-full disabled:cursor-not-allowed disabled:opacity-45"
      >
        <span className={cn('flex h-6 w-11 items-center rounded-full p-0.5 transition-colors', allowed ? 'bg-ink' : 'border border-hairline bg-subtle')}>
          <span
            className={cn(
              'block h-5 w-5 rounded-full shadow-sm transition-transform',
              allowed ? 'translate-x-5' : 'translate-x-0',
            )}
            style={{ background: allowed ? 'var(--btn-primary-fg)' : 'var(--text-tertiary)' }}
          />
        </span>
      </button>
      <span className="text-xs text-fg-secondary">{allowed ? t('admin.guestAllowed') : t('admin.guestBlocked')}</span>
    </div>
  );
}

function DownloadSwitch({
  model,
  busy,
  onToggleDownload,
}: {
  model: AdminModel;
  busy: boolean;
  onToggleDownload: RowProps['onToggleDownload'];
}) {
  const { t, locale } = useI18n();
  const allowed = model.is_download_allowed;
  const name = localizedModelName(model, locale);
  return (
    <div className="flex items-center gap-2.5">
      <button
        type="button"
        role="switch"
        aria-checked={allowed}
        aria-label={t('admin.downloadToggleLabel', { name })}
        disabled={busy}
        onClick={() => onToggleDownload(model)}
        className="inline-flex h-11 w-12 shrink-0 items-center justify-center rounded-full disabled:cursor-not-allowed disabled:opacity-45"
      >
        <span className={cn('flex h-6 w-11 items-center rounded-full p-0.5 transition-colors', allowed ? 'bg-ink' : 'border border-hairline bg-subtle')}>
          <span
            className={cn('block h-5 w-5 rounded-full shadow-sm transition-transform', allowed ? 'translate-x-5' : 'translate-x-0')}
            style={{ background: allowed ? 'var(--btn-primary-fg)' : 'var(--text-tertiary)' }}
          />
        </span>
      </button>
      <span className="text-xs text-fg-secondary">
        {allowed ? t('admin.downloadAllowedLabel') : t('admin.downloadBlockedLabel')}
      </span>
    </div>
  );
}

function StatusSelect({ model, busy, onStatusChange }: { model: AdminModel; busy: boolean; onStatusChange: RowProps['onStatusChange'] }) {
  const { t, locale } = useI18n();
  const name = localizedModelName(model, locale);
  return (
    <div className="space-y-1.5">
      <select
        aria-label={t('admin.statusSelectLabel', { name })}
        className="field min-h-11 w-full min-w-[148px] py-2 text-base md:w-auto md:text-sm"
        value={model.status}
        disabled={busy}
        onChange={(event) => onStatusChange(model, event.target.value as ModelStatus)}
      >
        {MODEL_STATUSES.map((status) => (
          <option key={status} value={status}>
            {t(`modelStatus.${status}`)}
          </option>
        ))}
      </select>
      {model.status === 'maintenance' ? (
        <p className="text-[11px] leading-snug text-fg-tertiary">{t('admin.maintenanceWarning')}</p>
      ) : null}
      {model.status === 'archived' ? (
        <p className="text-[11px] leading-snug text-fg-tertiary">{t('admin.archivedWarning')}</p>
      ) : null}
    </div>
  );
}

function ModelRow({ model, busy, onAccessChange, onToggleGuest, onToggleDownload, onStatusChange }: RowProps) {
  const series = isSeriesSlug(model.series_slug) ? SERIES[model.series_slug] : null;
  return (
    <tr className={cn('border-b border-hairline align-top last:border-b-0', busy && 'opacity-60')}>
      <td className="px-5 py-4">
        <ModelIdentity model={model} />
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <AccessChip accessType={model.access_type} short />
          <StatusChip status={model.status} />
        </div>
      </td>
      <td className="px-5 py-4">
        <p className="text-sm text-fg">{series ? series.name : model.series_slug}</p>
        <p className="mt-0.5 font-mono text-xs text-fg-tertiary">v{model.version_tag}</p>
      </td>
      <td className="px-5 py-4">
        <AccessControl model={model} busy={busy} onAccessChange={onAccessChange} />
      </td>
      <td className="px-5 py-4">
        <GuestSwitch model={model} busy={busy} onToggleGuest={onToggleGuest} />
      </td>
      <td className="px-5 py-4">
        <DownloadSwitch model={model} busy={busy} onToggleDownload={onToggleDownload} />
      </td>
      <td className="px-5 py-4">
        <StatusSelect model={model} busy={busy} onStatusChange={onStatusChange} />
      </td>
    </tr>
  );
}

function ModelCard({ model, busy, onAccessChange, onToggleGuest, onToggleDownload, onStatusChange }: RowProps) {
  const { t } = useI18n();
  return (
    <article className={cn('card-hairline rounded-[20px] p-4', busy && 'opacity-60')}>
      <ModelIdentity model={model} />
      <div className="mt-4 space-y-3">
        <div>
          <p className="field-label">{t('admin.tableAccess')}</p>
          <AccessControl model={model} busy={busy} onAccessChange={onAccessChange} />
        </div>
        <div className="flex items-center justify-between gap-3">
          <p className="field-label !mb-0">{t('admin.tableGuest')}</p>
          <GuestSwitch model={model} busy={busy} onToggleGuest={onToggleGuest} />
        </div>
        <div className="flex items-center justify-between gap-3">
          <p className="field-label !mb-0">{t('admin.tableDownload')}</p>
          <DownloadSwitch model={model} busy={busy} onToggleDownload={onToggleDownload} />
        </div>
        <div>
          <p className="field-label">{t('admin.tableStatus')}</p>
          <StatusSelect model={model} busy={busy} onStatusChange={onStatusChange} />
        </div>
      </div>
    </article>
  );
}
