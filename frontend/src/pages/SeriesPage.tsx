import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, RefreshCw } from 'lucide-react';
import { api } from '../lib/api/endpoints';
import type { ModelVersion } from '../lib/api/types';
import { SERIES, isSeriesSlug } from '../lib/constants/series';
import { useI18n } from '../lib/i18n/I18nContext';
import { localizedModelDescription, localizedModelName, modelsForSeries } from '../lib/models';
import { MoodOrb } from '../components/MoodOrb';
import { AccessChip, SeriesChip, StatusChip } from '../components/ModelBadges';
import { Alert } from '../components/ui/Alert';
import { ModelAction } from '../components/ModelAction';
import { Spinner } from '../components/ui/Spinner';
import type { TranslationKey } from '../lib/i18n/translations';

const MODALITY_KEYS: Record<string, TranslationKey> = {
  text: 'seriesPage.modeText',
  audio: 'seriesPage.modeAudio',
  video: 'seriesPage.modeVideo',
};

function modalityLabel(value: string, t: (key: TranslationKey) => string): string {
  const key = MODALITY_KEYS[value];
  return key ? t(key) : value;
}

export function SeriesPage() {
  const { series: seriesParam } = useParams<{ series: string }>();
  const slug = seriesParam?.toLowerCase();
  const validSeries = isSeriesSlug(slug);
  const series = validSeries ? SERIES[slug] : null;
  const { t, locale, isZh } = useI18n();

  const [models, setModels] = useState<ModelVersion[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setModels(await api.models.list());
    } catch {
      setError(t('errors.network'));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slug]);

  const seriesModels = useMemo(() => (validSeries ? modelsForSeries(models, slug) : []), [models, slug, validSeries]);

  if (!series) {
    return (
      <section className="mx-auto flex w-full max-w-2xl flex-col items-center px-4 py-24 text-center md:px-6">
        <h1 className="text-2xl font-semibold text-fg">{t('common.pageNotFound')}</h1>
        <p className="mt-3 text-sm text-fg-secondary">{t('common.pageNotFoundDesc')}</p>
        <Link to="/" className="btn btn-primary mt-6">
          {t('common.goHome')}
        </Link>
      </section>
    );
  }

  return (
    <div className="mx-auto w-full max-w-6xl px-4 pb-8 pt-6 md:px-6 md:pt-10">
      <Link to="/" className="btn btn-ghost -ml-2 min-h-11 px-3 text-sm">
        <ArrowLeft aria-hidden="true" size={16} strokeWidth={1.5} />
        {t('seriesPage.backHome')}
      </Link>

      <section className="glass-card relative mt-4 rounded-[24px] p-5 md:rounded-[28px] md:p-10">
        <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden rounded-[24px] md:rounded-[28px]">
          <div
            className="pointer-events-none absolute -right-20 -top-24 h-80 w-80 rounded-full opacity-70 blur-3xl"
            style={{ background: `radial-gradient(circle, ${series.colorStart} 0%, ${series.colorEnd} 46%, transparent 72%)` }}
          />
        </div>
        <div className="relative grid items-center gap-6 md:grid-cols-[0.8fr_1.2fr] md:gap-10">
          <div className="flex justify-center">
            <MoodOrb
              colorStart={series.colorStart}
              colorEnd={series.colorEnd}
              size="clamp(170px, 38vw, 260px)"
              label={`${series.name} Mood Orb`}
            />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-3">
              <p className="text-xs font-medium uppercase tracking-[0.16em] text-fg-tertiary">{t('seriesPage.eyebrow')}</p>
              <SeriesChip slug={series.slug}>{isZh ? series.positionZh : series.positionEn}</SeriesChip>
            </div>
            <h1 className="mt-2 font-serif text-[38px] leading-none text-fg md:text-[54px]">{series.name}</h1>
            <p className="mt-4 text-lg font-medium leading-snug text-fg md:text-[22px]">
              {locale === 'zh-CN' ? series.taglineZh : series.taglineEn}
            </p>
            <p className="mt-1.5 text-sm leading-relaxed text-fg-secondary">
              {locale === 'zh-CN' ? series.taglineEn : series.taglineZh}
            </p>
            <p className="mt-4 text-[15px] leading-relaxed text-fg-secondary">
              {isZh ? series.visualZh : series.visualEn}
            </p>
          </div>
        </div>
      </section>

      <section className="mt-10">
        <div className="mb-4 flex items-center justify-between gap-4">
          <h2 className="text-xl font-medium text-fg md:text-2xl">{t('seriesPage.modelList')}</h2>
          {loading ? <Spinner className="text-fg-tertiary" /> : null}
        </div>

        {error ? (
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
        ) : null}

        {!error && !loading && seriesModels.length === 0 ? (
          <div className="card-hairline rounded-[20px] p-6 md:p-8">
            <h3 className="text-lg font-medium text-fg">{t('seriesPage.noModels')}</h3>
            <p className="mt-2 text-sm text-fg-secondary">{t('seriesPage.noModelsDesc')}</p>
          </div>
        ) : null}

        {!error && seriesModels.length > 0 ? (
          <div className="grid gap-4 md:grid-cols-2">
            {seriesModels.map((model) => (
              <article key={model.id} className="card-hairline flex flex-col rounded-[20px] p-5 md:p-6">
                <div className="flex flex-wrap items-center gap-3">
                  <StatusChip status={model.status} />
                  <AccessChip accessType={model.access_type} />
                </div>
                <h3 className="mt-3 text-lg font-medium leading-snug text-fg">{localizedModelName(model, locale)}</h3>
                <p className="mt-1 font-mono text-xs text-fg-tertiary">
                  {model.model_key}
                  {model.version_tag ? ` · v${model.version_tag}` : ''}
                </p>
                {localizedModelDescription(model, locale) ? (
                  <p className="mt-3 text-sm leading-relaxed text-fg-secondary">{localizedModelDescription(model, locale)}</p>
                ) : null}

                <div className="mt-4 flex flex-wrap gap-x-6 gap-y-3 text-xs text-fg-tertiary">
                  {model.input_modalities?.length ? (
                    <div className="flex flex-wrap items-center gap-3">
                      <span className="font-medium text-fg-secondary">{t('seriesPage.inputModes')}</span>
                      {model.input_modalities.map((item) => (
                        <span key={item} className="chip chip-outline">
                          {modalityLabel(item, t)}
                        </span>
                      ))}
                    </div>
                  ) : null}
                  {model.output_modalities?.length ? (
                    <div className="flex flex-wrap items-center gap-3">
                      <span className="font-medium text-fg-secondary">{t('seriesPage.outputModes')}</span>
                      {model.output_modalities.map((item) => (
                        <span key={item} className="chip chip-outline">
                          {modalityLabel(item, t)}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </div>

                <div className="mt-auto pt-5">
                  <div className="space-y-2">
                    <ModelAction model={model} className="w-full sm:w-auto" />
                    {model.status === 'maintenance' ? (
                      <p className="text-xs text-fg-tertiary">{t('seriesPage.maintenanceNote')}</p>
                    ) : null}
                  </div>
                </div>
              </article>
            ))}
          </div>
        ) : null}
      </section>

      <section className="card-hairline mt-8 rounded-[20px] p-5 md:p-7">
        <h2 className="text-lg font-medium text-fg">{t('seriesPage.subscribeTitle')}</h2>
        <p className="mt-1.5 text-sm leading-relaxed text-fg-secondary">{t('seriesPage.subscribeDesc')}</p>
        <SubscribeForm slug={slug ?? ''} />
      </section>
    </div>
  );
}

function SubscribeForm({ slug }: { slug: string }) {
  const { t, locale } = useI18n();
  const [email, setEmail] = useState('');
  const [status, setStatus] = useState<'idle' | 'submitting' | 'success' | 'error' | 'invalid'>('idle');

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    const trimmed = email.trim();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)) {
      setStatus('invalid');
      return;
    }
    setStatus('submitting');
    try {
      await api.series.subscribe(slug, trimmed, locale);
      setStatus('success');
    } catch {
      setStatus('error');
    }
  };

  return (
    <form onSubmit={handleSubmit} className="mt-5 max-w-md space-y-3" noValidate>
      <label htmlFor="series-subscribe-email" className="field-label">
        {t('auth.email')}
      </label>
      <div className="flex flex-col gap-3 sm:flex-row">
        <input
          id="series-subscribe-email"
          type="email"
          inputMode="email"
          autoComplete="email"
          value={email}
          onChange={(event) => {
            setEmail(event.target.value);
            if (status !== 'idle') setStatus('idle');
          }}
          placeholder={t('seriesPage.emailPlaceholder')}
          className="field flex-1"
          disabled={status === 'submitting'}
        />
        <button type="submit" className="btn btn-primary shrink-0" disabled={status === 'submitting' || status === 'success'}>
          {status === 'submitting' ? t('seriesPage.subscribing') : t('seriesPage.subscribe')}
        </button>
      </div>
      <p className="field-hint">{t('seriesPage.subscribeDesc')}</p>
      {status === 'invalid' ? <Alert variant="warning">{t('seriesPage.invalidEmail')}</Alert> : null}
      {status === 'error' ? <Alert variant="error">{t('seriesPage.subscribeError')}</Alert> : null}
      {status === 'success' ? <Alert variant="success">{t('seriesPage.subscribed')}</Alert> : null}
    </form>
  );
}
