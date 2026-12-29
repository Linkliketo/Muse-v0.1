import { Link } from 'react-router-dom';
import { GitBranch, Mail, Phone } from 'lucide-react';
import { useI18n } from '../../lib/i18n/I18nContext';
import { useTheme } from '../../lib/theme/ThemeContext';
import { LanguageButton, ThemeButton } from '../AppearanceControls';
import { HelpTip } from '../ui/HelpTip';
import { FOOTER_CONTACTS } from '../../lib/constants/contacts';

export function SiteFooter() {
  const { t, locale } = useI18n();
  return (
    <footer className="footer-gradient mt-16 border-t border-hairline md:mt-24">
      <div className="mx-auto grid w-full max-w-6xl gap-10 px-4 py-12 md:grid-cols-[1.4fr_1fr_1fr] md:px-6 md:py-16">
        <div className="space-y-4">
          <p className="font-serif text-2xl leading-snug text-fg md:text-3xl">{t('home.footerSlogan')}</p>
          <p className="max-w-md text-sm leading-relaxed text-fg-secondary">{t('home.footerDesc')}</p>
          <div className="space-y-1">
            <p className="text-xs font-medium uppercase tracking-[0.14em] text-fg-tertiary">{t('home.footerContact')}</p>
            <div className="flex flex-col items-start gap-0.5 sm:flex-row sm:flex-wrap sm:items-center sm:gap-x-4">
              {FOOTER_CONTACTS.map((item) => {
                const Icon = item.id === 'email' ? Mail : item.id === 'phone' ? Phone : GitBranch;
                const label =
                  item.id === 'email'
                    ? t('home.footerContactEmail')
                    : item.id === 'phone'
                      ? t('home.footerContactPhone')
                      : t('home.footerContactGithub');
                const external = item.id === 'github';
                return (
                  <a
                    key={item.id}
                    href={item.href}
                    {...(external ? { target: '_blank', rel: 'noreferrer noopener' } : {})}
                    aria-label={`${label} ${item.label}`}
                    className="inline-flex min-h-11 max-w-full items-center gap-2 text-sm text-fg-secondary transition-colors hover:text-fg"
                  >
                    <Icon aria-hidden="true" size={15} strokeWidth={1.5} className="shrink-0" />
                    <span className="break-all">{item.label}</span>
                  </a>
                );
              })}
            </div>
          </div>
          <p className="font-serif text-sm italic text-fg-tertiary">{t('home.sloganEn')}</p>
        </div>

        <nav aria-label={t('nav.menu')} className="space-y-3 text-sm">
          <p className="text-xs font-medium uppercase tracking-[0.14em] text-fg-tertiary">
            {locale === 'zh-CN' ? '探索' : 'Explore'}
          </p>
          <div className="flex flex-col items-start gap-1">
            <Link to="/#series" className="inline-flex min-h-11 items-center text-fg-secondary transition-colors hover:text-fg">
              {t('home.footerExplore')}
            </Link>
            <Link to="/studio/muse" className="inline-flex min-h-11 items-center text-fg-secondary transition-colors hover:text-fg">
              {t('home.footerStudio')}
            </Link>
            <Link to="/redeem" className="inline-flex min-h-11 items-center text-fg-secondary transition-colors hover:text-fg">
              {t('home.footerRedeem')}
            </Link>
            <Link to="/account" className="inline-flex min-h-11 items-center text-fg-secondary transition-colors hover:text-fg">
              {t('home.footerAccount')}
            </Link>
          </div>
        </nav>

        <div className="space-y-4">
          <div className="flex items-center gap-2">
            <p className="text-xs font-medium uppercase tracking-[0.14em] text-fg-tertiary">
              {locale === 'zh-CN' ? '外观与语言' : 'Appearance & language'}
            </p>
            <HelpTip label={t('home.footerHelpLabel')} content={t('home.footerDisclaimer')} />
          </div>
          <div className="flex items-center gap-3" data-testid="footer-appearance">
            <LanguageButton />
            <div data-testid="footer-theme-group" className="flex items-center gap-3">
              <ThemeButton />
              <ThemeName />
            </div>
          </div>
        </div>
      </div>
      <div className="border-t border-hairline">
        <div className="mx-auto flex w-full max-w-6xl flex-col gap-1 px-4 py-5 text-xs text-fg-tertiary sm:flex-row sm:items-center sm:justify-between md:px-6">
          <span className="flex flex-wrap items-center gap-x-3 gap-y-3">
            <span>Sentiluna · {t('common.nonCommercialShort')}</span>
            <span className="chip chip-tint-pink">{t('home.footerAttribution')}</span>
          </span>
          <span>{locale === 'zh-CN' ? '中国地质大学（CUG）课题组' : 'China University of Geosciences (CUG) research group'}</span>
        </div>
      </div>
    </footer>
  );
}

function ThemeName() {
  const { theme } = useTheme();
  const { t } = useI18n();
  return (
    <span className="text-sm text-fg-secondary">
      {theme === 'light' ? t('nav.themeLight') : theme === 'dark' ? t('nav.themeDark') : t('nav.themeSystem')}
    </span>
  );
}
