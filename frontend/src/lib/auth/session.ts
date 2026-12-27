import type { AuthResponse, AuthUser, TokenPair } from '../api/types';

const STORAGE_KEY = 'sentiluna.auth.v1';
export const AUTH_CHANGED_EVENT = 'sentiluna:auth-changed';

export interface StoredSession {
  accessToken: string;
  refreshToken?: string;
  user: AuthUser;
}

function isStoredSession(value: unknown): value is StoredSession {
  if (!value || typeof value !== 'object') return false;
  const candidate = value as Partial<StoredSession>;
  return (
    typeof candidate.accessToken === 'string' &&
    candidate.accessToken.length > 0 &&
    !!candidate.user &&
    typeof candidate.user.id === 'string' &&
    typeof candidate.user.email === 'string' &&
    (candidate.user.role === 'admin' || candidate.user.role === 'user')
  );
}

function notifyAuthChanged(): void {
  if (typeof window === 'undefined') return;
  try {
    window.dispatchEvent(new Event(AUTH_CHANGED_EVENT));
  } catch {
    /* ignore */
  }
}

export function loadStoredSession(): StoredSession | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    return isStoredSession(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

export function saveAuthResponse(response: AuthResponse): StoredSession {
  const stored: StoredSession = {
    accessToken: response.access_token,
    refreshToken: response.refresh_token,
    user: response.user,
  };
  saveStoredSession(stored);
  return stored;
}

export function saveStoredSession(session: StoredSession): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(session));
  } catch {
    /* storage may be unavailable (private mode) — session stays in memory */
  }
  notifyAuthChanged();
}

/** Apply a refreshed token pair while keeping the cached user profile. */
export function updateStoredTokens(tokens: TokenPair): void {
  const current = loadStoredSession();
  if (!current) return;
  const next: StoredSession = {
    ...current,
    accessToken: tokens.access_token,
    refreshToken: tokens.refresh_token,
  };
  try {
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    }
  } catch {
    /* ignore */
  }
  notifyAuthChanged();
}

export function updateStoredUser(user: AuthUser): StoredSession | null {
  const current = loadStoredSession();
  if (!current) return null;
  const next: StoredSession = { ...current, user };
  saveStoredSession(next);
  return next;
}

export function clearStoredSession(): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* ignore */
  }
  notifyAuthChanged();
}

export function getAccessToken(): string | null {
  return loadStoredSession()?.accessToken ?? null;
}

export function getRefreshToken(): string | null {
  return loadStoredSession()?.refreshToken ?? null;
}
