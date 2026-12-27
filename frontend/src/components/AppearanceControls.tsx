import { Languages, Monitor, Moon, Sun } from 'lucide-react';
import { useI18n } from '../lib/i18n/I18nContext';
import { useTheme } from '../lib/theme/ThemeContext';
import { cn } from '../lib/cn';

export function LanguageButton({ className }: { className?: string }) {
  const { locale, toggleLocale, t } = useI18n();
  const ariaLabel = locale === 'zh-CN' ? t('nav.switchToEnglish') : t('nav.switchToChinese');
  return (
    <button
      type="button"
      onClick={toggleLocale}
      aria-label={ariaLabel}
      title={ariaLabel}
      className={cn('btn btn-ghost min-w-11 gap-1 px-2.5 text-[11px] font-medium', className)}
    >
      <Languages aria-hidden="true" size={17} strokeWidth={1.5} />
      <span>{locale === 'zh-CN' ? 'EN' : '中'}</span>
    </button>
  );
}

export function ThemeButton({ className }: { className?: string }) {
  const { theme, cycleTheme } = useTheme();
  const { t } = useI18n();
  const Icon = theme === 'light' ? Sun : theme === 'dark' ? Moon : Monitor;
  const themeLabel =
    theme === 'light' ? t('nav.themeLight') : theme === 'dark' ? t('nav.themeDark') : t('nav.themeSystem');
  const ariaLabel = `${t('nav.theme')} · ${themeLabel}`;
  return (
    <button
      type="button"
      onClick={cycleTheme}
      aria-label={ariaLabel}
      title={ariaLabel}
      className={cn('btn btn-ghost btn-icon', className)}
    >
      <Icon aria-hidden="true" size={18} strokeWidth={1.5} />
    </button>
  );
}
