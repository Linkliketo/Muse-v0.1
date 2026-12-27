import { useI18n } from '../lib/i18n/I18nContext';
import type { AccessType, ModelStatus } from '../lib/constants/series';
import { cn } from '../lib/cn';

// Monochrome badges: status is conveyed by label + dot, never by red/green/amber semantics.
const STATUS_STYLE: Record<ModelStatus, string> = {
  draft: 'chip-outline',
  internal: 'chip-outline',
  canary: 'chip-neutral',
  trial: 'chip-neutral',
  released: 'chip-neutral',
  maintenance: 'chip-outline',
  archived: 'chip-outline',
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
  return <span className={cn('chip', accessType === 'free' ? 'chip-ink' : 'chip-outline', className)}>{label}</span>;
}
