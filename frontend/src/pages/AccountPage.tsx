import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { KeyRound, Plus, RefreshCw, Ticket, UserRound } from 'lucide-react';
import { Alert } from '../components/ui/Alert';
import { Spinner } from '../components/ui/Spinner';
import { AccessChip, StatusChip } from '../components/ModelBadges';
import { api, USE_MOCK } from '../lib/api/endpoints';
import { errorText } from '../lib/api/errorText';
import type { AccountPassGrant, AccountSummary, EntitlementSummary, PassApplication } from '../lib/api/types';
import { SERIES, isSeriesSlug } from '../lib/constants/series';
import { localizedModelName } from '../lib/models';
import { useI18n } from '../lib/i18n/I18nContext';
import { userDisplayName, userInitial } from '../lib/auth/display';
import { createIdempotencyKey } from '../lib/pass';
import { grantStatusClass, grantStatusKey } from '../lib/passApplications';
import { ApplicationCard } from './ApplyPassPage';

export function AccountPage() {
  const { t, locale, formatDate } = useI18n();
  const [summary, setSummary] = useState<AccountSummary | null>(null);
  const [grants, setGrants] = useState<AccountPassGrant[]>([]);
  const [applications, setApplications] = useState<PassApplication[]>([]);
  const [applicationsError, setApplicationsError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activatingId, setActivatingId] = useState<string | null>(null);
  const [grantNotice, setGrantNotice] = useState<string | null>(null);
  const [grantError, setGrantError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setApplicationsError(null);
    try {
      const summaryData = await api.account.summary();
      setSummary(summaryData);
      setGrants(summaryData.granted_passes ?? []);
    } catch (err) {
      setError(errorText(err, t));
      setLoading(false);
      return;
    }
    const [grantsResult, appsResult] = await Promise.allSettled([api.account.passGrants(), api.passApplications.mine()]);
    if (grantsResult.status === 'fulfilled') {
      setGrants(grantsResult.value);
    }
    if (appsResult.status === 'fulfilled') {
      setApplications(appsResult.value);
    } else {
      setApplicationsError(errorText(appsResult.reason, t) || t('account.applicationsLoadFailed'));
    }
    setLoading(false);
  }, [t]);

  const handleActivateGrant = async (grant: AccountPassGrant) => {
    if (!grant.pass_plain) return;
    setActivatingId(grant.id);
    setGrantNotice(null);
    setGrantError(null);
    try {
      await api.passes.redeem(grant.pass_plain, createIdempotencyKey());
      setGrantNotice(t('account.grantedActivated'));
      await load();
    } catch (err) {
      setGrantError(errorText(err, t));
    } finally {
      setActivatingId(null);
    }
  };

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
              className="soft-flat flex h-14 w-14 shrink-0 items-center justify-center rounded-full text-xl font-medium text-fg"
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

      {/* Granted passes (M5) */}
      <section className="mt-8">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-xl font-medium text-fg">{t('account.grantedTitle')}</h2>
          <span className="text-xs text-fg-tertiary">{grants.length}</span>
        </div>
        {grantNotice ? <Alert variant="success" className="mb-4">{grantNotice}</Alert> : null}
        {grantError ? <Alert variant="error" className="mb-4">{grantError}</Alert> : null}
        {grants.length === 0 ? (
          <div className="card-hairline rounded-[20px] p-5 text-sm text-fg-secondary">{t('account.grantedEmpty')}</div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {grants.map((grant) => (
              <GrantCard
                key={grant.id}
                grant={grant}
                formatDate={formatDate}
                activating={activatingId === grant.id}
                onActivate={() => void handleActivateGrant(grant)}
              />
            ))}
          </div>
        )}
      </section>

      {/* Entitlements */}
      <section className="mt-8">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-xl font-medium text-fg">{t('account.entitlements')}</h2>
          <div className="flex flex-wrap items-center gap-2">
            <Link to="/studio/muse" className="btn btn-ghost btn-sm hidden sm:inline-flex">
              {t('nav.studio')}
            </Link>
            <Link to="/apply-pass" className="btn btn-ghost btn-sm">
              {t('account.applyPass')}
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

      {/* My pass applications (M5) */}
      <section className="mt-8">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-xl font-medium text-fg">{t('account.applicationsTitle')}</h2>
          <Link to="/apply-pass" className="btn btn-secondary btn-sm">
            {t('account.applyPass')}
          </Link>
        </div>
        {applicationsError ? <Alert variant="error" className="mb-4">{applicationsError}</Alert> : null}
        {applications.length === 0 ? (
          <div className="card-hairline rounded-[20px] p-5 text-sm text-fg-secondary">{t('account.applicationsEmpty')}</div>
        ) : (
          <div className="grid gap-4">
            {applications.map((item) => (
              <ApplicationCard key={item.id} item={item} formatDate={formatDate} />
            ))}
          </div>
        )}
      </section>

      <div className="mt-8 grid gap-5 lg:grid-cols-[0.9fr_1.1fr]">
        {/* Today usage */}
        <section className="card-hairline rounded-[20px] p-5">
          <h2 className="text-lg font-medium text-fg">{t('account.usage')}</h2>
          <p className="mt-1 text-xs text-fg-tertiary">{t('account.usageDate', { date: usage.usage_date })}</p>
          <div className="mt-4 grid grid-cols-2 gap-3">
            <div className="soft-flat rounded-2xl p-4">
              <p className="text-xs font-medium text-fg-tertiary">{t('account.todayTurns')}</p>
              <p className="mt-1 text-2xl font-medium text-fg">{usage.turns_used}</p>
            </div>
            <div className="soft-flat rounded-2xl p-4">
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

