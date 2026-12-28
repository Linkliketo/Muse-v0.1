import { useCallback, useEffect, useState } from 'react';
import { canSendEmailCode, startCountdown, tickCountdown } from '../countdown';

export function useCountdown(totalSeconds: number): {
  remaining: number;
  isRunning: boolean;
  canSend: boolean;
  start: () => void;
  reset: () => void;
} {
  const [remaining, setRemaining] = useState(0);

  useEffect(() => {
    if (remaining <= 0) return;
    const timer = window.setTimeout(() => {
      setRemaining((value) => tickCountdown(value));
    }, 1000);
    return () => window.clearTimeout(timer);
  }, [remaining]);

  const start = useCallback(() => {
    setRemaining(startCountdown(totalSeconds));
  }, [totalSeconds]);

  const reset = useCallback(() => setRemaining(0), []);

  return {
    remaining,
    isRunning: remaining > 0,
    canSend: canSendEmailCode(remaining),
    start,
    reset,
  };
}
