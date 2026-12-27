import type { ReactNode } from 'react';
import { useI18n } from '../lib/i18n/I18nContext';
import type { AccessType, ModelStatus, SeriesSlug } from '../lib/constants/series';
import { cn } from '../lib/cn';

// §7 pastel status/access palette: opened/available states use low-saturation tints,
// ink/dark is reserved for refusal/unavailable states (maintenance, archived). No red/green.
const STATUS_STYLE: Record<ModelStatus, string> = {
  draft: 'chip-tint-purple',
  internal: 'chip-tint-purple',
  canary: 'chip-tint-blue',
  trial: 'chip-tint-blue',
  released: 'chip-tint-cyan',
  maintenance: 'chip-reject',
  archived: 'chip-reject',
};

const SERIES_TINT: Record<SeriesSlug, string> = {
  mirror: 'chip-tint-blue',
  muse: 'chip-tint-pink',
  mind: 'chip-tint-purple',
  sense: 'chip-tint-cyan',
  world: 'chip-tint-yellow',
};

export function SeriesChip({
  slug,
  children,
  className,
}: {
  slug: SeriesSlug;
  children: ReactNode;
  className?: string;
}) {
  return <span className={cn('chip', SERIES_TINT[slug], className)}>{children}</span>;
}

export function StatusChip({ status, className }: { status: ModelStatus; className?: string }) {
  const { t } = useI18n();
  return (
    <span className={cn('chip', STATUS_STYLE[status], className)}>
      <span aria-hidden="true" className="inline-block h-1.5 w-1.5 rounded-full bg-current opacity-70" />
      {t(`modelStatus.${status}`)}
    </span>
  );
}

export function AccessChip({
  accessType,
  short = false,
  className,
}: {
  accessType: AccessType;
  short?: boolean;
  className?: string;
}) {
  const { t } = useI18n();
  const label = short
    ? accessType === 'free'
      ? t('access.freeShort')
      : t('access.passShort')
    : accessType === 'free'
      ? t('access.free')
      : t('access.passRequired');
  return <span className={cn('chip', accessType === 'free' ? 'chip-tint-yellow' : 'chip-tint-pink', className)}>{label}</span>;
}
