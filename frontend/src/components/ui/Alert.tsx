import type { ReactNode } from 'react';
import { AlertCircle, AlertTriangle, CheckCircle2, Info } from 'lucide-react';
import { cn } from '../../lib/cn';

type AlertVariant = 'info' | 'success' | 'warning' | 'error';

const styles: Record<AlertVariant, { box: string; icon: string; Icon: typeof Info }> = {
  info: {
    box: 'border-[color-mix(in_srgb,var(--mood-calm)_45%,transparent)] bg-[color-mix(in_srgb,var(--mood-calm)_10%,transparent)]',
    icon: 'text-[#4b82b8] dark:text-[#a7d3fb]',
    Icon: Info,
  },
  success: {
    box: 'border-[color-mix(in_srgb,#3fae87_40%,transparent)] bg-[color-mix(in_srgb,#3fae87_9%,transparent)]',
    icon: 'text-[#1f7a5c] dark:text-[#7cd9b6]',
    Icon: CheckCircle2,
  },
  warning: {
    box: 'border-[color-mix(in_srgb,#d99a3d_42%,transparent)] bg-[color-mix(in_srgb,#d99a3d_10%,transparent)]',
    icon: 'text-[#8f5c12] dark:text-[#f2c58f]',
    Icon: AlertTriangle,
  },
  error: {
    box: 'border-[color-mix(in_srgb,#d65b52_42%,transparent)] bg-[color-mix(in_srgb,#d65b52_9%,transparent)]',
    icon: 'text-[#a83931] dark:text-[#f29b92]',
    Icon: AlertCircle,
  },
};

export function Alert({
  variant = 'info',
  title,
  children,
  action,
  className,
}: {
  variant?: AlertVariant;
  title?: ReactNode;
  children: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  const { box, icon, Icon } = styles[variant];
  return (
    <div role={variant === 'error' ? 'alert' : 'status'} className={cn('flex items-start gap-3 rounded-2xl border px-4 py-3 text-sm leading-relaxed', box, className)}>
      <Icon aria-hidden="true" size={18} strokeWidth={1.5} className={cn('mt-0.5 shrink-0', icon)} />
      <div className="min-w-0 flex-1 space-y-1">
        {title ? <p className="font-medium text-fg">{title}</p> : null}
        <div className="text-fg-secondary [&_a]:underline [&_a]:underline-offset-2">{children}</div>
        {action ? <div className="pt-1.5">{action}</div> : null}
      </div>
    </div>
  );
}
