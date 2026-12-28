import { describe, expect, it } from 'vitest';
import { EMAIL_CODE_COOLDOWN_SECONDS, canSendEmailCode, startCountdown, tickCountdown } from './countdown';

describe('email verification code countdown', () => {
  it('starts at 60 seconds and ticks down to 0 without going negative', () => {
    expect(EMAIL_CODE_COOLDOWN_SECONDS).toBe(60);
    let remaining = startCountdown(EMAIL_CODE_COOLDOWN_SECONDS);
    expect(remaining).toBe(60);
    expect(canSendEmailCode(remaining)).toBe(false);
    const seen: number[] = [];
    for (let i = 0; i < 62; i += 1) {
      remaining = tickCountdown(remaining);
      seen.push(remaining);
    }
    expect(seen[0]).toBe(59);
    expect(seen[58]).toBe(1);
    expect(seen[59]).toBe(0);
    expect(seen[60]).toBe(0);
    expect(seen[61]).toBe(0);
    expect(canSendEmailCode(0)).toBe(true);
  });
});
