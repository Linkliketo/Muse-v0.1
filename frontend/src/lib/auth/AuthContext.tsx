import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api } from '../api/endpoints';
import { isApiError } from '../api/errors';
import { canAccessAdmin } from './permissions';
import type { AuthUser, LoginRequest, RegisterRequest } from '../api/types';
import {
  AUTH_CHANGED_EVENT,
  clearStoredSession,
  loadStoredSession,
  saveAuthResponse,
  updateStoredUser,
  type StoredSession,
} from './session';

interface AuthContextValue {
  user: AuthUser | null;
  token: string | null;
  isAuthenticated: boolean;
  isAdmin: boolean;
  login: (input: LoginRequest) => Promise<AuthUser>;
  register: (input: RegisterRequest) => Promise<AuthUser>;
  logout: () => void;
  updateUser: (patch: Partial<AuthUser>) => void;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<StoredSession | null>(() => loadStoredSession());

  // Keep the provider in sync with token refreshes, logout in other tabs, etc.
  useEffect(() => {
    const sync = () => setSession(loadStoredSession());
    const onStorage = (event: StorageEvent) => {
      if (event.key === 'sentiluna.auth.v1') sync();
    };
    window.addEventListener('storage', onStorage);
    window.addEventListener(AUTH_CHANGED_EVENT, sync);
    return () => {
      window.removeEventListener('storage', onStorage);
      window.removeEventListener(AUTH_CHANGED_EVENT, sync);
    };
  }, []);

  // Validate the restored session against GET /me (401 triggers one refresh in the API client).
  useEffect(() => {
    if (!loadStoredSession()) return;
    let cancelled = false;
    api.auth
      .me()
      .then((user) => {
        if (cancelled) return;
        const next = updateStoredUser(user);
        if (next) setSession(next);
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        if (isApiError(error) && error.status === 401) {
          clearStoredSession();
          setSession(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (input: LoginRequest) => {
    const response = await api.auth.login(input);
    const stored = saveAuthResponse(response);
    setSession(stored);
    return stored.user;
  }, []);

  const register = useCallback(async (input: RegisterRequest) => {
    const response = await api.auth.register(input);
    const stored = saveAuthResponse(response);
    setSession(stored);
    return stored.user;
  }, []);

  const logout = useCallback(() => {
    clearStoredSession();
    setSession(null);
  }, []);

  const updateUser = useCallback((patch: Partial<AuthUser>) => {
    const current = loadStoredSession();
    if (!current) return;
    const next = updateStoredUser({ ...current.user, ...patch });
    if (next) setSession(next);
  }, []);

  const refreshUser = useCallback(async () => {
    if (!loadStoredSession()) return;
    try {
      const user = await api.auth.me();
      const next = updateStoredUser(user);
      if (next) setSession(next);
    } catch (error) {
      if (isApiError(error) && error.status === 401) {
        clearStoredSession();
        setSession(null);
      }
    }
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user: session?.user ?? null,
      token: session?.accessToken ?? null,
      isAuthenticated: !!session,
      isAdmin: canAccessAdmin(session?.user.role),
      login,
      register,
      logout,
      updateUser,
      refreshUser,
    }),
    [session, login, register, logout, updateUser, refreshUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used inside AuthProvider');
  return context;
}
