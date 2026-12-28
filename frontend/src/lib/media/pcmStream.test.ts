import { describe, expect, it } from 'vitest';
import { PCM_FRAME_BYTES, PCM_FRAME_SAMPLES, PcmFrameChunker, pcmRms } from './pcmStream';

describe('PcmFrameChunker (16 kHz mono s16le, 20ms = 640B)', () => {
  it('slices 16 kHz float input into exact 640-byte frames with s16le samples', () => {
    const chunker = new PcmFrameChunker(16000);
    const samples = new Float32Array(PCM_FRAME_SAMPLES);
    samples[0] = 0.5;
    samples[1] = -0.5;
    const frames = chunker.push(samples);
    expect(frames).toHaveLength(1);
    expect(frames[0].byteLength).toBe(PCM_FRAME_BYTES);
    const view = new DataView(frames[0].buffer, frames[0].byteOffset, frames[0].byteLength);
    expect(view.getInt16(0, true)).toBe(Math.round(0.5 * 0x7fff));
    expect(view.getInt16(2, true)).toBe(Math.round(-0.5 * 0x8000));
    expect(chunker.push(new Float32Array(0))).toEqual([]);
  });

  it('keeps continuity across arbitrary chunk sizes and emits frames once 320 samples accumulate', () => {
    const chunker = new PcmFrameChunker(16000);
    const first = chunker.push(new Float32Array(100));
    expect(first).toHaveLength(0);
    const second = chunker.push(new Float32Array(100));
    expect(second).toHaveLength(0);
    const third = chunker.push(new Float32Array(120));
    expect(third).toHaveLength(1);
    expect(third[0].byteLength).toBe(PCM_FRAME_BYTES);
    const next = chunker.push(new Float32Array(640));
    expect(next).toHaveLength(2);
    expect(next.every((frame) => frame.byteLength === PCM_FRAME_BYTES)).toBe(true);
  });

  it('resamples 48 kHz input down to 16 kHz at 3:1', () => {
    const chunker = new PcmFrameChunker(48000);
    const frames = chunker.push(new Float32Array(960)); // 20 ms @ 48k -> 320 samples @ 16k
    expect(frames).toHaveLength(1);
    expect(frames[0].byteLength).toBe(PCM_FRAME_BYTES);
  });

  it('computes PCM RMS for silence hints', () => {
    expect(pcmRms(new Uint8Array(PCM_FRAME_BYTES))).toBe(0);
    const loud = new Uint8Array(PCM_FRAME_BYTES);
    const view = new DataView(loud.buffer);
    for (let i = 0; i < 320; i += 1) view.setInt16(i * 2, 32767, true);
    expect(pcmRms(loud)).toBeGreaterThan(0.9);
  });

  it('zero-pads a final partial frame on flush', () => {
    const chunker = new PcmFrameChunker(16000);
    expect(chunker.push(new Float32Array(100))).toEqual([]);
    const flushed = chunker.flush();
    expect(flushed).toHaveLength(1);
    expect(flushed[0].byteLength).toBe(PCM_FRAME_BYTES);
    expect(Array.from(flushed[0].slice(200, 204))).toEqual([0, 0, 0, 0]);
    expect(chunker.flush()).toEqual([]);
  });
});
