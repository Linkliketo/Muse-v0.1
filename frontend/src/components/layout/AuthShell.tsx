import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Check } from 'lucide-react';
import { useI18n } from '../../lib/i18n/I18nContext';
import { SERIES } from '../../lib/constants/series';
import { MoodOrb } from '../MoodOrb';

export function AuthShell({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle: string;
  children: ReactNode;
}) {
  const { t } = useI18n();
  const points = [t('auth.brandPoint1'), t('auth.brandPoint2'), t('auth.brandPoint3')];
  return (
    <div className="mx-auto grid w-full max-w-6xl gap-8 px-4 py-8 md:px-6 md:py-12 lg:grid-cols-[0.95fr_1.05fr] lg:items-stretch lg:gap-12 lg:py-16">
      <aside className="glass-card relative hidden overflow-hidden rounded-[28px] p-10 lg:flex lg:flex-col lg:justify-between">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -left-16 -top-20 h-80 w-80 rounded-full opacity-70 blur-3xl"
          style={{ background: 'radial-gradient(circle, #F2AFCB 0%, #FCE5EF 46%, transparent 72%)' }}
        />
        <div className="relative max-w-sm">
          <p className="text-xs font-medium uppercase tracking-[0.16em] text-fg-tertiary">Sentiluna</p>
          <h2 className="mt-3 text-[34px] font-medium leading-tight tracking-[-0.02em] text-fg">{t('auth.brandPitch')}</h2>
          <p className="mt-3 font-serif text-sm italic leading-relaxed text-fg-secondary">{t('home.sloganEn')}</p>
        </div>
        <div className="relative my-8 flex justify-center">
          <MoodOrb colorStart={SERIES.muse.colorStart} colorEnd={SERIES.muse.colorEnd} size="clamp(200px, 24vw, 300px)" />
        </div>
        <ul className="relative space-y-3">
          {points.map((point) => (
            <li key={point} className="flex items-start gap-2.5 text-sm leading-relaxed text-fg-secondary">
              <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-subtle text-fg">
                <Check aria-hidden="true" size={13} strokeWidth={1.75} />
              </span>
              {point}
            </li>
          ))}
        </ul>
      </aside>

      <section className="flex flex-col justify-center">
        <div className="mb-6 flex items-center justify-between gap-4">
          <div className="flex items-center gap-2.5 lg:hidden">
            <MoodOrb colorStart={SERIES.muse.colorStart} colorEnd={SERIES.muse.colorEnd} size={36} interactive={false} />
            <span className="font-serif text-xl text-fg">Sentiluna</span>
          </div>
          <Link to="/" className="btn btn-ghost ml-auto min-h-11 px-3 text-sm">
            {t('auth.backHome')}
          </Link>
        </div>

        <div className="card-hairline rounded-[24px] p-5 sm:p-7 md:p-8">
          <h1 className="text-[26px] font-medium leading-tight tracking-[-0.02em] text-fg md:text-[32px]">{title}</h1>
          <p className="mt-2 text-sm leading-relaxed text-fg-secondary">{subtitle}</p>
          <div className="mt-6">{children}</div>
        </div>
      </section>
    </div>
  );
}
