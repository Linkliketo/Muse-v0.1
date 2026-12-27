import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Check, ChevronRight, LogOut, Monitor, Moon, Sun } from 'lucide-react';
import { USE_MOCK } from '../lib/api/endpoints';
import { useAuth } from '../lib/auth/AuthContext';
import { userDisplayName } from '../lib/auth/display';
import { useI18n, type Locale } from '../lib/i18n/I18nContext';
import { useTheme, type ThemeMode } from '../lib/theme/ThemeContext';
import { cn } from '../lib/cn';
import type { TranslationKey } from '../lib/i18n/translations';

type SettingsTab = 'appearance' | 'conversation' | 'privacy' | 'security';
const TABS: Array<{ id: SettingsTab; labelKey: TranslationKey }> = [
  { id: 'appearance', labelKey: 'settings.navAppearance' },
  { id: 'conversation', labelKey: 'settings.navConversation' },
  { id: 'privacy', labelKey: 'settings.navPrivacy' },
  { id: 'security', labelKey: 'settings.navSecurity' },
];

interface ConversationPrefs {
  replyLocale: 'auto' | Locale;
  autoPlay: boolean;
  saveData: boolean;
  emotionTags: boolean;
  speed: '1x' | '0.75x';
  research: boolean;
}

const PREFS_KEY = 'sentiluna.prefs.v1';
const DEFAULT_PREFS: ConversationPrefs = {
  replyLocale: 'auto',
  autoPlay: true,
  saveData: false,
  emotionTags: true,
  speed: '1x',
  research: false,
};

function loadPrefs(): ConversationPrefs {
  if (typeof window === 'undefined') return DEFAULT_PREFS;
  try {
    const raw = window.localStorage.getItem(PREFS_KEY);
    if (!raw) return DEFAULT_PREFS;
    const parsed = JSON.parse(raw) as Partial<ConversationPrefs>;
    return {
      ...DEFAULT_PREFS,
      ...parsed,
      replyLocale: parsed.replyLocale === 'zh-CN' || parsed.replyLocale === 'en-US' ? parsed.replyLocale : 'auto',
      speed: parsed.speed === '0.75x' ? '0.75x' : '1x',
    };
  } catch {
    return DEFAULT_PREFS;
  }
}

