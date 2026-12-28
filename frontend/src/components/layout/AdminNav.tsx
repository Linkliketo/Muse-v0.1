import { NavLink } from 'react-router-dom';
import { ClipboardCheck, LayoutDashboard, Ticket } from 'lucide-react';
import { useI18n } from '../../lib/i18n/I18nContext';

export function AdminNav() {
  const { t } = useI18n();
  const items = [
    { to: '/admin/models', label: t('admin.navModels'), Icon: LayoutDashboard },
    { to: '/admin/passes', label: t('admin.navPasses'), Icon: Ticket },
    { to: '/admin/pass-applications', label: t('admin.navPassApplications'), Icon: ClipboardCheck },
  ];
  return (
    <nav aria-label={t('admin.title')} data-testid="admin-nav" className="no-scrollbar -mx-4 mb-6 flex gap-3 overflow-x-auto px-4 py-4">
      {items.map(({ to, label, Icon }) => (
        <NavLink
          key={to}
          to={to}
          className={() => 'soft-tab inline-flex min-h-11 shrink-0 items-center gap-2 rounded-full px-4 text-sm'}
        >
          <Icon aria-hidden="true" size={15} strokeWidth={1.5} />
          {label}
        </NavLink>
      ))}
    </nav>
  );
}
