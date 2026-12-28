import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, Check, RefreshCw, X } from 'lucide-react';
import { AdminNav } from '../components/layout/AdminNav';
import { Alert } from '../components/ui/Alert';
import { Modal } from '../components/ui/Modal';
import { Spinner } from '../components/ui/Spinner';
import { api, USE_MOCK } from '../lib/api/endpoints';
import { errorText } from '../lib/api/errorText';
import type {
  DeliveryMode,
  PassApplicationAdmin,
  PassApplicationStatus,
  PassListItem,
} from '../lib/api/types';
import { SERIES, isSeriesSlug } from '../lib/constants/series';
import {
  applicationStatusClass,
  applicationStatusKey,
  identityTypeKey,
} from '../lib/passApplications';
import { useI18n } from '../lib/i18n/I18nContext';

type FilterStatus = 'all' | PassApplicationStatus;
type ReviewMode = 'approve' | 'reject';

export function AdminPassApplicationsPage() {
  const { t, formatDate } = useI18n();
  const [filter, setFilter] = useState<FilterStatus>('pending');
  const [applications, setApplications] = useState<PassApplicationAdmin[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [reviewMode, setReviewMode] = useState<ReviewMode | null>(null);
  const [target, setTarget] = useState<PassApplicationAdmin | null>(null);
  const [unusedPasses, setUnusedPasses] = useState<PassListItem[]>([]);
  const [loadingPasses, setLoadingPasses] = useState(false);
  const [passLoadError, setPassLoadError] = useState<string | null>(null);
  const [selectedPassId, setSelectedPassId] = useState('');
  const [deliveryMode, setDeliveryMode] = useState<DeliveryMode>('email');
  const [note, setNote] = useState('');
  const [rejectReason, setRejectReason] = useState('');
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const loadApplications = useCallback(
    async (status: FilterStatus) => {
      setLoading(true);
      setError(null);
      try {
        setApplications(await api.admin.listPassApplications(status === 'all' ? undefined : status));
      } catch (err) {
        setError(errorText(err, t) || t('adminApplications.loadFailed'));
      } finally {
        setLoading(false);
      }
    },
    [t],
  );

  useEffect(() => {
    void loadApplications(filter);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);

  const loadUnusedPasses = useCallback(async () => {
    setLoadingPasses(true);
    setPassLoadError(null);
    try {
      const response = await api.admin.listPasses({ status: 'unused', limit: 200 });
      setUnusedPasses(response.items);
    } catch (err) {
      setPassLoadError(errorText(err, t) || t('adminApplications.loadPassesFailed'));
    } finally {
      setLoadingPasses(false);
    }
  }, [t]);

  const openReview = (application: PassApplicationAdmin, mode: ReviewMode) => {
    setTarget(application);
    setReviewMode(mode);
    setReviewError(null);
    setSelectedPassId('');
    setDeliveryMode('email');
    setNote('');
    setRejectReason('');
    if (mode === 'approve') {
      void loadUnusedPasses();
    }
  };

  const closeReview = () => {
    if (submitting) return;
    setReviewMode(null);
    setTarget(null);
    setReviewError(null);
  };

  const handleApprove = async () => {
    if (!target) return;
    setReviewError(null);
    if (!selectedPassId) {
      setReviewError(t('adminApplications.requiredPass'));
      return;
    }
    const trimmedNote = note.trim();
    if (trimmedNote.length > 500) {
      setReviewError(t('adminApplications.noteTooLong'));
      return;
    }
    setSubmitting(true);
    try {
      await api.admin.approvePassApplication(target.id, {
        pass_id: selectedPassId,
        delivery_mode: deliveryMode,
        note: trimmedNote || null,
      });
      setReviewMode(null);
      setTarget(null);
      setNotice(t('adminApplications.approved'));
      await loadApplications(filter);
    } catch (err) {
      setReviewError(errorText(err, t));
    } finally {
      setSubmitting(false);
    }
  };

  const handleReject = async () => {
    if (!target) return;
    setReviewError(null);
    const trimmedReason = rejectReason.trim();
    if (!trimmedReason) {
      setReviewError(t('adminApplications.requiredReason'));
      return;
    }
    setSubmitting(true);
    try {
      await api.admin.rejectPassApplication(target.id, { reason: trimmedReason });
      setReviewMode(null);
      setTarget(null);
      setNotice(t('adminApplications.rejected'));
      await loadApplications(filter);
    } catch (err) {
      setReviewError(errorText(err, t));
    } finally {
      setSubmitting(false);
    }
  };

  const filters: Array<{ value: FilterStatus; label: string }> = [
    { value: 'all', label: t('adminApplications.filterAll') },
    { value: 'pending', label: t('adminApplications.filterPending') },
    { value: 'approved', label: t('adminApplications.filterApproved') },
    { value: 'rejected', label: t('adminApplications.filterRejected') },
  ];

  const ticketLabel = (type: PassListItem['ticket_type']) =>
    type === 'tide_pass' ? t('adminApplications.passTypeTide') : t('adminApplications.passTypeSwell');

  const seriesLabel = (slugs: string[]) =>
    slugs.length === 0
      ? t('apply.seriesNone')
      : slugs.map((slug) => (isSeriesSlug(slug) ? SERIES[slug].name : slug)).join(' · ');

  return (
    <div className="mx-auto w-full max-w-5xl px-4 py-8 md:px-6 md:py-10">
      <Link to="/" className="btn btn-ghost -ml-2 min-h-11 px-3 text-sm">
        <ArrowLeft aria-hidden="true" size={16} strokeWidth={1.5} />
        {t('admin.backPortal')}
      </Link>

      <div className="mt-4">
        <p className="text-xs font-medium uppercase tracking-[0.16em] text-fg-tertiary">{t('admin.title')}</p>
        <h1 className="mt-1 text-[28px] font-medium leading-tight tracking-[-0.02em] text-fg md:text-[36px]">
          {t('adminApplications.title')}
        </h1>
        <p className="mt-2 max-w-2xl text-sm leading-relaxed text-fg-secondary md:text-[15px]">{t('adminApplications.subtitle')}</p>
        {USE_MOCK ? <span className="chip chip-outline mt-3 inline-flex">{t('common.mockBadge')}</span> : null}
      </div>

      <div className="mt-5">
        <AdminNav />
      </div>

      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div data-testid="admin-app-filters" className="no-scrollbar -mx-4 flex gap-3 overflow-x-auto px-4 py-4" role="group" aria-label={t('adminApplications.filterLabel')}>
          {filters.map((item) => (
            <button
              key={item.value}
              type="button"
              aria-pressed={filter === item.value}
              onClick={() => setFilter(item.value)}
              className="soft-tab inline-flex min-h-11 shrink-0 items-center rounded-full px-4 text-sm"
            >
              {item.label}
            </button>
          ))}
        </div>
        <button type="button" onClick={() => void loadApplications(filter)} className="btn btn-secondary btn-sm" disabled={loading}>
          <RefreshCw aria-hidden="true" size={14} strokeWidth={1.5} />
          {t('common.retry')}
        </button>
      </div>

      {notice ? <Alert variant="success" className="mb-4">{notice}</Alert> : null}
      {error ? (
        <Alert
          variant="error"
          className="mb-4"
          action={
            <button type="button" onClick={() => void loadApplications(filter)} className="btn btn-secondary btn-sm">
              {t('common.retry')}
            </button>
          }
        >
          {error}
        </Alert>
      ) : null}

      {loading && applications.length === 0 ? (
        <div className="card-hairline rounded-[20px] p-5 text-sm text-fg-secondary">
          <Spinner className="mr-2 text-fg-tertiary" />
          {t('common.loading')}
        </div>
      ) : null}

      {!loading && !error && applications.length === 0 ? (
        <div className="card-hairline rounded-[20px] p-5 text-sm text-fg-secondary">{t('adminApplications.empty')}</div>
      ) : null}

      <div className="grid gap-4">
        {applications.map((item) => (
          <article key={item.id} className="card-hairline rounded-[20px] p-5">
            <div className="flex flex-wrap items-center gap-3">
              <span className={`chip ${applicationStatusClass(item.status)}`}>{t(applicationStatusKey(item.status))}</span>
              <span className="chip chip-tint-purple">{t(identityTypeKey(item.identity_type))}</span>
              <span className="ml-auto text-xs text-fg-tertiary">
                {t('adminApplications.submittedAt')}：{formatDate(item.created_at)}
              </span>
            </div>

            <h2 className="mt-3 text-lg font-medium text-fg">{item.real_name}</h2>
            <p className="mt-0.5 break-all text-xs text-fg-secondary">
              {item.user_email}
              {item.user_nickname ? ` · ${item.user_nickname}` : ''}
            </p>

            <dl className="mt-4 grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
              <div>
                <dt className="text-xs text-fg-tertiary">{t('adminApplications.contact')}</dt>
                <dd className="mt-0.5 break-all text-fg">{item.contact_email}</dd>
              </div>
              <div>
                <dt className="text-xs text-fg-tertiary">{t('apply.organization')}</dt>
                <dd className="mt-0.5 text-fg">
                  {item.organization} · {item.department}
                </dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="text-xs text-fg-tertiary">{t('adminApplications.series')}</dt>
                <dd className="mt-0.5 text-fg">{seriesLabel(item.requested_series)}</dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="text-xs text-fg-tertiary">{t('adminApplications.education')}</dt>
                <dd className="mt-0.5 whitespace-pre-wrap break-words text-fg-secondary">{item.education_info}</dd>
              </div>
              <div className="sm:col-span-2">
                <dt className="text-xs text-fg-tertiary">{t('adminApplications.reason')}</dt>
                <dd className="mt-0.5 whitespace-pre-wrap break-words text-fg-secondary">{item.reason}</dd>
              </div>
              {item.status !== 'pending' ? (
                <>
                  <div className="sm:col-span-2">
                    <dt className="text-xs text-fg-tertiary">{t('adminApplications.reviewNote')}</dt>
                    <dd className="mt-0.5 whitespace-pre-wrap break-words text-fg-secondary">
                      {item.review_note || t('apply.reviewNoteEmpty')}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-fg-tertiary">{t('adminApplications.deliveryMode')}</dt>
                    <dd className="mt-0.5 text-fg">
                      {item.delivery_mode
                        ? item.delivery_mode === 'email'
                          ? t('apply.deliveryEmail')
                          : t('apply.deliveryAccount')
                        : '—'}
                    </dd>
                  </div>
                  {item.reviewed_at ? (
                    <div>
                      <dt className="text-xs text-fg-tertiary">{t('apply.reviewedAt')}</dt>
                      <dd className="mt-0.5 text-fg">{formatDate(item.reviewed_at)}</dd>
                    </div>
                  ) : null}
                </>
              ) : null}
            </dl>

            {item.status === 'pending' ? (
              <div className="mt-4 flex flex-col gap-3 sm:flex-row">
                <button type="button" onClick={() => openReview(item, 'approve')} className="btn btn-primary btn-sm">
                  <Check aria-hidden="true" size={15} strokeWidth={1.5} />
                  {t('adminApplications.approve')}
                </button>
                <button type="button" onClick={() => openReview(item, 'reject')} className="btn btn-secondary btn-sm">
                  <X aria-hidden="true" size={15} strokeWidth={1.5} />
                  {t('adminApplications.reject')}
                </button>
              </div>
            ) : null}
          </article>
        ))}
      </div>

      <Modal
        open={reviewMode !== null && !!target}
        onClose={closeReview}
        title={reviewMode === 'reject' ? t('adminApplications.rejectTitle') : t('adminApplications.approveTitle')}
        description={reviewMode === 'reject' ? t('adminApplications.rejectDesc') : t('adminApplications.approveDesc')}
        footer={
          <>
            <button type="button" onClick={closeReview} className="btn btn-secondary" disabled={submitting}>
              {t('common.cancel')}
            </button>
            {reviewMode === 'reject' ? (
              <button type="button" onClick={() => void handleReject()} className="btn btn-primary min-h-12 px-6 text-[15px]" disabled={submitting}>
                {submitting ? (
                  <>
                    <Spinner />
                    {t('common.saving')}
                  </>
                ) : (
                  t('adminApplications.reject')
                )}
              </button>
            ) : (
              <button type="button" onClick={() => void handleApprove()} className="btn btn-primary min-h-12 px-6 text-[15px]" disabled={submitting}>
                {submitting ? (
                  <>
                    <Spinner />
                    {t('common.saving')}
                  </>
                ) : (
                  t('adminApplications.approve')
                )}
              </button>
            )}
          </>
        }
      >
        {target ? (
          <div className="space-y-4">
            <div className="soft-flat rounded-2xl p-3 text-sm">
              <p className="font-medium text-fg">{target.real_name}</p>
              <p className="mt-0.5 break-all text-xs text-fg-secondary">
                {target.contact_email} · {target.organization} · {target.department}
              </p>
            </div>

            {reviewMode === 'approve' ? (
              <>
                <div>
                  <label htmlFor="approve-pass-id" className="field-label">
                    {t('adminApplications.selectPass')}
                  </label>
                  {loadingPasses ? (
                    <p className="text-sm text-fg-secondary">
                      <Spinner className="mr-2 text-fg-tertiary" />
                      {t('adminApplications.loadingPasses')}
                    </p>
                  ) : passLoadError ? (
                    <Alert
                      variant="error"
                      action={
                        <button type="button" onClick={() => void loadUnusedPasses()} className="btn btn-secondary btn-sm">
                          {t('common.retry')}
                        </button>
                      }
                    >
                      {passLoadError}
                    </Alert>
                  ) : unusedPasses.length === 0 ? (
                    <Alert variant="warning">{t('adminApplications.noUnusedPasses')}</Alert>
                  ) : (
                    <select
                      id="approve-pass-id"
                      value={selectedPassId}
                      onChange={(event) => setSelectedPassId(event.target.value)}
                      className="field"
                      disabled={submitting}
                    >
                      <option value="">{t('adminApplications.selectPassPlaceholder')}</option>
                      {unusedPasses.map((pass) => (
                        <option key={pass.id} value={pass.id}>
                          {t('adminApplications.passOption', {
                            masked: pass.masked_pass,
                            ticket: ticketLabel(pass.ticket_type),
                            hours: pass.duration_hours,
                          })}
                        </option>
                      ))}
                    </select>
                  )}
                </div>

                <div>
                  <p className="field-label">{t('adminApplications.deliveryMode')}</p>
                  <div className="grid gap-3 sm:grid-cols-2" role="group" aria-label={t('adminApplications.deliveryMode')}>
                    <button
                      id="approve-delivery-email"
                      type="button"
                      aria-pressed={deliveryMode === 'email'}
                      onClick={() => setDeliveryMode('email')}
                      disabled={submitting}
                      className="soft-choice inline-flex min-h-11 items-center justify-center rounded-2xl px-3 py-2 text-left text-xs leading-snug disabled:opacity-50"
                    >
                      {t('adminApplications.deliveryEmail')}
                    </button>
                    <button
                      id="approve-delivery-account"
                      type="button"
                      aria-pressed={deliveryMode === 'account'}
                      onClick={() => setDeliveryMode('account')}
                      disabled={submitting}
                      className="soft-choice inline-flex min-h-11 items-center justify-center rounded-2xl px-3 py-2 text-left text-xs leading-snug disabled:opacity-50"
                    >
                      {t('adminApplications.deliveryAccount')}
                    </button>
                  </div>
                </div>

                <div>
                  <label htmlFor="approve-note" className="field-label">
                    {t('adminApplications.note')}
                  </label>
                  <textarea
                    id="approve-note"
                    value={note}
                    onChange={(event) => setNote(event.target.value)}
                    placeholder={t('adminApplications.notePlaceholder')}
                    className="field"
                    rows={2}
                    maxLength={500}
                    disabled={submitting}
                  />
                </div>
              </>
            ) : (
              <div>
                <label htmlFor="reject-reason" className="field-label">
                  {t('adminApplications.rejectReason')} <span className="text-fg-tertiary">({t('common.required')})</span>
                </label>
                <textarea
                  id="reject-reason"
                  value={rejectReason}
                  onChange={(event) => setRejectReason(event.target.value)}
                  placeholder={t('adminApplications.rejectReasonPlaceholder')}
                  className="field"
                  rows={3}
                  maxLength={1000}
                  disabled={submitting}
                />
              </div>
            )}

            {reviewError ? <Alert variant="error">{reviewError}</Alert> : null}
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
