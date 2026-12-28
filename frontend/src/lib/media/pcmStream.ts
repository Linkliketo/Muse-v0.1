import { floatToPcm16Bytes, TARGET_SAMPLE_RATE } from './pcm';

/** 16 kHz mono s16le, 20 ms per frame = 320 samples = 640 bytes (contract §2.2). */
export const PCM_FRAME_SAMPLES = 320;
export const PCM_FRAME_BYTES = 640;

/**
 * Streaming resampler + 20 ms frame slicer for realtime microphone PCM.
 * Input may arrive at any AudioContext sample rate; output frames are always
 * 16 kHz mono s16le 640-byte chunks suitable for 0x01 WS binary frames.
 */
export class PcmFrameChunker {
  private readonly ratio: number;
  private input = new Float32Array(0);
  private position = 0;
  private pending = new Float32Array(0);

  constructor(inputRate: number) {
    if (!Number.isFinite(inputRate) || inputRate <= 0) {
      throw new Error('PcmFrameChunker requires a positive input sample rate');
    }
    this.ratio = inputRate / TARGET_SAMPLE_RATE;
  }

  reset(): void {
    this.input = new Float32Array(0);
    this.position = 0;
    this.pending = new Float32Array(0);
  }

  /** Push floating-point samples [-1, 1]; returns zero or more 640-byte PCM frames. */
  push(samples: Float32Array): Uint8Array[] {
    if (samples.length === 0) return [];
    const merged = new Float32Array(this.input.length + samples.length);
    merged.set(this.input);
    merged.set(samples, this.input.length);

    const out: number[] = [];
    let pos = this.position;
    while (pos < merged.length) {
      const i0 = Math.floor(pos);
      const frac = pos - i0;
      const a = merged[i0] ?? 0;
      const b = i0 + 1 < merged.length ? merged[i0 + 1] ?? a : a;
      out.push(a + (b - a) * frac);
      pos += this.ratio;
    }
    const drop = Math.min(Math.floor(pos), merged.length);
    this.input = merged.slice(drop);
    this.position = pos - drop;
    return this.append(out);
  }

  /** Flush remaining partial frame, zero-padded to a full 640-byte frame. */
  flush(): Uint8Array[] {
    if (this.pending.length === 0) return [];
    const padded = new Float32Array(PCM_FRAME_SAMPLES);
    padded.set(this.pending);
    this.pending = new Float32Array(0);
    return [new Uint8Array(floatToPcm16Bytes(padded))];
  }

  private append(values: number[]): Uint8Array[] {
    if (values.length === 0) return [];
    const combined = new Float32Array(this.pending.length + values.length);
    combined.set(this.pending);
    combined.set(values, this.pending.length);
    const frames: Uint8Array[] = [];
    let offset = 0;
    while (combined.length - offset >= PCM_FRAME_SAMPLES) {
      const slice = combined.subarray(offset, offset + PCM_FRAME_SAMPLES);
      frames.push(new Uint8Array(floatToPcm16Bytes(slice)));
      offset += PCM_FRAME_SAMPLES;
    }
    this.pending = combined.slice(offset);
    return frames;
  }
}

/** Root-mean-square level (0..1) of a 16 kHz mono s16le PCM frame, used for client silence/VAD hints. */
export function pcmRms(pcm: Uint8Array): number {
  const samples = Math.floor(pcm.byteLength / 2);
  if (samples === 0) return 0;
  const view = new DataView(pcm.buffer, pcm.byteOffset, pcm.byteLength);
  let sum = 0;
  for (let i = 0; i < samples; i += 1) {
    const value = view.getInt16(i * 2, true) / 0x8000;
    sum += value * value;
  }
  return Math.sqrt(sum / samples);
}
