import { useEffect, useId, type ReactNode } from 'react';
import { X } from 'lucide-react';
import { useI18n } from '../../lib/i18n/I18nContext';
import { cn } from '../../lib/cn';

interface ModalProps {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
  className?: string;
  /** Hide the header close button when a custom action exists (rare). */
  hideClose?: boolean;
}

export function Modal({ open, onClose, title, description, children, footer, className, hideClose }: ModalProps) {
  const { t } = useI18n();
  const titleId = useId();
  const descriptionId = useId();

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', onKeyDown);
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      document.body.style.overflow = previousOverflow;
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center overflow-y-auto p-0 sm:items-center sm:p-6">
      <button
        type="button"
        aria-label={t('common.close')}
        className="fixed inset-0 cursor-default bg-[rgba(11,14,26,0.45)] backdrop-blur-[3px] animate-fade-in"
        onClick={onClose}
        tabIndex={-1}
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descriptionId : undefined}
        className={cn(
          'relative z-10 w-full max-h-[88dvh] overflow-y-auto rounded-t-[24px] border border-hairline bg-[var(--bg-surface-solid)] p-5 shadow-soft animate-sheet-up sm:max-w-lg sm:rounded-[24px] sm:p-6 sm:animate-dialog-in',
          className,
        )}
      >
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <h2 id={titleId} className="text-lg font-semibold leading-snug text-fg">
              {title}
            </h2>
            {description ? (
              <div id={descriptionId} className="mt-1.5 text-sm leading-relaxed text-fg-secondary">
                {description}
              </div>
            ) : null}
          </div>
          {hideClose ? null : (
            <button
              type="button"
              onClick={onClose}
              aria-label={t('common.close')}
              className="btn btn-ghost btn-icon -mr-1 -mt-1 shrink-0"
            >
              <X aria-hidden="true" size={18} strokeWidth={1.5} />
            </button>
          )}
        </div>
        {children ? <div className="mt-4">{children}</div> : null}
        {footer ? <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">{footer}</div> : null}
      </div>
    </div>
  );
}
