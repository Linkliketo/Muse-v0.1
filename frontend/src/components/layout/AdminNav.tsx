import { NavLink } from 'react-router-dom';
import { LayoutDashboard, Ticket } from 'lucide-react';
import { useI18n } from '../../lib/i18n/I18nContext';
import { cn } from '../../lib/cn';

export function AdminNav() {
  const { t } = useI18n();
  const items = [
    { to: '/admin/models', label: t('admin.navModels'), Icon: LayoutDashboard },
    { to: '/admin/passes', label: t('admin.navPasses'), Icon: Ticket },
  ];
  return (
    <nav aria-label={t('admin.title')} className="no-scrollbar -mx-1 mb-6 flex gap-1.5 overflow-x-auto px-1 pb-1">
      {items.map(({ to, label, Icon }) => (
        <NavLink
          key={to}
          to={to}
          className={({ isActive }) =>
            cn(
              'inline-flex min-h-11 shrink-0 items-center gap-2 rounded-full border px-4 text-sm transition-colors',
              isActive
                ? 'border-transparent bg-ink text-ink-fg'
                : 'border-hairline text-fg-secondary hover:text-fg',
            )
          }
        >
          <Icon aria-hidden="true" size={15} strokeWidth={1.5} />
          {label}
        </NavLink>
      ))}
    </nav>
  );
}
