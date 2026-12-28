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
  AUTH_CODE_INVALID: 'auth.codeInvalid',
  AUTH_CODE_EXPIRED: 'auth.codeExpired',
  EMAIL_SEND_FAILED: 'auth.emailSendFailed',
  PASS_APPLICATION_PENDING: 'errors.passApplicationPending',
  PASS_APPLICATION_NOT_PENDING: 'errors.passApplicationNotPending',
  PASS_GRANT_UNAVAILABLE: 'errors.passGrantUnavailable',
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

const CJK_PATTERN = /[\u3400-\u9fff]/;

function currentUiIsChinese(): boolean {
  const lang = typeof document !== 'undefined' ? document.documentElement.lang : '';
  return !lang || lang.toLowerCase().startsWith('zh');
}

/**
 * Map contract error codes to localized UI copy, falling back to server message.
 * CONSENT_VERIFICATION_FAILED may carry a specific localized reason from the backend,
 * but only use it when its language matches the current UI locale.
 */
export function errorText(error: unknown, t: Translate): string {
  if (!isApiError(error)) return t('errors.generic');
  if (error.code === 'CONSENT_VERIFICATION_FAILED') {
    const message = error.message.trim();
    if (message && CJK_PATTERN.test(message) === currentUiIsChinese()) return message;
    return t('errors.consentVerifyFailed');
  }
  const key = CODE_TO_KEY[error.code];
  if (key) return t(key);
  if (error.message) return error.message;
  return t('errors.generic');
}
