import { afterEach, describe, expect, it, vi } from 'vitest';
import { MediaClock, PcmRingBuffer, RealtimePlayback, VideoFrameQueue, isAudioFrameLate } from './realtimePlayback';

describe('Realtime media clock (audio master clock)', () => {
  it('aligns media timestamps to AudioContext time with a scheduling lead', () => {
    const clock = new MediaClock();
    expect(clock.isAnchored).toBe(false);
    expect(clock.ctxTimeFor(0)).toBeNull();
    clock.anchor(1000, 5.08);
    expect(clock.ctxTimeFor(1000)).toBeCloseTo(5.08);
    expect(clock.ctxTimeFor(1020)).toBeCloseTo(5.10);
    expect(clock.ctxTimeFor(1100)).toBeCloseTo(5.18);
    expect(clock.mediaTimeAt(5.08)).toBeCloseTo(1000, 6);
    expect(clock.mediaTimeAt(5.13)).toBeCloseTo(1050, 6);
    // only the first anchor wins until reset
    clock.anchor(5000, 9);
    expect(clock.ctxTimeFor(1020)).toBeCloseTo(5.10);
    clock.reset();
    expect(clock.isAnchored).toBe(false);
  });

  it('supports re-anchoring the audio master clock on late/bursty arrivals', () => {
    const clock = new MediaClock();
    clock.anchor(1000, 5.0);
    clock.reanchor(1400, 6.5);
    expect(clock.ctxTimeFor(1400)).toBeCloseTo(6.5);
    expect(clock.ctxTimeFor(1420)).toBeCloseTo(6.52);
    expect(clock.mediaTimeAt(6.5)).toBeCloseTo(1400, 6);
  });

  it('detects late audio frames beyond tolerance', () => {
    expect(isAudioFrameLate(4.90, 5.0)).toBe(true);
    expect(isAudioFrameLate(4.98, 5.0)).toBe(false);
    expect(isAudioFrameLate(5.05, 5.0)).toBe(false);
  });
});

describe('VideoFrameQueue (audio-clock aligned, stale frames dropped)', () => {
  it('returns only the newest due frame and drops superseded/expired frames', () => {
    const queue = new VideoFrameQueue<string>();
    expect(queue.push(0, 'f0')).toEqual([]);
    expect(queue.push(40, 'f40')).toEqual([]);
    expect(queue.push(80, 'f80')).toEqual([]);
    const due = queue.takeDue(95, 120);
    expect(due.item?.frame).toBe('f80');
    expect(due.item?.timestampMs).toBe(80);
    expect(due.dropped).toEqual(['f0', 'f40']);
    expect(queue.size).toBe(0);
  });

  it('drops frames older than maxStaleMs when playback clock jumps ahead', () => {
    const queue = new VideoFrameQueue<string>();
    queue.push(0, 'old0');
    queue.push(40, 'old40');
    queue.push(120, 'new120');
    const due = queue.takeDue(200, 120); // cutoff=80: old0/old40 stale; new120 due
    expect(due.item?.frame).toBe('new120');
    expect(due.dropped).toEqual(['old0', 'old40']);
  });

  it('keeps future frames queued and clears all frames on interrupt/reply reset', () => {
    const queue = new VideoFrameQueue<string>();
    queue.push(200, 'future200');
    queue.push(160, 'future160');
    expect(queue.takeDue(100, 120).item).toBeNull();
    expect(queue.size).toBe(2);
    expect(queue.clear()).toEqual(['future160', 'future200']);
    expect(queue.size).toBe(0);
  });

  it('exposes staleNewest and takeLatest so the newest frame can still be drawn under lag', () => {
    const queue = new VideoFrameQueue<string>();
    queue.push(0, 'old0');
    queue.push(40, 'old40');
    const stale = queue.takeDue(500, 120);
    expect(stale.item).toBeNull();
    expect(stale.staleNewest?.frame).toBe('old40');
    expect(stale.dropped).toEqual(['old0', 'old40']);
    queue.push(600, 'latest600');
    queue.push(560, 'older560');
    queue.push(640, 'latest640');
    const latest = queue.takeLatest();
    expect(latest.item?.frame).toBe('latest640');
    expect(latest.dropped).toEqual(['older560', 'latest600']);
    expect(queue.size).toBe(0);
  });

  it('caps queue length by dropping oldest frames', () => {
    const queue = new VideoFrameQueue<number>();
    const dropped: number[] = [];
    for (let i = 0; i < 5; i += 1) dropped.push(...queue.push(i * 40, i, 3));
    expect(dropped).toEqual([0, 1]);
    expect(queue.size).toBe(3);
  });
});


