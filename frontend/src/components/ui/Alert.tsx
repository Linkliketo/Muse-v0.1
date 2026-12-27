import type { ReactNode } from 'react';
import { AlertCircle, AlertTriangle, CheckCircle2, Info } from 'lucide-react';
import { cn } from '../../lib/cn';

type AlertVariant = 'info' | 'success' | 'warning' | 'error';

// Monochrome ink/white system: semantic variants are distinguished by icon + title text, never red/green/amber.
const styles: Record<AlertVariant, { box: string; icon: string; Icon: typeof Info }> = {
  info: {
    box: 'border-hairline bg-subtle',
    icon: 'text-fg-secondary',
    Icon: Info,
  },
  success: {
    box: 'border-hairline bg-subtle',
    icon: 'text-fg',
    Icon: CheckCircle2,
  },
  warning: {
    box: 'border-[var(--btn-secondary-border)] bg-subtle',
    icon: 'text-fg',
    Icon: AlertTriangle,
  },
  error: {
    box: 'border-[var(--btn-secondary-border)] bg-subtle',
    icon: 'text-fg',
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
