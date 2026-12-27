import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, RefreshCw } from 'lucide-react';
import { api } from '../lib/api/endpoints';
import type { ModelVersion } from '../lib/api/types';
import {
  SERIES,
  SERIES_LIST,
  TIER_LABEL,
  TIER_ORDER,
  type SeriesSlug,
} from '../lib/constants/series';
import { useI18n } from '../lib/i18n/I18nContext';
import { localizedModelDescription, localizedModelName, modelsForSeries, pickFeaturedModel } from '../lib/models';
import { cn } from '../lib/cn';
import { MoodOrb } from '../components/MoodOrb';
import { AccessChip, StatusChip } from '../components/ModelBadges';
import { Spinner } from '../components/ui/Spinner';
import { Alert } from '../components/ui/Alert';

function SeriesCta({
  slug,
  model,
  className,
  fullWidth,
}: {
  slug: SeriesSlug;
  model?: ModelVersion;
  className?: string;
  fullWidth?: boolean;
}) {
  const { t } = useI18n();
  const base = cn(fullWidth && 'w-full', className);

  if (!model) {
    return (
      <Link to={`/models/${slug}`} className={cn('btn btn-secondary', base)}>
        {t('home.viewSeries')}
      </Link>
    );
  }
  if (model.status === 'maintenance') {
    return (
      <button type="button" disabled className={cn('btn btn-primary', base)}>
        {t('modelStatus.maintenance')}
      </button>
    );
  }
  if (model.access_type === 'free') {
    return (
      <Link to="/muse" className={cn('btn btn-primary', base)}>
        {t('home.tryNow')}
        <ArrowRight aria-hidden="true" size={16} strokeWidth={1.5} />
      </Link>
    );
  }
  return (
    <Link to="/redeem" className={cn('btn btn-primary', base)}>
      {t('home.redeemPass')}
    </Link>
  );
}

