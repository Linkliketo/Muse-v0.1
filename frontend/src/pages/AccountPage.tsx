import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Plus, RefreshCw, Ticket, UserRound } from 'lucide-react';
import { Alert } from '../components/ui/Alert';
import { Spinner } from '../components/ui/Spinner';
import { AccessChip, StatusChip } from '../components/ModelBadges';
import { api, USE_MOCK } from '../lib/api/endpoints';
import { errorText } from '../lib/api/errorText';
import type { AccountSummary, EntitlementSummary } from '../lib/api/types';
import { SERIES, isSeriesSlug } from '../lib/constants/series';
import { localizedModelName } from '../lib/models';
import { useI18n } from '../lib/i18n/I18nContext';
import { userDisplayName, userInitial } from '../lib/auth/display';

export function AccountPage() {
  const { t, locale, formatDate } = useI18n();
  const [summary, setSummary] = useState<AccountSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setSummary(await api.account.summary());
    } catch (err) {
      setError(errorText(err, t));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (loading && !summary) {
    return (
      <div className="mx-auto flex w-full max-w-5xl items-center justify-center px-4 py-24 text-fg-tertiary">
        <Spinner size={22} />
        <span className="ml-2 text-sm">{t('common.loading')}</span>
      </div>
    );
  }

  if (error && !summary) {
    return (
      <div className="mx-auto w-full max-w-3xl px-4 py-12 md:px-6">
        <Alert
          variant="error"
          action={
            <button type="button" onClick={() => void load()} className="btn btn-secondary btn-sm">
              <RefreshCw aria-hidden="true" size={14} strokeWidth={1.5} />
              {t('common.retry')}
            </button>
          }
        >
          {error}
        </Alert>
      </div>
    );
  }

  if (!summary) return null;
  const { user, role, entitlements, usage_today: usage, models } = summary;

  return (
    <div className="mx-auto w-full max-w-5xl px-4 py-8 md:px-6 md:py-12">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[28px] font-medium leading-tight tracking-[-0.02em] text-fg md:text-[36px]">{t('account.title')}</h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-fg-secondary md:text-[15px]">{t('account.subtitle')}</p>
        </div>
        {USE_MOCK ? <span className="chip chip-outline">{t('common.mockBadge')}</span> : null}
      </div>

      {/* Identity */}
      <section className="glass-card rounded-[24px] p-5 md:p-7">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-4">
            <span
              aria-hidden="true"
              className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full border border-hairline bg-subtle text-xl font-medium text-fg"
            >
              {userInitial(user)}
            </span>
            <div className="min-w-0">
              <p className="text-xs font-medium uppercase tracking-[0.14em] text-fg-tertiary">{t('account.identity')}</p>
              <h2 className="mt-0.5 truncate text-xl font-medium text-fg md:text-2xl">{userDisplayName(user)}</h2>
              <p className="mt-0.5 truncate text-sm text-fg-secondary">{user.email}</p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="chip chip-neutral">
              <UserRound aria-hidden="true" size={13} strokeWidth={1.5} />
              {role === 'admin' ? t('account.roleAdmin') : t('account.roleUser')}
            </span>
            <span className="text-xs text-fg-tertiary">{t('account.memberSince', { date: formatDate(user.created_at) })}</span>
            <Link to="/settings" className="btn btn-secondary btn-sm">
              {t('account.editProfile')}
            </Link>
          </div>
        </div>
        {USE_MOCK ? <p className="mt-3 text-xs leading-relaxed text-fg-tertiary">{t('account.mockHint')}</p> : null}
      </section>

      {/* Entitlements */}
      <section className="mt-8">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-xl font-medium text-fg">{t('account.entitlements')}</h2>
          <div className="flex items-center gap-2">
            <Link to="/muse" className="btn btn-ghost btn-sm hidden sm:inline-flex">
              {t('nav.studio')}
            </Link>
            <Link to="/redeem" className="btn btn-secondary btn-sm">
              <Plus aria-hidden="true" size={14} strokeWidth={1.5} />
              {t('account.activatePass')}
            </Link>
          </div>
        </div>

        {entitlements.length === 0 ? (
          <div className="card-hairline flex flex-col items-start gap-3 rounded-[20px] p-5 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-fg-secondary">{t('account.entitlementsEmpty')}</p>
            <Link to="/redeem" className="btn btn-primary btn-sm">
              <Ticket aria-hidden="true" size={14} strokeWidth={1.5} />
              {t('account.activatePass')}
            </Link>
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {entitlements.map((item) => (
              <EntitlementCard key={item.id} item={item} formatDate={formatDate} />
            ))}
          </div>
        )}
      </section>

      <div className="mt-6 grid gap-5 lg:grid-cols-[0.9fr_1.1fr]">
        {/* Today usage */}
        <section className="card-hairline rounded-[20px] p-5">
          <h2 className="text-lg font-medium text-fg">{t('account.usage')}</h2>
          <p className="mt-1 text-xs text-fg-tertiary">{t('account.usageDate', { date: usage.usage_date })}</p>
          <div className="mt-4 grid grid-cols-2 gap-3">
            <div className="rounded-2xl border border-hairline p-4">
              <p className="text-xs font-medium text-fg-tertiary">{t('account.todayTurns')}</p>
              <p className="mt-1 text-2xl font-medium text-fg">{usage.turns_used}</p>
            </div>
            <div className="rounded-2xl border border-hairline p-4">
              <p className="text-xs font-medium text-fg-tertiary">{t('account.todayVideo')}</p>
              <p className="mt-1 text-2xl font-medium text-fg">{usage.video_seconds_used}</p>
            </div>
          </div>
        </section>

        {/* Model reachability */}
        <section className="card-hairline rounded-[20px] p-5">
          <h2 className="text-lg font-medium text-fg">{t('account.modelsTitle')}</h2>
          {models.length === 0 ? (
            <p className="mt-4 text-sm leading-relaxed text-fg-secondary">{t('account.modelsEmpty')}</p>
          ) : (
            <ul className="mt-3 divide-y divide-[var(--border-hairline)]">
              {models.map((model) => (
                <li key={model.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium text-fg">{localizedModelName(model, locale)}</p>
                    <p className="mt-0.5 truncate font-mono text-xs text-fg-tertiary">
                      {model.model_key} · v{model.version_tag}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <AccessChip accessType={model.access_type} short />
                    <StatusChip status={model.status} />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}

function EntitlementCard({
  item,
  formatDate,
}: {
  item: EntitlementSummary;
  formatDate: (value: string | number | Date) => string;
}) {
  const { t } = useI18n();
  const expiry = new Date(item.expires_at).getTime();
  const isExpired = item.status === 'expired' || expiry <= Date.now();
  const isRevoked = item.status === 'revoked';
  const daysLeft = Math.max(0, Math.ceil((expiry - Date.now()) / 86_400_000));
  const scope = describeEntitlementScope(item, t);
  const quota = item.is_unlimited_quota
    ? t('account.unlimitedQuota')
    : [
        typeof item.quota_config?.daily_turns === 'number'
          ? t('redeem.turnsPerDay', { count: item.quota_config.daily_turns })
          : null,
        typeof item.quota_config?.daily_video_seconds === 'number'
          ? t('redeem.secondsPerDay', { count: item.quota_config.daily_video_seconds })
          : null,
      ]
        .filter(Boolean)
        .join(' · ') || t('account.unlimitedQuota');

  return (
    <article className="card-hairline rounded-[20px] p-5">
      <div className="flex flex-wrap items-center gap-2">
        <span className={`chip ${item.ticket_type === 'tide_pass' ? 'chip-ink' : 'chip-outline'}`}>
          {item.ticket_type === 'tide_pass' ? t('account.tideBadge') : t('account.swellBadge')}
        </span>
        <span className={`chip ${isRevoked || isExpired ? 'chip-outline' : 'chip-neutral'}`}>
          {isRevoked ? t('account.revoked') : isExpired ? t('account.expired') : t('account.active')}
        </span>
        {!isExpired && !isRevoked ? <span className="chip chip-neutral">{t('account.daysLeft', { count: daysLeft })}</span> : null}
      </div>
      <p className="mt-3 text-sm font-medium text-fg">{scope}</p>
      <dl className="mt-3 space-y-1.5 text-xs text-fg-secondary">
        <div className="flex justify-between gap-4">
          <dt className="text-fg-tertiary">{t('account.expiresLabel')}</dt>
          <dd>{formatDate(item.expires_at)}</dd>
        </div>
        <div className="flex justify-between gap-4">
          <dt className="text-fg-tertiary">{t('account.quotaLabel')}</dt>
          <dd className="text-right">{quota}</dd>
        </div>
        <div className="flex justify-between gap-4">
          <dt className="text-fg-tertiary">{t('account.concurrencyLabel')}</dt>
          <dd>{item.max_concurrency}</dd>
        </div>
        {item.source_masked_pass ? (
          <div className="flex justify-between gap-4">
            <dt className="text-fg-tertiary">{t('redeem.codeLabel')}</dt>
            <dd className="font-mono">{item.source_masked_pass}</dd>
          </div>
        ) : null}
      </dl>
    </article>
  );
}

function describeEntitlementScope(item: EntitlementSummary, t: ReturnType<typeof useI18n>['t']): string {
  if (item.scope_type === 'unrestricted' || item.allowed_targets.length === 0) {
    return t('redeem.scopeUnrestricted');
  }
  return item.allowed_targets
    .map((target: string) => {
      if (target.startsWith('series:')) {
        const slug = target.slice('series:'.length);
        const name = isSeriesSlug(slug) ? SERIES[slug].name : slug;
        return t('redeem.scopeTargetSeries', { series: name });
      }
      if (target.startsWith('model:')) return t('redeem.scopeTargetModel', { model: target.slice('model:'.length) });
      return target;
    })
    .join(' · ');
}