export function SettingsPage() {
  const { t, locale, setLocale } = useI18n();
  const { theme, setTheme, glow, setGlow } = useTheme();
  const { user, isAuthenticated, updateUser, logout } = useAuth();
  const { tab: tabParam } = useParams<{ tab?: string }>();
  const navigate = useNavigate();
  const tab: SettingsTab = TABS.some((item) => item.id === tabParam) ? (tabParam as SettingsTab) : 'appearance';

  const [prefs, setPrefs] = useState<ConversationPrefs>(loadPrefs);
  const [saved, setSaved] = useState(false);
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  useEffect(() => {
    try {
      window.localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
    } catch {
      /* ignore */
    }
  }, [prefs]);

  const flashSaved = useCallback(() => {
    setSaved(true);
    window.setTimeout(() => setSaved(false), 1800);
  }, []);

  const updatePrefs = (patch: Partial<ConversationPrefs>) => {
    setPrefs((current) => ({ ...current, ...patch }));
    flashSaved();
  };

  const handleLocaleChange = (next: Locale) => {
    setLocale(next);
    if (user) updateUser({ preferred_locale: next });
    flashSaved();
  };

  const handleThemeChange = (next: ThemeMode) => {
    setTheme(next);
    flashSaved();
  };

  const resetMock = () => {
    setPrefs(DEFAULT_PREFS);
    try {
      window.localStorage.removeItem(PREFS_KEY);
    } catch {
      /* ignore */
    }
    setActionNotice(t('settings.resetDone'));
  };

  const handleLogout = () => {
    logout();
    window.location.assign('/');
  };

  const tabs = useMemo(
    () =>
      TABS.map((item) => (
        <button
          key={item.id}
          type="button"
          onClick={() => navigate(`/settings/${item.id}`)}
          aria-current={tab === item.id ? 'page' : undefined}
          className={cn(
            'flex min-h-11 shrink-0 items-center justify-between gap-2 rounded-full px-4 text-sm transition-colors lg:w-full',
            tab === item.id ? 'bg-ink text-ink-fg' : 'text-fg-secondary hover:bg-subtle hover:text-fg',
          )}
        >
          {t(item.labelKey)}
          <ChevronRight aria-hidden="true" size={15} strokeWidth={1.5} className="hidden lg:block" />
        </button>
      )),
    [navigate, t, tab],
  );

  return (
    <div className="mx-auto w-full max-w-5xl px-4 py-8 md:px-6 md:py-12">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-[28px] font-medium leading-tight tracking-[-0.02em] text-fg md:text-[36px]">{t('settings.title')}</h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-fg-secondary md:text-[15px]">{t('settings.subtitle')}</p>
        </div>
        <div className="flex items-center gap-2">
          {saved ? (
            <span className="chip chip-neutral animate-fade-in">
              <Check aria-hidden="true" size={13} strokeWidth={2} />
              {t('common.saved')}
            </span>
          ) : null}
          {USE_MOCK ? <span className="chip chip-outline">{t('common.mockBadge')}</span> : null}
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-[236px_minmax(0,1fr)] lg:items-start">
        <nav
          aria-label={t('settings.title')}
          className="no-scrollbar -mx-4 flex gap-1.5 overflow-x-auto px-4 pb-1 lg:mx-0 lg:flex-col lg:overflow-visible lg:px-0"
        >
          {tabs}
        </nav>

        <div className="min-w-0">
          {actionNotice ? (
            <p className="mb-3 text-xs text-fg-tertiary">{actionNotice}</p>
          ) : null}

          {tab === 'appearance' ? (
            <section className="card-hairline animate-fade-up rounded-[24px] p-5 md:p-7">
              <h2 className="text-xl font-medium text-fg">{t('settings.appearanceTitle')}</h2>
              <p className="mt-1.5 text-sm leading-relaxed text-fg-secondary">{t('settings.appearanceDesc')}</p>

              <div className="mt-6 space-y-6">
                <SettingBlock label={t('settings.themeLabel')} description={t('settings.themeDesc')}>
                  <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-3">
                    <OptionButton selected={theme === 'light'} onClick={() => handleThemeChange('light')}>
                      <Sun aria-hidden="true" size={16} strokeWidth={1.5} />
                      {t('nav.themeLight')}
                    </OptionButton>
                    <OptionButton selected={theme === 'dark'} onClick={() => handleThemeChange('dark')}>
                      <Moon aria-hidden="true" size={16} strokeWidth={1.5} />
                      {t('nav.themeDark')}
                    </OptionButton>
                    <OptionButton selected={theme === 'system'} onClick={() => handleThemeChange('system')}>
                      <Monitor aria-hidden="true" size={16} strokeWidth={1.5} />
                      {t('nav.themeSystem')}
                    </OptionButton>
                  </div>
                </SettingBlock>

                <div className="hairline-divider" />

                <SettingBlock label={t('settings.languageLabel')} description={t('settings.languageDesc')}>
                  <div className="flex flex-wrap gap-1.5">
                    <OptionButton selected={locale === 'zh-CN'} onClick={() => handleLocaleChange('zh-CN')}>
                      {t('settings.replyZh')}
                    </OptionButton>
                    <OptionButton selected={locale === 'en-US'} onClick={() => handleLocaleChange('en-US')}>
                      {t('settings.replyEn')}
                    </OptionButton>
                  </div>
                </SettingBlock>

                <div className="hairline-divider" />

                <SettingBlock label={t('settings.glowLabel')} description={t('settings.glowDesc')}>
                  <div className="flex flex-wrap gap-1.5">
                    <OptionButton selected={glow === 'standard'} onClick={() => { setGlow('standard'); flashSaved(); }}>
                      {t('settings.glowStandard')}
                    </OptionButton>
                    <OptionButton selected={glow === 'soft'} onClick={() => { setGlow('soft'); flashSaved(); }}>
                      {t('settings.glowSoft')}
                    </OptionButton>
                  </div>
                </SettingBlock>
              </div>

              <div className="mt-7 rounded-2xl border border-hairline bg-subtle px-4 py-3 text-sm">
                <p className="text-xs font-medium text-fg-tertiary">{t('settings.currentAccount')}</p>
                <p className="mt-1 text-fg">
                  {isAuthenticated && user ? t('settings.signedInAs', { email: user.email }) : t('settings.notSignedIn')}
                </p>
              </div>
            </section>
          ) : null}

          {tab === 'conversation' ? (
            <section className="card-hairline animate-fade-up rounded-[24px] p-5 md:p-7">
              <h2 className="text-xl font-medium text-fg">{t('settings.conversationTitle')}</h2>
              <p className="mt-1.5 text-sm leading-relaxed text-fg-secondary">{t('settings.conversationDesc')}</p>

              <div className="mt-6 space-y-6">
                <SettingBlock label={t('settings.replyLocaleLabel')} description={t('settings.replyLocaleDesc')}>
                  <div className="flex flex-wrap gap-1.5">
                    <OptionButton selected={prefs.replyLocale === 'auto'} onClick={() => updatePrefs({ replyLocale: 'auto' })}>
                      {t('settings.replyAuto')}
                    </OptionButton>
                    <OptionButton selected={prefs.replyLocale === 'zh-CN'} onClick={() => updatePrefs({ replyLocale: 'zh-CN' })}>
                      {t('settings.replyZh')}
                    </OptionButton>
                    <OptionButton selected={prefs.replyLocale === 'en-US'} onClick={() => updatePrefs({ replyLocale: 'en-US' })}>
                      {t('settings.replyEn')}
                    </OptionButton>
                  </div>
                </SettingBlock>
                <div className="hairline-divider" />
                <ToggleRow
                  label={t('settings.autoPlayLabel')}
                  description={t('settings.autoPlayDesc')}
                  checked={prefs.autoPlay}
                  onChange={(checked) => updatePrefs({ autoPlay: checked })}
                />
                <div className="hairline-divider" />
                <ToggleRow
                  label={t('settings.saveDataLabel')}
                  description={t('settings.saveDataDesc')}
                  checked={prefs.saveData}
                  onChange={(checked) => updatePrefs({ saveData: checked })}
                />
                <div className="hairline-divider" />
                <ToggleRow
                  label={t('settings.emotionLabel')}
                  description={t('settings.emotionDesc')}
                  checked={prefs.emotionTags}
                  onChange={(checked) => updatePrefs({ emotionTags: checked })}
                />
                <div className="hairline-divider" />
                <SettingBlock label={t('settings.speedLabel')} description={t('settings.speedDesc')}>
                  <div className="flex gap-1.5">
                    <OptionButton selected={prefs.speed === '1x'} onClick={() => updatePrefs({ speed: '1x' })}>
                      1x
                    </OptionButton>
                    <OptionButton selected={prefs.speed === '0.75x'} onClick={() => updatePrefs({ speed: '0.75x' })}>
                      0.75x
                    </OptionButton>
                  </div>
                </SettingBlock>
              </div>
            </section>
          ) : null}

          {tab === 'privacy' ? (
            <section className="card-hairline animate-fade-up rounded-[24px] p-5 md:p-7">
              <h2 className="text-xl font-medium text-fg">{t('settings.privacyTitle')}</h2>
              <p className="mt-1.5 text-sm leading-relaxed text-fg-secondary">{t('settings.privacyDesc')}</p>

              <div className="mt-6 space-y-6">
                <ToggleRow
                  label={t('settings.researchLabel')}
                  description={t('settings.researchDesc')}
                  checked={prefs.research}
                  onChange={(checked) => updatePrefs({ research: checked })}
                />
                <div className="hairline-divider" />
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                  <div>
                    <p className="text-sm font-medium text-fg">{t('settings.exportLabel')}</p>
                    <p className="mt-0.5 text-xs leading-relaxed text-fg-secondary">{t('settings.exportDesc')}</p>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm shrink-0"
                    onClick={() => setActionNotice(t('settings.exportDone'))}
                  >
                    {t('settings.exportBtn')}
                  </button>
                </div>
                <div className="hairline-divider" />
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                  <div>
                    <p className="text-sm font-medium text-fg">{t('settings.clearLabel')}</p>
                    <p className="mt-0.5 text-xs leading-relaxed text-fg-secondary">{t('settings.clearDesc')}</p>
                  </div>
                  <button
                    type="button"
                    className="btn btn-danger btn-sm shrink-0"
                    onClick={() => setActionNotice(`${t('settings.clearConfirm')} ${t('settings.clearDone')}`)}
                  >
                    {t('settings.clearBtn')}
                  </button>
                </div>
              </div>

              {USE_MOCK ? (
                <div className="mt-7 flex flex-col gap-2 border-t border-hairline pt-5 sm:flex-row sm:items-center sm:justify-between">
                  <p className="text-xs leading-relaxed text-fg-tertiary">{t('settings.mockNote')}</p>
                  <button type="button" onClick={resetMock} className="btn btn-ghost btn-sm shrink-0">
                    {t('settings.resetMock')}
                  </button>
                </div>
              ) : null}
            </section>
          ) : null}

          {tab === 'security' ? (
            <section className="card-hairline animate-fade-up rounded-[24px] p-5 md:p-7">
              <h2 className="text-xl font-medium text-fg">{t('settings.securityTitle')}</h2>
              <p className="mt-1.5 text-sm leading-relaxed text-fg-secondary">{t('settings.securityDesc')}</p>

              <ul className="mt-6 divide-y divide-[var(--border-hairline)]">
                {[
                  {
                    label: t('settings.nicknameLabel'),
                    desc: t('settings.nicknameDesc'),
                    value: user ? userDisplayName(user) : '—',
                  },
                  {
                    label: t('settings.emailLabel'),
                    desc: t('settings.emailDesc'),
                    value: user?.email ?? '—',
                  },
                  {
                    label: t('settings.passwordLabel'),
                    desc: t('settings.passwordDesc'),
                    value: '••••••••••',
                  },
                  {
                    label: t('settings.devicesLabel'),
                    desc: t('settings.devicesDesc'),
                    value: t('settings.comingSoon'),
                  },
                ].map((item) => (
                  <li key={item.label} className="flex flex-col gap-3 py-4 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-fg">{item.label}</p>
                      <p className="mt-0.5 text-xs leading-relaxed text-fg-secondary">{item.desc}</p>
                      <p className="mt-1 truncate text-xs text-fg-tertiary">{item.value}</p>
                    </div>
                    <button type="button" disabled className="btn btn-secondary btn-sm shrink-0" title={t('settings.comingSoon')}>
                      {t('settings.change')}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}

          <section className="card-hairline mt-5 flex flex-col gap-3 rounded-[24px] p-5 sm:flex-row sm:items-center sm:justify-between md:p-6">
            <div className="min-w-0">
              <h2 className="text-base font-medium text-fg">{t('settings.sessionTitle')}</h2>
              <p className="mt-1 text-xs leading-relaxed text-fg-secondary">{t('settings.logoutDesc')}</p>
            </div>
            <button type="button" onClick={handleLogout} className="btn btn-secondary btn-sm shrink-0">
              <LogOut aria-hidden="true" size={14} strokeWidth={1.5} />
              {t('settings.logout')}
            </button>
          </section>
        </div>
      </div>
    </div>
  );
}

function SettingBlock({
  label,
  description,
  children,
}: {
  label: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between md:gap-8">
      <div className="max-w-md">
        <p className="text-sm font-medium text-fg">{label}</p>
        <p className="mt-0.5 text-xs leading-relaxed text-fg-secondary">{description}</p>
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  );
}

function OptionButton({
  selected,
  onClick,
  children,
}: {
  selected: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={selected}
      className={cn(
        'inline-flex min-h-11 items-center justify-center gap-1.5 rounded-full border px-3.5 text-sm transition-colors',
        selected
          ? 'border-transparent bg-ink text-ink-fg'
          : 'border-hairline text-fg-secondary hover:border-[var(--btn-secondary-border)] hover:text-fg',
      )}
    >
      {children}
    </button>
  );
}

function ToggleRow({
  label,
  description,
  checked,
  onChange,
}: {
  label: string;
  description: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <div className="flex items-start justify-between gap-6">
      <div className="max-w-md">
        <p className="text-sm font-medium text-fg">{label}</p>
        <p className="mt-0.5 text-xs leading-relaxed text-fg-secondary">{description}</p>
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        onClick={() => onChange(!checked)}
        className="relative mt-0.5 inline-flex h-11 w-14 shrink-0 items-center justify-center rounded-full"
      >
        <span
          className={cn(
            'flex h-6 w-11 items-center rounded-full p-0.5 transition-colors duration-200',
            checked ? 'bg-ink' : 'bg-subtle border border-hairline',
          )}
        >
          <span
            className={cn(
              'block h-5 w-5 rounded-full bg-[var(--bg-surface-solid)] shadow-sm transition-transform duration-200',
              checked ? 'translate-x-5' : 'translate-x-0',
            )}
            style={checked ? { background: 'var(--btn-primary-fg)' } : undefined}
          />
        </span>
      </button>
    </div>
  );
}
