import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import type { ModelVersion } from '../lib/api/types';
import { useI18n } from '../lib/i18n/I18nContext';
import { cn } from '../lib/cn';
import { studioLoginPath, studioPath } from '../lib/platform';

/**
 * Renders the primary CTA for a portal model using the contract's
 * `can_use_now` / `required_action` fields (ModelSummary, v0.1.0).
 */
export function ModelAction({
  model,
  size = 'md',
  className,
}: {
  model?: ModelVersion;
  size?: 'md' | 'sm';
  className?: string;
}) {
  const { t } = useI18n();
  if (!model) return null;
  const base = cn(size === 'sm' ? 'btn btn-primary btn-sm' : 'btn btn-primary min-h-12 px-6 text-[15px]', className);

  if (model.status === 'maintenance' || model.required_action === 'maintenance') {
    return (
      <button type="button" disabled className={base}>
        {t('modelStatus.maintenance')}
      </button>
    );
  }
  if (
    model.required_action === 'coming_soon' ||
    model.status === 'draft' ||
    model.status === 'internal' ||
    model.status === 'archived'
  ) {
    return (
      <button type="button" disabled className={base}>
        {t('modelStatus.unavailable')}
      </button>
    );
  }
  if (model.can_use_now) {
    return (
      <Link to={studioPath(model.series_slug)} className={base}>
        {t('home.tryNow')}
        {size === 'md' ? <ArrowRight aria-hidden="true" size={16} strokeWidth={1.5} /> : null}
      </Link>
    );
  }
  if (model.required_action === 'login') {
    return (
      <Link to={studioLoginPath(model.series_slug)} className={base}>
        {t('home.loginToUse')}
      </Link>
    );
  }
  if (model.required_action === 'redeem_pass') {
    return (
      <Link to="/redeem" className={base}>
        {t('home.redeemPass')}
      </Link>
    );
  }
  return (
    <Link to="/redeem" className={base}>
      {t('home.redeemPass')}
    </Link>
  );
}
