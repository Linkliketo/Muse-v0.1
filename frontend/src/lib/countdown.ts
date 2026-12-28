/** Email verification code cooldown helpers (UI-side; backend enforces the real rate limit). */
export const EMAIL_CODE_COOLDOWN_SECONDS = 60;

export function startCountdown(seconds: number = EMAIL_CODE_COOLDOWN_SECONDS): number {
  if (!Number.isFinite(seconds)) return EMAIL_CODE_COOLDOWN_SECONDS;
  return Math.max(0, Math.floor(seconds));
}

export function tickCountdown(current: number): number {
  return current > 0 ? current - 1 : 0;
}

export function canSendEmailCode(remainingSeconds: number): boolean {
  return remainingSeconds <= 0;
}
