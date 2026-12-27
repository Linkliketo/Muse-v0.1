import { useEffect, useState } from 'react';
import { cn } from '../lib/cn';

interface AudioWaveformProps {
  source: Blob | null | undefined;
  bars?: number;
  className?: string;
  height?: number;
}

const FALLBACK_PEAKS = Array.from({ length: 48 }, (_, index) => 0.25 + 0.55 * Math.abs(Math.sin(index * 0.7) * Math.cos(index * 0.23)));

function computePeaks(buffer: AudioBuffer, bars: number): number[] {
  const channel = buffer.getChannelData(0);
  const bucket = Math.max(1, Math.floor(channel.length / bars));
  const peaks: number[] = [];
  let maxPeak = 0.0001;
  for (let i = 0; i < bars; i += 1) {
    const start = i * bucket;
    const end = Math.min(channel.length, start + bucket);
    let peak = 0;
    for (let j = start; j < end; j += 1) {
      const value = Math.abs(channel[j] ?? 0);
      if (value > peak) peak = value;
    }
    peaks.push(peak);
    if (peak > maxPeak) maxPeak = peak;
  }
  return peaks.map((peak) => Math.max(0.08, Math.min(1, peak / maxPeak)));
}

export function AudioWaveform({ source, bars = 48, className, height = 56 }: AudioWaveformProps) {
  const [peaks, setPeaks] = useState<number[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    setPeaks(null);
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
        .then((arrayBuffer) => ctx.decodeAudioData(arrayBuffer))
        .then((audioBuffer) => {
          if (!cancelled) setPeaks(computePeaks(audioBuffer, bars));
        })
        .catch(() => {
          if (!cancelled) setPeaks(null);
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
  }, [source, bars]);

  const values = peaks ?? FALLBACK_PEAKS.slice(0, bars);
  const width = bars * 6;
  const mid = height / 2;

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none"
      role="img"
      aria-hidden="true"
      className={cn('h-14 w-full', peaks ? 'text-fg-secondary' : 'text-fg-tertiary opacity-50', className)}
    >
      {values.map((peak, index) => {
        const barHeight = Math.max(3, peak * (height - 8));
        return (
          <rect
            key={index}
            x={index * 6 + 1}
            y={mid - barHeight / 2}
            width={4}
            height={barHeight}
            rx={2}
            fill="currentColor"
          />
        );
      })}
    </svg>
  );
}
