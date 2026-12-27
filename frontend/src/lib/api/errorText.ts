import type { TranslationKey } from '../i18n/translations';
import { isApiError } from './errors';

type Translate = (key: TranslationKey, params?: Record<string, string | number>) => string;

const CODE_TO_KEY: Record<string, TranslationKey> = {
  NETWORK_ERROR: 'errors.network',
  INTERNAL_ERROR: 'errors.generic',
  HTTP_500: 'errors.generic',
  VALIDATION_ERROR: 'errors.validation',
  AUTH_REQUIRED: 'errors.unauthorized',
  AUTH_TOKEN_INVALID: 'errors.unauthorized',
  AUTH_TOKEN_EXPIRED: 'errors.unauthorized',
  AUTH_INVALID_CREDENTIALS: 'auth.invalidCredentials',
  AUTH_EMAIL_TAKEN: 'auth.emailTaken',
  AUTH_FORBIDDEN: 'errors.forbidden',
  AUTH_RATE_LIMITED: 'errors.rateLimited',
  RESOURCE_NOT_FOUND: 'errors.notFound',
  CONSENT_NOT_VERIFIED: 'errors.consentNotVerified',
  CONSENT_CHALLENGE_INVALID: 'errors.consentChallengeInvalid',
  CONSENT_VERIFICATION_FAILED: 'errors.consentVerifyFailed',
  MODEL_NOT_FOUND: 'errors.notFound',
  MODEL_NOT_AVAILABLE: 'errors.modelUnavailable',
  MODEL_UNSUPPORTED_MODE: 'errors.modelUnsupportedMode',
  MODEL_UNAVAILABLE: 'errors.modelUnavailable',
  PASS_REQUIRED: 'errors.passRequired',
  PASS_LOGIN_REQUIRED: 'errors.unauthorized',
  ENTITLEMENT_REQUIRED: 'errors.entitlementRequired',
  ENTITLEMENT_EXPIRED: 'errors.entitlementExpired',
  QUOTA_EXCEEDED: 'errors.quotaExceeded',
  QUEUE_BUSY: 'errors.queueBusy',
  QUEUE_FULL: 'errors.queueFull',
  QUEUE_TIMEOUT: 'errors.queueTimeout',
  FILE_INVALID_TYPE: 'errors.fileInvalidType',
  FILE_TOO_LARGE: 'errors.fileTooLarge',
};

const MESSAGE_FIRST_CODES = new Set(['CONSENT_VERIFICATION_FAILED']);

/** Map contract error codes to localized UI copy, falling back to server message. */
export function errorText(error: unknown, t: Translate): string {
  if (!isApiError(error)) return t('errors.generic');
  if (MESSAGE_FIRST_CODES.has(error.code) && error.message) return error.message;
  const key = CODE_TO_KEY[error.code];
  if (key) return t(key);
  if (error.message) return error.message;
  return t('errors.generic');
}
