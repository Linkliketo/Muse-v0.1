import { ApiError } from './errors';
import type { ApiEnvelope, ApiErrorPayload, TokenPair } from './types';
import {
  clearStoredSession,
  getAccessToken,
  loadStoredSession,
  updateStoredTokens,
} from '../auth/session';

/**
 * Same-origin relative base paths by default. Local dev: Vite proxy forwards
 * /api and /ws to 127.0.0.1:8000. Production: nginx proxies both to FastAPI.
 */
const rawApiBase = import.meta.env.VITE_API_BASE_URL || import.meta.env.VITE_API_BASE || '/api/v1';
export const API_BASE = rawApiBase.replace(/\/$/, '');
export const WS_BASE = (import.meta.env.VITE_WS_BASE_URL || '/ws/v1').replace(/\/$/, '');

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  query?: Record<string, string | number | boolean | undefined>;
  json?: unknown;
  formData?: FormData;
  headers?: Record<string, string>;
  signal?: AbortSignal;
  /** Idempotency-Key header for pass redemption and other idempotent writes. */
  idempotencyKey?: string;
  /** Attach bearer token (default true). */
  auth?: boolean;
}

function buildUrl(path: string, query?: RequestOptions['query']): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  const search = new URLSearchParams();
  if (query) {
    Object.entries(query).forEach(([key, value]) => {
      if (value !== undefined) search.set(key, String(value));
    });
  }
  const qs = search.toString();
  return `${API_BASE}${normalizedPath}${qs ? `?${qs}` : ''}`;
}

function isEnvelope<T>(payload: unknown): payload is ApiEnvelope<T> {
  return (
    typeof payload === 'object' &&
    payload !== null &&
    'code' in payload &&
    'data' in payload &&
    typeof (payload as { code?: unknown }).code === 'string'
  );
}

function pickErrorMessage(payload: ApiErrorPayload | undefined, fallback: string): string {
  if (!payload) return fallback;
  if (typeof payload.message === 'string' && payload.message.trim()) return payload.message;
  return fallback;
}

async function parseError(response: Response): Promise<ApiError> {
  let payload: ApiErrorPayload | undefined;
  try {
    payload = (await response.json()) as ApiErrorPayload;
  } catch {
    payload = undefined;
  }
  const code =
    (payload && typeof payload.code === 'string' && payload.code) ||
    (response.status === 401
      ? 'AUTH_REQUIRED'
      : response.status === 403
        ? 'AUTH_FORBIDDEN'
        : `HTTP_${response.status}`);
  const message = pickErrorMessage(payload, response.statusText || `Request failed (${response.status})`);
  return new ApiError(response.status, code, message, payload?.trace_id);
}

function buildHeaders(options: RequestOptions, tokenOverride?: string): Record<string, string> {
  const { headers = {}, auth = true, idempotencyKey, json, formData } = options;
  const finalHeaders: Record<string, string> = {
    Accept: 'application/json',
    ...headers,
  };

  if (auth) {
    const token = tokenOverride ?? getAccessToken();
    if (token && !finalHeaders.Authorization) {
      finalHeaders.Authorization = `Bearer ${token}`;
    }
  }

  const locale = typeof window !== 'undefined' ? window.localStorage.getItem('sentiluna.locale') : null;
  if (locale && !finalHeaders['Accept-Language']) {
    finalHeaders['Accept-Language'] = locale;
  }
  if (idempotencyKey) {
    finalHeaders['Idempotency-Key'] = idempotencyKey;
  }
  if (!formData && json !== undefined) {
    finalHeaders['Content-Type'] = 'application/json';
  }
  return finalHeaders;
}

function buildBody(options: RequestOptions): BodyInit | undefined {
  if (options.formData) return options.formData;
  if (options.json !== undefined) return JSON.stringify(options.json);
  return undefined;
}

