import { describe, expect, it } from 'vitest';
import { floatToPcm16Bytes, pcm16BytesToFloat32, resampleTo16k, resampleLinear } from './pcm';

describe('PCM helpers', () => {
  it('clamps and serialises samples as little-endian pcm_s16le', () => {
    const bytes = floatToPcm16Bytes(new Float32Array([0, 1, -1, 2, -2]));
    const view = new DataView(bytes.buffer);
    expect(view.getInt16(0, true)).toBe(0);
    expect(view.getInt16(2, true)).toBe(32767);
    // 0x8000 stored as signed -32768
    expect(view.getInt16(4, true)).toBe(-32768);
    expect(view.getInt16(6, true)).toBe(32767);
    expect(view.getInt16(8, true)).toBe(-32768);
  });

  it('round-trips pcm bytes to float samples', () => {
    const floats = new Float32Array([0, 0.5, -0.5, 0.25]);
    const back = pcm16BytesToFloat32(floatToPcm16Bytes(floats).buffer as ArrayBuffer);
    expect(back[0]).toBeCloseTo(0, 5);
    expect(back[1]).toBeCloseTo(0.5, 3);
    expect(back[2]).toBeCloseTo(-0.5, 3);
    expect(back[3]).toBeCloseTo(0.25, 3);
  });

  it('resamples 48 kHz to 16 kHz to one third of the length and preserves shape', () => {
    const input = new Float32Array(4800);
    for (let i = 0; i < input.length; i += 1) input[i] = Math.sin((2 * Math.PI * 100 * i) / 48000);
    const output = resampleTo16k(input, 48000);
    expect(output.length).toBe(1600);
    expect(output[0]).toBeCloseTo(input[0], 5);
    expect(output[800]).toBeCloseTo(input[2400], 3);
  });

  it('returns the same samples at 16 kHz', () => {
    const input = new Float32Array([0.1, 0.2, 0.3]);
    expect(resampleTo16k(input, 16000)).toBe(input);
  });
});

describe('resampleLinear', () => {
  it('resamples 16k frames to 48k and back without throwing', () => {
    const input = new Float32Array(320);
    for (let i = 0; i < input.length; i += 1) input[i] = Math.sin((2 * Math.PI * i) / 32);
    const up = resampleLinear(input, 16000, 48000);
    expect(up.length).toBe(960);
    const down = resampleLinear(up, 48000, 16000);
    expect(down.length).toBe(320);
    expect(Math.abs(down[16] - input[16])).toBeLessThan(0.05);
  });
});