export function HomePage() {
  const { t, locale, isZh } = useI18n();
  const [selected, setSelected] = useState<SeriesSlug>('muse');
  const [models, setModels] = useState<ModelVersion[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.models.list();
      setModels(list);
    } catch {
      setError(t('errors.network'));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const seriesModels = useMemo(() => modelsForSeries(models, selected), [models, selected]);
  const featured = useMemo(() => pickFeaturedModel(seriesModels), [seriesModels]);
  const currentSeries = SERIES[selected];
  const featuredName = featured ? localizedModelName(featured, locale) : null;

  return (
    <>
      {/* Hero — single visual focus: the Moon Orb + one core slogan */}
      <section className="relative overflow-hidden">
        <div
          aria-hidden="true"
          className="ambient -left-24 top-16 h-72 w-72"
          style={{ background: 'radial-gradient(circle, #F2AFCB 0%, transparent 68%)' }}
        />
        <div
          aria-hidden="true"
          className="ambient -right-16 top-40 h-80 w-80"
          style={{ background: 'radial-gradient(circle, #B39DEE 0%, transparent 68%)' }}
        />
        <div className="relative mx-auto grid w-full max-w-6xl items-center gap-8 px-4 pb-14 pt-8 md:grid-cols-[1.05fr_0.95fr] md:gap-14 md:px-6 md:pb-24 md:pt-20">
          <div className="order-2 text-center md:order-1 md:text-left">
            <div className="mb-5 flex flex-wrap items-center justify-center gap-2 md:justify-start">
              <span className="chip chip-outline">{t('home.heroTagResearch')}</span>
              <span className="chip chip-rose">{t('home.heroTagMuse')}</span>
            </div>
            <h1 className="text-[36px] font-medium leading-[1.12] tracking-[-0.025em] text-fg md:text-[60px]">
              {t('home.heroBefore')}
              <span className={cn('font-serif text-[1.05em] font-normal', !isZh && 'italic')}>{t('home.heroKeyword')}</span>
              {t('home.heroAfter')}
            </h1>
            <p className="mx-auto mt-4 max-w-xl font-serif text-sm italic leading-relaxed text-fg-secondary md:mx-0 md:text-base">
              {t('home.sloganEn')}
            </p>
            <p className="mx-auto mt-5 max-w-xl text-[15px] leading-relaxed text-fg-secondary md:mx-0 md:text-base">
              {t('home.heroLede')}
            </p>
            <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-center md:justify-start">
              <Link to="/muse" className="btn btn-primary min-h-12 px-6 text-[15px] sm:w-auto">
                {t('home.ctaExperience')}
                <ArrowRight aria-hidden="true" size={16} strokeWidth={1.5} />
              </Link>
              <Link to="/#series" className="btn btn-secondary min-h-12 px-6 text-[15px]">
                {t('home.ctaExplore')}
              </Link>
            </div>
          </div>
          <div className="order-1 flex justify-center md:order-2 md:justify-end">
            <div className="relative">
              <div
                aria-hidden="true"
                className="absolute inset-8 rounded-full opacity-70 blur-3xl"
                style={{ background: 'radial-gradient(circle, #F2AFCB 0%, #FCE5EF 50%, transparent 74%)' }}
              />
              <MoodOrb
                colorStart={SERIES.muse.colorStart}
                colorEnd={SERIES.muse.colorEnd}
                size="clamp(220px, 54vw, 420px)"
                label={isZh ? 'Sentiluna 月光流光球' : 'Sentiluna moon mood orb'}
                className="relative"
              />
            </div>
          </div>
        </div>
      </section>

      {/* Five series tabs + exactly one full-width card at a time */}
      <section id="series" className="scroll-mt-20 py-12 md:py-20">
        <div className="mx-auto w-full max-w-6xl px-4 md:px-6">
          <div className="mb-8 max-w-2xl md:mb-10">
            <p className="text-xs font-medium uppercase tracking-[0.16em] text-fg-tertiary">{t('home.seriesEyebrow')}</p>
            <h2 className="mt-2 text-[26px] font-medium leading-tight tracking-[-0.02em] text-fg md:text-[38px]">
              {t('home.seriesTitle')}
            </h2>
            <p className="mt-3 text-[15px] leading-relaxed text-fg-secondary">{t('home.seriesSubtitle')}</p>
          </div>

          <div className="glass-card relative overflow-hidden rounded-[24px] p-4 md:rounded-[28px] md:p-8">
            <div
              aria-hidden="true"
              className="pointer-events-none absolute -right-16 -top-20 h-72 w-72 rounded-full opacity-60 blur-3xl transition-colors duration-700"
              style={{
                background: `radial-gradient(circle, ${currentSeries.colorStart} 0%, ${currentSeries.colorEnd} 46%, transparent 72%)`,
              }}
            />

            <div className="relative">
              <div className="relative mb-5 md:mb-7">
                <div
                  role="tablist"
                  aria-label={t('home.seriesEyebrow')}
                  className="tab-scroll no-scrollbar -mx-1 flex gap-1 overflow-x-auto px-1 pb-1 md:mx-0 md:justify-center md:px-0"
                  style={{ WebkitMaskImage: 'linear-gradient(to right, #000 88%, transparent 100%)', maskImage: 'linear-gradient(to right, #000 88%, transparent 100%)' }}
                >
                  {SERIES_LIST.map((series) => {
                    const active = selected === series.slug;
                    return (
                      <button
                        key={series.slug}
                        type="button"
                        role="tab"
                        id={`series-tab-${series.slug}`}
                        aria-selected={active}
                        aria-controls={`series-panel-${series.slug}`}
                        onClick={() => setSelected(series.slug)}
                        className={cn(
                          'inline-flex min-h-11 shrink-0 items-center gap-2 rounded-full px-4 text-sm font-medium transition-all duration-200',
                          active
                            ? 'bg-[var(--bg-surface-solid)] text-fg shadow-[0_2px_12px_rgba(28,35,70,0.08)]'
                            : 'text-fg-secondary hover:text-fg',
                        )}
                      >
                        <span
                          aria-hidden="true"
                          className="inline-block h-2.5 w-2.5 rounded-full"
                          style={{ background: `linear-gradient(135deg, ${series.colorStart}, ${series.colorEnd})` }}
                        />
                        {series.name}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div
                key={selected}
                id={`series-panel-${selected}`}
                role="tabpanel"
                aria-labelledby={`series-tab-${selected}`}
                className="animate-fade-up grid items-center gap-6 md:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)] md:gap-10"
              >
                <div className="flex justify-center">
                  <div className="relative">
                    <div
                      aria-hidden="true"
                      className="absolute inset-10 rounded-full opacity-80 blur-3xl"
                      style={{ background: `radial-gradient(circle, ${currentSeries.colorStart} 0%, ${currentSeries.colorEnd} 52%, transparent 74%)` }}
                    />
                    <MoodOrb
                      colorStart={currentSeries.colorStart}
                      colorEnd={currentSeries.colorEnd}
                      size="clamp(170px, 42vw, 280px)"
                      label={`${currentSeries.name} Mood Orb`}
                      className="relative"
                    />
                  </div>
                </div>

                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="chip chip-neutral">{isZh ? currentSeries.positionZh : currentSeries.positionEn}</span>
                    {featured ? <StatusChip status={featured.status} /> : null}
                    {featured ? <AccessChip accessType={featured.access_type} /> : <span className="chip chip-neutral">{t('common.comingSoon')}</span>}
                  </div>

                  <h3 className="mt-3 font-serif text-[30px] leading-none text-fg md:text-[40px]">{currentSeries.name}</h3>

                  {featured ? (
                    <p className="mt-4 text-[19px] font-medium leading-[1.4] text-fg md:text-[22px]">
                      {locale === 'zh-CN' ? currentSeries.taglineZh : currentSeries.taglineEn}
                    </p>
                  ) : (
                    <p className="mt-4 text-[19px] font-medium leading-[1.4] text-fg md:text-[22px]">
                      {locale === 'zh-CN' ? currentSeries.taglineZh : currentSeries.taglineEn}
                    </p>
                  )}
                  <p className="mt-2 text-sm leading-relaxed text-fg-secondary">
                    {locale === 'zh-CN' ? currentSeries.taglineEn : currentSeries.taglineZh}
                  </p>
                  <p className="mt-4 text-[15px] leading-relaxed text-fg-secondary">
                    {isZh ? currentSeries.visualZh : currentSeries.visualEn}
                  </p>

                  {featured ? (
                    <div className="mt-5 flex flex-wrap items-center gap-2 text-sm text-fg-secondary">
                      <span className="text-fg">{featuredName}</span>
                      <span aria-hidden="true" className="text-fg-tertiary">
                        ·
                      </span>
                      <span className="font-mono text-xs">{featured.model_key}</span>
                      {featured.version_tag ? (
                        <>
                          <span aria-hidden="true" className="text-fg-tertiary">
                            ·
                          </span>
                          <span className="font-mono text-xs">v{featured.version_tag}</span>
                        </>
                      ) : null}
                    </div>
                  ) : null}

                  <div className="mt-6 flex flex-col gap-2 sm:flex-row sm:items-center">
                    <SeriesCta slug={selected} model={featured} className="min-h-12 px-6 text-[15px]" />
                    {featured ? (
                      <Link to={`/models/${selected}`} className="btn btn-secondary min-h-12 px-5 text-[15px]">
                        {t('home.viewSeries')}
                      </Link>
                    ) : null}
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* Model version cards for the selected series */}
          <div className="mt-8 md:mt-10">
            <div className="mb-4 flex items-center justify-between gap-4">
              <h3 className="text-lg font-medium text-fg">
                {featured ? t('home.modelsTitle', { series: currentSeries.name }) : t('home.modelsTitleEmpty', { series: currentSeries.name })}
              </h3>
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
              <div className="card-hairline animate-fade-up flex flex-col items-start gap-2 rounded-[20px] px-5 py-6 sm:flex-row sm:items-center sm:justify-between">
                <p className="text-sm text-fg-secondary">{t('home.modelsEmpty')}</p>
                <Link to={`/models/${selected}`} className="btn btn-secondary btn-sm">
                  {t('seriesPage.subscribe')}
                </Link>
              </div>
            ) : null}

            {!error && seriesModels.length > 0 ? (
              <div key={`models-${selected}`} className="animate-fade-up grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {seriesModels.map((model) => (
                  <article key={model.id} className="card-hairline flex flex-col rounded-[20px] p-5 transition-transform duration-200 hover:-translate-y-0.5">
                    <div className="mb-3 flex flex-wrap items-center gap-2">
                      <StatusChip status={model.status} />
                    </div>
                    <h4 className="text-base font-medium leading-snug text-fg">{localizedModelName(model, locale)}</h4>
                    <p className="mt-1 font-mono text-xs text-fg-tertiary">
                      {model.model_key}
                      {model.version_tag ? ` · v${model.version_tag}` : ''}
                    </p>
                    {localizedModelDescription(model, locale) ? (
                      <p className="mt-3 flex-1 text-sm leading-relaxed text-fg-secondary">
                        {localizedModelDescription(model, locale)}
                      </p>
                    ) : (
                      <div className="flex-1" />
                    )}
                    <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
                      <AccessChip accessType={model.access_type} />
                      <div className="flex items-center gap-1">
                        <Link to="/muse" className="btn btn-primary btn-sm">
                          {model.status === 'maintenance'
                            ? t('modelStatus.maintenance')
                            : model.access_type === 'free'
                              ? t('home.tryNow')
                              : t('home.redeemPass')}
                        </Link>
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            ) : null}
          </div>
        </div>
      </section>

      {/* Ecosystem diagram */}
      <section className="py-12 md:py-20">
        <div className="mx-auto w-full max-w-6xl px-4 md:px-6">
          <div className="mb-8 max-w-2xl">
            <p className="text-xs font-medium uppercase tracking-[0.16em] text-fg-tertiary">{t('home.ecosystemEyebrow')}</p>
            <h2 className="mt-2 text-[26px] font-medium leading-tight tracking-[-0.02em] text-fg md:text-[38px]">
              {t('home.ecosystemTitle')}
            </h2>
            <p className="mt-3 text-[15px] leading-relaxed text-fg-secondary">{t('home.ecosystemSubtitle')}</p>
          </div>

          <div className="grid gap-3 md:grid-cols-[1fr_auto_1fr_auto_1fr] md:items-stretch">
            <EcosystemNode slug="sense" title={t('home.ecosystemSense')} desc={t('home.ecosystemSenseDesc')} />
            <FlowArrow />
            <EcosystemNode slug="mind" title={t('home.ecosystemMind')} desc={t('home.ecosystemMindDesc')} />
            <FlowArrow />
            <EcosystemNode slug="world" title={t('home.ecosystemWorld')} desc={t('home.ecosystemWorldDesc')} />
          </div>
          <div className="mx-auto my-5 h-8 w-px bg-hairline" aria-hidden="true" />
          <div className="grid gap-3 md:grid-cols-2">
            <EcosystemNode slug="mirror" title={t('home.ecosystemMirror')} desc={t('home.ecosystemMirrorDesc')} />
            <EcosystemNode slug="muse" title={t('home.ecosystemMuse')} desc={t('home.ecosystemMuseDesc')} />
          </div>
        </div>
      </section>

      {/* Tier ladder */}
      <section className="py-10 md:py-14">
        <div className="mx-auto w-full max-w-6xl px-4 md:px-6">
          <div className="card-hairline rounded-[24px] p-5 md:p-8">
            <div className="mb-6 flex flex-col gap-1 md:flex-row md:items-end md:justify-between">
              <div>
                <p className="text-xs font-medium uppercase tracking-[0.16em] text-fg-tertiary">{t('home.demoEyebrow')}</p>
                <h2 className="mt-1 text-xl font-medium text-fg md:text-2xl">{t('home.tiersTitle')}</h2>
              </div>
              <p className="text-sm text-fg-secondary">{t('home.tiersSubtitle')}</p>
            </div>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {TIER_ORDER.map((tier, index) => (
                <div key={tier} className="rounded-2xl border border-hairline px-4 py-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs uppercase tracking-wide text-fg-secondary">{tier}</span>
                    <span className="font-mono text-[11px] text-fg-tertiary">{tier === 'rivus' ? '01' : tier === 'flumen' ? '02' : tier === 'lacus' ? '03' : '04'}</span>
                  </div>
                  <p className="mt-1 text-sm font-medium text-fg">{TIER_LABEL[tier][isZh ? 'zh' : 'en']}</p>
                  <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-subtle">
                    <div
                      className="h-full rounded-full"
                      style={{
                        width: `${(index + 1) * 25}%`,
                        background: `linear-gradient(90deg, ${SERIES[SERIES_LIST[Math.min(index, 4)].slug].colorStart}, ${SERIES[SERIES_LIST[Math.min(index, 4)].slug].colorEnd})`,
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* Launch demo strip */}
      <section className="py-12 md:py-20">
        <div className="mx-auto w-full max-w-6xl px-4 md:px-6">
          <div className="glass-card relative overflow-hidden rounded-[24px] p-6 md:rounded-[28px] md:p-10">
            <div
              aria-hidden="true"
              className="pointer-events-none absolute -right-10 -top-24 h-80 w-80 rounded-full opacity-70 blur-3xl"
              style={{ background: 'radial-gradient(circle, #F2AFCB 0%, #FCE5EF 46%, transparent 72%)' }}
            />
            <div className="relative grid items-center gap-8 md:grid-cols-[1.2fr_0.8fr]">
              <div>
                <p className="text-xs font-medium uppercase tracking-[0.16em] text-fg-tertiary">{t('home.demoEyebrow')}</p>
                <h2 className="mt-2 max-w-xl text-[26px] font-medium leading-tight tracking-[-0.02em] text-fg md:text-[36px]">
                  {t('home.demoTitle')}
                </h2>
                <p className="mt-4 max-w-xl text-[15px] leading-relaxed text-fg-secondary">{t('home.demoDesc')}</p>
                <p className="mt-3 max-w-xl text-sm leading-relaxed text-fg-tertiary">{t('home.demoNote')}</p>
                <div className="mt-6 flex flex-wrap gap-2">
                  <Link to="/muse" className="btn btn-primary min-h-12 px-6 text-[15px]">
                    {t('home.demoCta')}
                    <ArrowRight aria-hidden="true" size={16} strokeWidth={1.5} />
                  </Link>
                  <Link to="/muse/personas" className="btn btn-secondary min-h-12 px-5 text-[15px]">
                    {t('nav.personas')}
                  </Link>
                </div>
              </div>
              <div className="hidden justify-center md:flex">
                <MoodOrb colorStart={SERIES.muse.colorStart} colorEnd={SERIES.muse.colorEnd} size="clamp(180px, 24vw, 260px)" />
              </div>
            </div>
          </div>
        </div>
      </section>
    </>
  );
}

function EcosystemNode({ slug, title, desc }: { slug: SeriesSlug; title: string; desc: string }) {
  const series = SERIES[slug];
  return (
    <div className="card-hairline flex items-start gap-3.5 rounded-2xl p-4 md:p-5">
      <span
        aria-hidden="true"
        className="mt-1 inline-block h-9 w-9 shrink-0 rounded-full"
        style={{
          background: `radial-gradient(circle at 35% 30%, #fff 0%, ${series.colorEnd} 38%, ${series.colorStart} 78%)`,
          boxShadow: `0 8px 24px -8px ${series.colorStart}`,
        }}
      />
      <div className="min-w-0">
        <p className="text-xs font-medium uppercase tracking-[0.12em] text-fg-tertiary">{series.name}</p>
        <p className="mt-0.5 text-sm font-medium text-fg">{title}</p>
        <p className="mt-1 text-[13px] leading-relaxed text-fg-secondary">{desc}</p>
      </div>
    </div>
  );
}

function FlowArrow() {
  return (
    <div className="hidden items-center justify-center px-1 text-fg-tertiary md:flex" aria-hidden="true">
      <ArrowRight size={18} strokeWidth={1.5} />
    </div>
  );
}
