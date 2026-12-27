import { ApiError } from './errors';
import type { ApiEnvelope, ApiErrorPayload } from './types';
import { getAccessToken } from '../auth/session';

/** All frontend traffic goes through the Vite dev proxy to 127.0.0.1:8000. */
export const API_BASE = import.meta.env.VITE_API_BASE || '/api/v1';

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

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', query, json, formData, headers = {}, signal, idempotencyKey, auth = true } = options;

  const finalHeaders: Record<string, string> = {
    Accept: 'application/json',
    ...headers,
  };

  if (auth) {
    const token = getAccessToken();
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

  let body: BodyInit | undefined;
  if (formData) {
    body = formData;
  } else if (json !== undefined) {
    finalHeaders['Content-Type'] = 'application/json';
    body = JSON.stringify(json);
  }

  let response: Response;
  try {
    response = await fetch(buildUrl(path, query), {
      method,
      headers: finalHeaders,
      body,
      signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError(0, 'NETWORK_ERROR', 'Unable to reach the Sentiluna backend.');
  }

  if (response.status === 204) {
    return undefined as T;
  }

  if (!response.ok) {
    throw await parseError(response);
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

export function buildWsUrl(sessionId: string, token: string): string {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const host = window.location.host;
  return `${protocol}//${host}/ws/v1/sessions/${encodeURIComponent(sessionId)}?token=${encodeURIComponent(token)}`;
}

/**
 * Contract v0.1.0: media endpoints accept `?token=<access_token>` for
 * `<img>/<audio>/<video>` elements that cannot send Authorization headers.
 * Blob/data URLs from Mock mode are returned untouched.
 */
export function withMediaToken(url: string | null | undefined): string {
  if (!url) return '';
  if (!url.startsWith('/api/') && !/^https?:\/\//i.test(url)) return url;
  const token = getAccessToken();
  if (!token) return url;
  try {
    const absolute = /^https?:\/\//i.test(url);
    const parsed = new URL(url, window.location.origin);
    if (!parsed.pathname.startsWith('/api/')) return url;
    parsed.searchParams.set('token', token);
    return absolute ? parsed.toString() : `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return url;
  }
}
