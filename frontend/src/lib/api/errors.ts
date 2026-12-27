export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly traceId?: string;

  constructor(status: number, code: string, message?: string, traceId?: string) {
    super(message || code);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.traceId = traceId;
  }
}

export function isApiError(value: unknown): value is ApiError {
  return value instanceof ApiError;
}

export function isAbortError(value: unknown): boolean {
  return (
    (value instanceof DOMException && value.name === 'AbortError') ||
    (typeof value === 'object' && value !== null && 'name' in value && (value as { name?: string }).name === 'AbortError')
  );
}

export function errorCode(value: unknown): string | undefined {
  return isApiError(value) ? value.code : undefined;
}
