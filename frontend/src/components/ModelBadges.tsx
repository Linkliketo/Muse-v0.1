import { useI18n } from '../lib/i18n/I18nContext';
import type { AccessType, ModelStatus } from '../lib/constants/series';
import { cn } from '../lib/cn';

const STATUS_STYLE: Record<ModelStatus, string> = {
  draft: 'chip-neutral',
  internal: 'chip-neutral',
  canary: 'chip-lavender',
  trial: 'chip-green',
  released: 'chip-green',
  maintenance: 'chip-amber',
  archived: 'chip-neutral',
};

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
  return <span className={cn('chip', accessType === 'free' ? 'chip-green' : 'chip-lavender', className)}>{label}</span>;
}
