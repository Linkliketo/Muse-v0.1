import { useEffect, useState } from 'react';

/** Decode a Blob with Web Audio to read its duration in seconds (null if unavailable). */
export function useAudioDuration(source: Blob | null | undefined): number | null {
  const [duration, setDuration] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    setDuration(null);
    if (!source) return;
    const AudioCtor: typeof AudioContext | undefined =
      window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtor) return;
    let context: AudioContext | null = null;
    try {
      context = new AudioCtor();
      const ctx = context;
      source
        .arrayBuffer()
        .then((buffer) => ctx.decodeAudioData(buffer))
        .then((decoded) => {
          if (!cancelled && Number.isFinite(decoded.duration)) setDuration(decoded.duration);
        })
        .catch(() => {
          if (!cancelled) setDuration(null);
        })
        .finally(() => {
          void ctx.close().catch(() => undefined);
        });
    } catch {
      void context?.close().catch(() => undefined);
    }
    return () => {
      cancelled = true;
    };
  }, [source]);

  return duration;
}
