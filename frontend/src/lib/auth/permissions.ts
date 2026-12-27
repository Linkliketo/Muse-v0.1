import type { UserRole } from '../api/types';

/** Admin UI and admin API calls are restricted to the `admin` role only. */
export function canAccessAdmin(role: UserRole | null | undefined): boolean {
  return role === 'admin';
}
