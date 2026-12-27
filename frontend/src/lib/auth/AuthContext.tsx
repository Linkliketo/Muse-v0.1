import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api } from '../api/endpoints';
import type { AuthUser, LoginRequest, RegisterRequest } from '../api/types';
import {
  clearStoredSession,
  loadStoredSession,
  saveAuthResponse,
  saveStoredSession,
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

  // Keep tabs in sync (e.g. after logging in from another tab).
  useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (event.key === 'sentiluna.auth.v1') setSession(loadStoredSession());
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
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
    setSession((current) => {
      if (!current) return current;
      const next: StoredSession = { ...current, user: { ...current.user, ...patch } };
      saveStoredSession(next);
      return next;
    });
  }, []);

  const refreshUser = useCallback(async () => {
    const current = loadStoredSession();
    if (!current) return;
    try {
      const user = await api.auth.me();
      const next: StoredSession = { ...current, user };
      saveStoredSession(next);
      setSession(next);
    } catch {
      /* keep existing session on transient errors */
    }
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user: session?.user ?? null,
      token: session?.accessToken ?? null,
      isAuthenticated: !!session,
      isAdmin: session?.user.role === 'admin',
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