function GrantCard({
  grant,
  formatDate,
  activating,
  onActivate,
}: {
  grant: AccountPassGrant;
  formatDate: (value: string | number | Date) => string;
  activating: boolean;
  onActivate: () => void;
}) {
  const { t } = useI18n();
  const statusLabel = t(grantStatusKey(grant.status));
  const isAccountUnclaimed = grant.delivery_mode === 'account' && grant.status === 'unclaimed' && !!grant.pass_plain;
  return (
    <article className="card-hairline rounded-[20px] p-5">
      <div className="flex flex-wrap items-center gap-2">
        <span className={`chip ${grant.delivery_mode === 'email' ? 'chip-tint-pink' : 'chip-tint-blue'}`}>
          {grant.delivery_mode === 'email' ? t('account.grantedEmailMode') : t('account.grantedAccountMode')}
        </span>
        <span className={`chip ${grantStatusClass(grant.status)}`}>{statusLabel}</span>
      </div>

      <p className="mt-3 font-mono text-sm text-fg">{grant.masked_pass}</p>

      {isAccountUnclaimed ? (
        <div className="soft-flat mt-3 rounded-2xl p-3">
          <p className="text-xs text-fg-tertiary">{t('account.grantedPlainLabel')}</p>
          <p className="mt-1 break-all font-mono text-base font-medium tracking-[0.04em] text-fg">{grant.pass_plain}</p>
          <button type="button" onClick={onActivate} disabled={activating} className="btn btn-primary mt-3 min-h-11 w-full text-sm sm:w-auto">
            {activating ? (
              <>
                <Spinner />
                {t('account.grantedActivating')}
              </>
            ) : (
              <>
                <KeyRound aria-hidden="true" size={15} strokeWidth={1.5} />
                {t('account.grantedActivate')}
              </>
            )}
          </button>
        </div>
      ) : null}

      {grant.delivery_mode === 'email' ? (
        <div className="mt-3 space-y-1 text-xs text-fg-secondary">
          <p className="break-all font-medium text-fg">{t('account.grantedSentTo', { email: grant.contact_email })}</p>
          <p>{t('account.grantedPlainHidden')}</p>
        </div>
      ) : null}

      <dl className="mt-3 space-y-1.5 text-xs text-fg-secondary">
        <div className="flex justify-between gap-4">
          <dt className="text-fg-tertiary">{t('account.grantedCreatedAt')}</dt>
          <dd>{formatDate(grant.created_at)}</dd>
        </div>
        {grant.emailed_at ? (
          <div className="flex justify-between gap-4">
            <dt className="text-fg-tertiary">{t('account.grantedEmailedAt')}</dt>
            <dd>{formatDate(grant.emailed_at)}</dd>
          </div>
        ) : null}
        {grant.claimed_at ? (
          <div className="flex justify-between gap-4">
            <dt className="text-fg-tertiary">{t('account.grantedClaimedAt')}</dt>
            <dd>{formatDate(grant.claimed_at)}</dd>
          </div>
        ) : null}
      </dl>
    </article>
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
        <span className={`chip ${item.ticket_type === 'tide_pass' ? 'chip-tint-blue' : 'chip-tint-pink'}`}>
          {item.ticket_type === 'tide_pass' ? t('account.tideBadge') : t('account.swellBadge')}
        </span>
        <span className={`chip ${isRevoked || isExpired ? 'chip-reject' : 'chip-tint-cyan'}`}>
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
