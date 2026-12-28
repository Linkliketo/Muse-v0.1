import { afterAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './errors';
import { request, withMediaToken } from './client';
import { loadStoredSession, saveStoredSession } from '../auth/session';
import type { AuthUser, TokenPair } from './types';

const storage = new Map<string, string>();
const fakeWindow = {
  localStorage: {
    getItem: (key: string) => storage.get(key) ?? null,
    setItem: (key: string, value: string) => {
      storage.set(key, String(value));
    },
    removeItem: (key: string) => {
      storage.delete(key);
    },
  },
  location: { origin: 'http://localhost:5173', protocol: 'http:', host: 'localhost:5173' },
  dispatchEvent: () => true,
  addEventListener: () => undefined,
  removeEventListener: () => undefined,
};

const demoUser: AuthUser = {
  id: '00000000-0000-4000-8000-000000000001',
  email: 'demo@sentiluna.dev',
  nickname: 'Luna',
  role: 'user',
  status: 'active',
  preferred_locale: 'zh-CN',
  preferred_theme: 'light',
  created_at: '2026-12-27T00:00:00Z',
};

const jsonResponse = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { 'content-type': 'application/json' } });

const envelope = (data: unknown) => ({ code: 'OK', message: '', data, trace_id: 't-1' });

const errorResponse = (status: number, code: string, message = code) =>
  jsonResponse({ code, message, data: null, trace_id: 't-err' }, status);

const newTokens: TokenPair = {
  access_token: 'new-access',
  refresh_token: 'new-refresh',
  token_type: 'bearer',
  access_token_expires_in_seconds: 7200,
  refresh_token_expires_in_seconds: 604800,
};

describe('API client token refresh (contract /auth/refresh)', () => {
  beforeEach(() => {
    storage.clear();
    vi.stubGlobal('window', fakeWindow);
    saveStoredSession({ accessToken: 'old-access', refreshToken: 'old-refresh', user: demoUser });
  });

  afterAll(() => {
    vi.unstubAllGlobals();
  });

  it('refreshes once on 401 and retries the original request with the new token', async () => {
    const calls: Array<{ url: string; auth: string | null; body: unknown }> = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const headers = new Headers(init?.headers);
      calls.push({ url, auth: headers.get('authorization'), body: init?.body ?? null });
      if (url.endsWith('/api/v1/auth/refresh')) {
        expect(init?.method).toBe('POST');
        expect(JSON.parse(String(init?.body))).toEqual({ refresh_token: 'old-refresh' });
        return jsonResponse(envelope(newTokens));
      }
      if (headers.get('authorization') === 'Bearer new-access') {
        return jsonResponse(envelope(demoUser));
      }
      return errorResponse(401, 'AUTH_TOKEN_EXPIRED', 'token expired');
    });
    vi.stubGlobal('fetch', fetchMock);

    const user = await request<AuthUser>('/me');
    expect(user).toEqual(demoUser);
    expect(calls).toHaveLength(3);
    expect(calls[0]).toMatchObject({ url: '/api/v1/me', auth: 'Bearer old-access' });
    expect(calls[1].url).toBe('/api/v1/auth/refresh');
    expect(calls[2]).toMatchObject({ url: '/api/v1/me', auth: 'Bearer new-access' });

    const stored = loadStoredSession();
    expect(stored?.accessToken).toBe('new-access');
    expect(stored?.refreshToken).toBe('new-refresh');
    expect(stored?.user.email).toBe(demoUser.email);
  });

  it('clears the session and throws when refresh itself is rejected', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      if (String(input).endsWith('/api/v1/auth/refresh')) return errorResponse(401, 'AUTH_TOKEN_INVALID');
      return errorResponse(401, 'AUTH_TOKEN_EXPIRED', 'token expired');
    });
    vi.stubGlobal('fetch', fetchMock);

    await expect(request<AuthUser>('/me')).rejects.toMatchObject({ status: 401, code: 'AUTH_TOKEN_EXPIRED' });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(loadStoredSession()).toBeNull();
  });

  it('retries at most once when the refreshed token is still rejected', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      if (String(input).endsWith('/api/v1/auth/refresh')) return jsonResponse(envelope(newTokens));
      return errorResponse(401, 'AUTH_TOKEN_EXPIRED', 'token expired');
    });
    vi.stubGlobal('fetch', fetchMock);

    await expect(request<AuthUser>('/me')).rejects.toMatchObject({ status: 401, code: 'AUTH_TOKEN_EXPIRED' });
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it('does not refresh for auth:false requests', async () => {
    const fetchMock = vi.fn(async () => errorResponse(401, 'AUTH_REQUIRED'));
    vi.stubGlobal('fetch', fetchMock);

    await expect(request('/models', { auth: false })).rejects.toBeInstanceOf(ApiError);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('withMediaToken appends token only to same-origin API media URLs', () => {
    expect(withMediaToken('/api/v1/media/abc/play')).toBe('/api/v1/media/abc/play?token=old-access');
    expect(withMediaToken('http://localhost:5173/api/v1/media/abc/play')).toBe(
      'http://localhost:5173/api/v1/media/abc/play?token=old-access',
    );
    expect(withMediaToken('https://sentiluna.linkling.cn/api/v1/media/abc/play')).toBe(
      'https://sentiluna.linkling.cn/api/v1/media/abc/play',
    );
    expect(withMediaToken('https://evil.example/api/v1/media/abc/play')).toBe('https://evil.example/api/v1/media/abc/play');
    expect(withMediaToken('blob:http://localhost:5173/x')).toBe('blob:http://localhost:5173/x');
  });

  it('unwraps the OK envelope and surfaces error envelope code/message/trace_id', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(envelope({ items: [] })))
      .mockResolvedValueOnce(jsonResponse({ code: 'MODEL_NOT_FOUND', message: 'missing', data: null, trace_id: 'tr-9' }, 404));
    vi.stubGlobal('fetch', fetchMock);

    await expect(request<{ items: unknown[] }>('/models')).resolves.toEqual({ items: [] });
    try {
      await request('/admin/models/x');
      throw new Error('should have thrown');
    } catch (error) {
      expect(error).toBeInstanceOf(ApiError);
      expect(error).toMatchObject({ status: 404, code: 'MODEL_NOT_FOUND', message: 'missing', traceId: 'tr-9' });
    }
  });
});
