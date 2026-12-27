import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { errorText } from './errorText';
import { ApiError } from './errors';
import { enUS, zhCN, type TranslationKey } from '../i18n/translations';

function translator(dict: Record<TranslationKey, string>) {
  return (key: TranslationKey) => dict[key] ?? key;
}

const fakeDocument = { documentElement: { lang: '' } };

describe('errorText localization', () => {
  beforeEach(() => {
    fakeDocument.documentElement.lang = 'zh-CN';
    vi.stubGlobal('document', fakeDocument);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('maps contract codes to localized copy', () => {
    const zh = translator(zhCN);
    const en = translator(enUS);
    expect(errorText(new ApiError(403, 'CONSENT_NOT_VERIFIED'), zh)).toBe(zhCN['errors.consentNotVerified']);
    expect(errorText(new ApiError(429, 'QUOTA_EXCEEDED'), en)).toBe(enUS['errors.quotaExceeded']);
    expect(errorText(new ApiError(503, 'MODEL_UNAVAILABLE'), zh)).toBe(zhCN['errors.modelUnavailable']);
  });

  it('uses a backend CONSENT_VERIFICATION_FAILED reason only when its language matches the UI', () => {
    const zh = translator(zhCN);
    const en = translator(enUS);
    fakeDocument.documentElement.lang = 'zh-CN';
    expect(errorText(new ApiError(422, 'CONSENT_VERIFICATION_FAILED', '录音太短，请完整朗读授权句。'), zh)).toBe(
      '录音太短，请完整朗读授权句。',
    );
    // English backend message must not leak into the Chinese UI.
    expect(errorText(new ApiError(422, 'CONSENT_VERIFICATION_FAILED', 'Recording too short.'), zh)).toBe(
      zhCN['errors.consentVerifyFailed'],
    );
    fakeDocument.documentElement.lang = 'en-US';
    expect(errorText(new ApiError(422, 'CONSENT_VERIFICATION_FAILED', 'Recording too short.'), en)).toBe(
      'Recording too short.',
    );
    expect(errorText(new ApiError(422, 'CONSENT_VERIFICATION_FAILED', '录音太短'), en)).toBe(
      enUS['errors.consentVerifyFailed'],
    );
  });
});
