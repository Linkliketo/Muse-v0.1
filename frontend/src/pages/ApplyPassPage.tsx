import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, ClipboardList, RefreshCw, Send } from 'lucide-react';
import { Alert } from '../components/ui/Alert';
import { Spinner } from '../components/ui/Spinner';
import { useAuth } from '../lib/auth/AuthContext';
import { useI18n } from '../lib/i18n/I18nContext';
import { api, USE_MOCK } from '../lib/api/endpoints';
import { errorText } from '../lib/api/errorText';
import type { PassApplication, PassApplicationCreateRequest, PassApplicationIdentityType } from '../lib/api/types';
import { SERIES, SERIES_LIST, isSeriesSlug } from '../lib/constants/series';
import {
  applicationStatusClass,
  applicationStatusKey,
  identityTypeKey,
} from '../lib/passApplications';

const IDENTITY_TYPES: PassApplicationIdentityType[] = ['student', 'teacher', 'researcher', 'other'];

export function ApplyPassPage() {
  const { t, isZh, formatDate } = useI18n();
  const { user } = useAuth();
  const [applications, setApplications] = useState<PassApplication[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [contactEmail, setContactEmail] = useState(user?.email ?? '');
  const [realName, setRealName] = useState('');
  const [organization, setOrganization] = useState('');
  const [department, setDepartment] = useState('');
  const [identityType, setIdentityType] = useState<PassApplicationIdentityType>('student');
  const [educationInfo, setEducationInfo] = useState('');
  const [reason, setReason] = useState('');
  const [requestedSeries, setRequestedSeries] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (user?.email) setContactEmail((current) => current || user.email);
  }, [user?.email]);

  const loadApplications = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      setApplications(await api.passApplications.mine());
    } catch (err) {
      setLoadError(errorText(err, t) || t('apply.loadFailed'));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void loadApplications();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const pendingExists = useMemo(() => applications.some((item) => item.status === 'pending'), [applications]);

  const toggleSeries = (slug: string) => {
    setRequestedSeries((current) =>
      current.includes(slug) ? current.filter((item) => item !== slug) : [...current, slug],
    );
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    const trimmedEmail = contactEmail.trim();
    if (!trimmedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      setError(t('apply.invalidEmail'));
      return;
    }
    const payload: PassApplicationCreateRequest = {
      contact_email: trimmedEmail,
      real_name: realName.trim(),
      organization: organization.trim(),
      department: department.trim(),
      identity_type: identityType,
      education_info: educationInfo.trim(),
      reason: reason.trim(),
      requested_series: [...requestedSeries],
    };
    if (
      !payload.real_name ||
      !payload.organization ||
      !payload.department ||
      !payload.education_info ||
      !payload.reason ||
      !IDENTITY_TYPES.includes(payload.identity_type)
    ) {
      setError(t('apply.validationRequired'));
      return;
    }
    if (payload.education_info.length > 1000 || payload.reason.length > 1000) {
      setError(t('apply.tooLong'));
      return;
    }
    setSubmitting(true);
    try {
      await api.passApplications.create(payload);
      setNotice(t('apply.success'));
      await loadApplications();
    } catch (err) {
      setError(errorText(err, t) || t('apply.loadFailed'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-5xl px-4 py-8 md:px-6 md:py-12">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.16em] text-fg-tertiary">{t('apply.eyebrow')}</p>
          <h1 className="mt-2 flex items-center gap-2 text-[28px] font-medium leading-tight tracking-[-0.02em] text-fg md:text-[36px]">
            <ClipboardList aria-hidden="true" size={26} strokeWidth={1.5} />
            {t('apply.title')}
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-fg-secondary md:text-[15px]">{t('apply.subtitle')}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {USE_MOCK ? <span className="chip chip-outline">{t('common.mockBadge')}</span> : null}
          <Link to="/account" className="btn btn-ghost btn-sm">
            {t('apply.viewAccount')}
          </Link>
        </div>
      </div>

      <Alert variant="info" className="mb-5">{t('apply.pendingNotice')}</Alert>

      <section className="glass-card rounded-[24px] p-5 md:p-7">
        <h2 className="text-xl font-medium text-fg">{t('apply.formTitle')}</h2>
        <form onSubmit={handleSubmit} className="mt-5 space-y-5" noValidate>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="apply-contact-email" className="field-label">
                {t('apply.contactEmail')} <span className="text-fg-tertiary">({t('common.required')})</span>
              </label>
              <input
                id="apply-contact-email"
                type="email"
                inputMode="email"
                autoComplete="email"
                value={contactEmail}
                onChange={(event) => setContactEmail(event.target.value)}
                className="field"
                disabled={submitting}
                maxLength={254}
              />
              <p className="field-hint">{t('apply.contactEmailHint')}</p>
            </div>
            <div>
              <label htmlFor="apply-real-name" className="field-label">
                {t('apply.realName')} <span className="text-fg-tertiary">({t('common.required')})</span>
              </label>
              <input
                id="apply-real-name"
                type="text"
                autoComplete="name"
                value={realName}
                onChange={(event) => setRealName(event.target.value)}
                className="field"
                disabled={submitting}
                maxLength={64}
              />
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="apply-organization" className="field-label">
                {t('apply.organization')} <span className="text-fg-tertiary">({t('common.required')})</span>
              </label>
              <input
                id="apply-organization"
                type="text"
                autoComplete="organization"
                value={organization}
                onChange={(event) => setOrganization(event.target.value)}
                className="field"
                disabled={submitting}
                maxLength={128}
              />
            </div>
            <div>
              <label htmlFor="apply-department" className="field-label">
                {t('apply.department')} <span className="text-fg-tertiary">({t('common.required')})</span>
              </label>
              <input
                id="apply-department"
                type="text"
                value={department}
                onChange={(event) => setDepartment(event.target.value)}
                className="field"
                disabled={submitting}
                maxLength={128}
              />
            </div>
          </div>

          <div>
            <label htmlFor="apply-identity-type" className="field-label">
              {t('apply.identityType')}
            </label>
            <select
              id="apply-identity-type"
              value={identityType}
              onChange={(event) => setIdentityType(event.target.value as PassApplicationIdentityType)}
              className="field sm:max-w-xs"
              disabled={submitting}
            >
              {IDENTITY_TYPES.map((item) => (
                <option key={item} value={item}>
                  {t(identityTypeKey(item))}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="apply-education-info" className="field-label">
              {t('apply.educationInfo')} <span className="text-fg-tertiary">({t('common.required')})</span>
            </label>
            <textarea
              id="apply-education-info"
              value={educationInfo}
              onChange={(event) => setEducationInfo(event.target.value)}
              placeholder={t('apply.educationInfoPlaceholder')}
              className="field"
              rows={3}
              maxLength={1000}
              disabled={submitting}
            />
          </div>

          <div>
            <label htmlFor="apply-reason" className="field-label">
              {t('apply.reason')} <span className="text-fg-tertiary">({t('common.required')})</span>
            </label>
            <textarea
              id="apply-reason"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder={t('apply.reasonPlaceholder')}
              className="field"
              rows={3}
              maxLength={1000}
              disabled={submitting}
            />
          </div>

          <div>
            <p className="field-label">{t('apply.series')}</p>
            <div className="flex flex-wrap gap-1.5" role="group" aria-label={t('apply.series')}>
              {SERIES_LIST.map((series) => {
                const selected = requestedSeries.includes(series.slug);
                return (
                  <button
                    key={series.slug}
                    id={`apply-series-${series.slug}`}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => toggleSeries(series.slug)}
                    disabled={submitting}
                    className="soft-choice inline-flex min-h-11 items-center gap-2 rounded-full px-3.5 text-sm disabled:opacity-50"
                  >
                    <span
                      aria-hidden="true"
                      className="inline-block h-2.5 w-2.5 rounded-full"
                      style={{ background: `linear-gradient(135deg, ${series.colorStart}, ${series.colorEnd})` }}
                    />
                    {isZh ? SERIES[series.slug].name : SERIES[series.slug].name}
                  </button>
                );
              })}
            </div>
            <p className="field-hint">{t('apply.seriesHint')}</p>
          </div>

          {pendingExists ? <Alert variant="info">{t('apply.pendingBlock')}</Alert> : null}
          {notice ? <Alert variant="success">{notice}</Alert> : null}
          {error ? <Alert variant="error">{error}</Alert> : null}

          <div className="flex flex-col items-start gap-2 sm:flex-row sm:items-center">
            <button
              type="submit"
              className="btn btn-primary min-h-12 px-6 text-[15px]"
              disabled={submitting || pendingExists}
            >
              {submitting ? (
                <>
                  <Spinner />
                  {t('apply.submitting')}
                </>
              ) : (
                <>
                  <Send aria-hidden="true" size={16} strokeWidth={1.5} />
                  {t('apply.submit')}
                </>
              )}
            </button>
            <span className="text-xs text-fg-tertiary">{t('apply.pendingNotice')}</span>
          </div>
        </form>
      </section>

      <section className="mt-8">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-xl font-medium text-fg">{t('apply.myTitle')}</h2>
          <button type="button" onClick={() => void loadApplications()} className="btn btn-ghost btn-sm" disabled={loading}>
            <RefreshCw aria-hidden="true" size={14} strokeWidth={1.5} />
            {t('common.retry')}
          </button>
        </div>

        {loadError ? (
          <Alert
            variant="error"
            action={
              <button type="button" onClick={() => void loadApplications()} className="btn btn-secondary btn-sm">
                {t('common.retry')}
              </button>
            }
          >
            {loadError}
          </Alert>
        ) : null}

        {loading && applications.length === 0 ? (
          <div className="card-hairline rounded-[20px] p-5 text-sm text-fg-secondary">
            <Spinner className="mr-2 text-fg-tertiary" />
            {t('apply.loading')}
          </div>
        ) : null}

        {!loading && !loadError && applications.length === 0 ? (
          <div className="card-hairline rounded-[20px] p-5 text-sm text-fg-secondary">{t('apply.myEmpty')}</div>
        ) : null}

        {applications.length > 0 ? (
          <div className="grid gap-4">
            {applications.map((item) => (
              <ApplicationCard key={item.id} item={item} formatDate={formatDate} />
            ))}
          </div>
        ) : null}
      </section>
    </div>
  );
}

export function ApplicationCard({
  item,
  formatDate,
}: {
  item: PassApplication;
  formatDate: (value: string | number | Date) => string;
}) {
  const { t, isZh } = useI18n();
  const seriesLabel = item.requested_series.length
    ? item.requested_series
        .map((slug) => (isSeriesSlug(slug) ? (isZh ? SERIES[slug].name : SERIES[slug].name) : slug))
        .join(' · ')
    : t('apply.seriesNone');
  return (
    <article className="card-hairline rounded-[20px] p-4 md:p-5">
      <div className="flex flex-wrap items-center gap-2">
        <span className={`chip ${applicationStatusClass(item.status)}`}>{t(applicationStatusKey(item.status))}</span>
        {item.status === 'approved' && item.delivery_mode ? (
          <span className="chip chip-tint-pink">
            {item.delivery_mode === 'email' ? t('apply.deliveryEmail') : t('apply.deliveryAccount')}
          </span>
        ) : null}
        <span className="ml-auto text-xs text-fg-tertiary">
          {t('apply.submittedAt')}：{formatDate(item.created_at)}
        </span>
      </div>

      <dl className="mt-3 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
        <div>
          <dt className="text-xs text-fg-tertiary">{t('adminApplications.applicant')}</dt>
          <dd className="mt-0.5 text-fg">{item.real_name}</dd>
        </div>
        <div>
          <dt className="text-xs text-fg-tertiary">{t('apply.contactEmail')}</dt>
          <dd className="mt-0.5 break-all text-fg">{item.contact_email}</dd>
        </div>
        <div>
          <dt className="text-xs text-fg-tertiary">{t('apply.organization')}</dt>
          <dd className="mt-0.5 text-fg">
            {item.organization} · {item.department}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-fg-tertiary">{t('apply.identityType')}</dt>
          <dd className="mt-0.5 text-fg">{t(identityTypeKey(item.identity_type))}</dd>
        </div>
        <div className="sm:col-span-2">
          <dt className="text-xs text-fg-tertiary">{t('apply.series')}</dt>
          <dd className="mt-0.5 text-fg">{seriesLabel}</dd>
        </div>
        <div className="sm:col-span-2">
          <dt className="text-xs text-fg-tertiary">{t('apply.educationInfo')}</dt>
          <dd className="mt-0.5 whitespace-pre-wrap break-words text-fg-secondary">{item.education_info}</dd>
        </div>
        <div className="sm:col-span-2">
          <dt className="text-xs text-fg-tertiary">{t('apply.reason')}</dt>
          <dd className="mt-0.5 whitespace-pre-wrap break-words text-fg-secondary">{item.reason}</dd>
        </div>
        <div className="sm:col-span-2">
          <dt className="text-xs text-fg-tertiary">{t('apply.reviewNote')}</dt>
          <dd className="mt-0.5 whitespace-pre-wrap break-words text-fg-secondary">
            {item.review_note ? item.review_note : t('apply.reviewNoteEmpty')}
          </dd>
        </div>
      </dl>

      {item.reviewed_at ? (
        <p className="mt-3 text-xs text-fg-tertiary">
          {t('apply.reviewedAt')}：{formatDate(item.reviewed_at)}
        </p>
      ) : null}
      {item.status === 'approved' ? (
        <div className="mt-3">
          <Link to="/account" className="btn btn-secondary btn-sm">
            {t('apply.viewAccount')}
            <ArrowRight aria-hidden="true" size={14} strokeWidth={1.5} />
          </Link>
        </div>
      ) : null}
    </article>
  );
}
