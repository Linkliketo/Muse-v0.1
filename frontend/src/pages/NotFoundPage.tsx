import { Link } from 'react-router-dom';
import { useI18n } from '../lib/i18n/I18nContext';

export function NotFoundPage() {
  const { t } = useI18n();
  return (
    <section className="mx-auto flex w-full max-w-2xl flex-col items-center px-4 py-24 text-center md:px-6">
      <p className="font-mono text-xs uppercase tracking-[0.18em] text-fg-tertiary">404</p>
      <h1 className="mt-3 text-2xl font-medium text-fg md:text-3xl">{t('common.pageNotFound')}</h1>
      <p className="mt-3 text-sm text-fg-secondary">{t('common.pageNotFoundDesc')}</p>
      <Link to="/" className="btn btn-primary mt-6">
        {t('common.goHome')}
      </Link>
    </section>
  );
}
