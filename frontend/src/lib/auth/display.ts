import type { AuthUser } from '../api/types';

/** Contract User.nickname is nullable; fall back to the email local part. */
export function userDisplayName(user: Pick<AuthUser, 'nickname' | 'email'> | null | undefined): string {
  if (!user) return '';
  const nickname = user.nickname?.trim();
  if (nickname) return nickname;
  return user.email.split('@')[0] || user.email;
}

export function userInitial(user: Pick<AuthUser, 'nickname' | 'email'> | null | undefined): string {
  return userDisplayName(user).slice(0, 1).toUpperCase() || '?';
}