describe('PcmRingBuffer (continuous PCM queue)', () => {
  it('buffers, shifts, drops oldest on overflow and clears', () => {
    const ring = new PcmRingBuffer(4);
    expect(ring.push(new Float32Array([1, 2, 3]))).toBe(0);
    expect(ring.size).toBe(3);
    expect(ring.shift()).toBe(1);
    expect(ring.push(new Float32Array([4, 5, 6]))).toBe(1);
    expect(ring.size).toBe(4);
    expect([ring.shift(), ring.shift(), ring.shift(), ring.shift()]).toEqual([3, 4, 5, 6]);
    expect(ring.size).toBe(0);
    ring.push(new Float32Array([9, 9]));
    ring.clear();
    expect(ring.size).toBe(0);
  });
});

describe('RealtimePlayback continuous playback + barge-in gate', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function makeHarness(leadSeconds = 0.1) {
    const draws: unknown[] = [];
    let rafCallback: (() => void) | null = null;
    const gain = { value: 1, cancelScheduledValues() {}, setValueAtTime() {} };
    const processor = {
      onaudioprocess: null as ((event: AudioProcessingEvent) => void) | null,
      connect() {},
      disconnect() {},
    };
    const ctx = {
      state: 'running',
      currentTime: 1,
      destination: {},
      createGain: () => ({ gain, connect() {} }),
      createScriptProcessor: () => processor,
      resume: () => Promise.resolve(),
      close: () => Promise.resolve(),
    };
    const canvas = {
      width: 512,
      height: 512,
      getContext: () => ({
        drawImage: (frame: unknown) => draws.push(frame),
        fillStyle: '',
        fillRect() {},
        save() {},
        restore() {},
      }),
    };
    vi.stubGlobal('createImageBitmap', async () => ({ width: 512, height: 512 }));
    vi.stubGlobal('requestAnimationFrame', (cb: () => void) => {
      rafCallback = cb;
      return 1;
    });
    vi.stubGlobal('cancelAnimationFrame', () => undefined);
    const playback = new RealtimePlayback({
      getCanvas: () => canvas as unknown as HTMLCanvasElement,
      createAudioContext: () => ctx as unknown as AudioContext,
      leadSeconds,
    });
    const runProcessor = (samples = 128) => {
      const out = new Float32Array(samples);
      const event = { outputBuffer: { getChannelData: () => out } } as unknown as AudioProcessingEvent;
      processor.onaudioprocess?.(event);
      return out;
    };
    return {
      playback,
      ctx,
      processor,
      draws,
      runProcessor,
      runRaf: () => {
        const cb = rafCallback;
        rafCallback = null;
        cb?.();
      },
    };
  }

  it('ignores late audio/video frames after interrupt until the next reply.start; then pushes/plays again', async () => {
    const h = makeHarness();
    h.playback.startReply();
    await h.playback.handleAudioFrame(new ArrayBuffer(640), 1000);
    expect(h.playback.pushedAudioFrames).toBe(1);

    h.playback.interrupt();
    const framesAfterInterrupt = h.playback.pushedAudioFrames;
    await h.playback.handleAudioFrame(new ArrayBuffer(640), 1000);
    await h.playback.handleVideoFrame(new ArrayBuffer(8), 1030);
    h.runRaf();
    expect(h.playback.pushedAudioFrames).toBe(framesAfterInterrupt);
    expect(h.draws).toHaveLength(0);

    // The next reply.start clears the gate and accepts media again.
    h.playback.startReply();
    await h.playback.handleAudioFrame(new ArrayBuffer(640), 2000);
    expect(h.playback.pushedAudioFrames).toBe(framesAfterInterrupt + 1);
    h.ctx.currentTime = 1.5;
    await h.playback.handleVideoFrame(new ArrayBuffer(8), 2030);
    h.runRaf();
    expect(h.draws.length).toBeGreaterThanOrEqual(1);
    h.playback.dispose();
  });

  it('mixes continuous samples with fade-in, reports underrun and raises adaptive lead by +150ms', async () => {
    const h = makeHarness(0.02);
    const pcm = new ArrayBuffer(640);
    const view = new Int16Array(pcm);
    for (let i = 0; i < view.length; i += 1) view[i] = i % 2 === 0 ? 6000 : -6000;
    h.playback.startReply();
    await h.playback.handleAudioFrame(pcm, 1000);
    expect(h.playback.currentLeadMs).toBe(20);
    h.ctx.currentTime = 1.5;
    const out1 = h.runProcessor(128);
    expect(out1.some((value) => value !== 0)).toBe(true);
    const out2 = h.runProcessor(128);
    expect(out2.some((value) => value !== 0)).toBe(true);
    // Drain the last 64 samples and report drained; next quantum underruns.
    h.runProcessor(128);
    h.runProcessor(128);
    expect(h.playback.underrunCount).toBeGreaterThanOrEqual(1);
    expect(h.playback.currentLeadMs).toBe(170);
    h.playback.dispose();
  });

  it('prebuffers 900ms, steps +150ms on underrun and decays 50ms every 2.5s down to 900ms', async () => {
    const h = makeHarness(0.9);
    const pcm = new ArrayBuffer(640);
    const view = new Int16Array(pcm);
    for (let i = 0; i < view.length; i += 1) view[i] = i % 2 === 0 ? 6000 : -6000;
    h.playback.startReply();
    // 45 x 20ms = 900ms prebuffer is required before playback starts.
    for (let i = 0; i < 45; i += 1) await h.playback.handleAudioFrame(pcm, 1000 + i * 20);
    expect(h.playback.currentLeadMs).toBe(900);
    h.ctx.currentTime = 2.0;
    for (let i = 0; i < 120; i += 1) h.runProcessor(128);
    expect(h.playback.underrunCount).toBeGreaterThanOrEqual(1);
    expect(h.playback.currentLeadMs).toBe(1050);
    // Stable 2.6s later, next frame decays lead by 50ms to 1000ms.
    h.ctx.currentTime = 4.6;
    await h.playback.handleAudioFrame(pcm, 2000);
    expect(h.playback.currentLeadMs).toBe(1000);
    h.ctx.currentTime = 7.2;
    await h.playback.handleAudioFrame(pcm, 3000);
    expect(h.playback.currentLeadMs).toBe(950);
    h.ctx.currentTime = 9.8;
    await h.playback.handleAudioFrame(pcm, 4000);
    expect(h.playback.currentLeadMs).toBe(900);
    h.ctx.currentTime = 12.4;
    await h.playback.handleAudioFrame(pcm, 5000);
    expect(h.playback.currentLeadMs).toBe(900);
    h.playback.dispose();
  });

  it('drains waiters when interrupted/disposed', async () => {
    const h = makeHarness(0.1);
    h.playback.startReply();
    await h.playback.handleAudioFrame(new ArrayBuffer(640), 1000);
    const drained = h.playback.waitForDrained(5000);
    h.playback.interrupt();
    await expect(drained).resolves.toBeUndefined();
    h.playback.dispose();
  });
});