async function performFetch(path: string, options: RequestOptions, tokenOverride?: string): Promise<Response> {
  const { method = 'GET', query, signal } = options;
  try {
    return await fetch(buildUrl(path, query), {
      method,
      headers: buildHeaders(options, tokenOverride),
      body: buildBody(options),
      signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError(0, 'NETWORK_ERROR', 'Unable to reach the Sentiluna backend.');
  }
}

async function parseSuccess<T>(response: Response): Promise<T> {
  if (response.status === 204) {
    return undefined as T;
  }
  const contentType = response.headers.get('content-type') || '';
  if (!contentType.includes('application/json')) {
    return (await response.text()) as unknown as T;
  }
  const payload: unknown = await response.json();
  if (isEnvelope<T>(payload)) {
    if (payload.code !== 'OK' && payload.code !== 'SUCCESS') {
      throw new ApiError(response.status, payload.code, payload.message, payload.trace_id);
    }
    return payload.data;
  }
  return payload as T;
}

let refreshInFlight: Promise<TokenPair | null> | null = null;

async function refreshAccessToken(): Promise<TokenPair | null> {
  if (refreshInFlight) return refreshInFlight;
  const session = loadStoredSession();
  if (!session?.refreshToken) return null;

  refreshInFlight = (async () => {
    try {
      const response = await fetch(`${API_BASE}/auth/refresh`, {
        method: 'POST',
        headers: {
          Accept: 'application/json',
          'Content-Type': 'application/json',
          ...(typeof window !== 'undefined' && window.localStorage.getItem('sentiluna.locale')
            ? { 'Accept-Language': window.localStorage.getItem('sentiluna.locale') as string }
            : {}),
        },
        body: JSON.stringify({ refresh_token: session.refreshToken }),
      });
      if (!response.ok) {
        if (response.status === 401 || response.status === 403) clearStoredSession();
        return null;
      }
      const payload: unknown = await response.json();
      let data: TokenPair | null = null;
      if (isEnvelope<TokenPair>(payload)) {
        if (payload.code !== 'OK') {
          clearStoredSession();
          return null;
        }
        data = payload.data;
      } else if (payload && typeof payload === 'object') {
        data = payload as TokenPair;
      }
      if (!data || typeof data.access_token !== 'string' || typeof data.refresh_token !== 'string') {
        return null;
      }
      updateStoredTokens(data);
      return data;
    } catch {
      return null;
    } finally {
      refreshInFlight = null;
    }
  })();

  return refreshInFlight;
}

/**
 * Unified fetch wrapper:
 * - unwraps contract envelope `{code, message, data, trace_id}` (code === "OK");
 * - throws ApiError(status, code, message, traceId) with parsed error code;
 * - on 401 (non-auth endpoints) refreshes the token pair once and retries once;
 * - FormData bodies are never given a manual Content-Type.
 */
export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { auth = true } = options;
  let response = await performFetch(path, options);

  if (response.status === 401 && auth && !path.startsWith('/auth/')) {
    const refreshed = await refreshAccessToken();
    if (refreshed) {
      response = await performFetch(path, options, refreshed.access_token);
    }
  }

  if (!response.ok) {
    throw await parseError(response);
  }
  return parseSuccess<T>(response);
}

export function buildWsUrl(sessionId: string, token: string): string {
  const suffix = `/sessions/${encodeURIComponent(sessionId)}?token=${encodeURIComponent(token)}`;
  if (/^wss?:\/\//i.test(WS_BASE)) return `${WS_BASE}${suffix}`;
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const path = WS_BASE.startsWith('/') ? WS_BASE : `/${WS_BASE}`;
  return `${protocol}//${window.location.host}${path}${suffix}`;
}

/**
 * Contract v0.1.0: media endpoints accept `?token=<access_token>` for
 * `<img>/<audio>/<video>` elements that cannot send Authorization headers.
 * Blob/data URLs from Mock mode are returned untouched.
 */
export function withMediaToken(url: string | null | undefined): string {
  if (!url) return '';
  const apiPath = API_BASE.startsWith('/') ? API_BASE : '';
  const isApiUrl = url.startsWith('/api/') || (apiPath !== '' && url.startsWith(`${apiPath}/`));
  if (!isApiUrl && !/^https?:\/\//i.test(url)) return url;
  const token = getAccessToken();
  if (!token) return url;
  try {
    const absolute = /^https?:\/\//i.test(url);
    const parsed = new URL(url, window.location.origin);
    // Never leak the access token to a third-party origin via an absolute media URL.
    if (absolute && parsed.origin !== window.location.origin) return url;
    const matchesApi = parsed.pathname.startsWith('/api/') || (apiPath !== '' && parsed.pathname.startsWith(`${apiPath}/`));
    if (!matchesApi) return url;
    parsed.searchParams.set('token', token);
    return absolute ? parsed.toString() : `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return url;
  }
}
