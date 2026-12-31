import { afterEach, describe, expect, it, vi } from 'vitest';
import { MediaClock, RealtimePlayback, VideoFrameQueue, isAudioFrameLate } from './realtimePlayback';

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


describe('RealtimePlayback barge-in gate (ignoreIncoming)', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function makeHarness() {
    const starts: number[] = [];
    const stops: number[] = [];
    const draws: unknown[] = [];
    let rafCallback: (() => void) | null = null;
    const source = {
      buffer: null as unknown,
      onended: null as (() => void) | null,
      connect() {},
      disconnect() {},
      start(when: number) {
        starts.push(when);
      },
      stop() {
        stops.push(1);
      },
    };
    const gain = {
      value: 1,
      cancelScheduledValues() {},
      setValueAtTime() {},
    };
    const ctx = {
      state: 'running',
      currentTime: 1,
      destination: {},
      createGain: () => ({ gain, connect() {} }),
      createBuffer: (_channels: number, length: number) => ({ getChannelData: () => new Float32Array(length) }),
      createBufferSource: () => source,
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
      leadSeconds: 0.1,
    });
    return {
      playback,
      ctx,
      starts,
      stops,
      draws,
      runRaf: () => {
        const cb = rafCallback;
        rafCallback = null;
        cb?.();
      },
    };
  }

  it('ignores late audio/video frames after interrupt until the next reply.start', async () => {
    const h = makeHarness();
    h.playback.startReply();
    await h.playback.handleAudioFrame(new ArrayBuffer(640), 1000);
    expect(h.starts).toHaveLength(1);

    h.playback.interrupt();
    expect(h.stops.length).toBeGreaterThanOrEqual(1);
    const startsAfterInterrupt = h.starts.length;
    await h.playback.handleAudioFrame(new ArrayBuffer(640), 1000);
    await h.playback.handleVideoFrame(new ArrayBuffer(8), 1030);
    h.runRaf();
    expect(h.starts).toHaveLength(startsAfterInterrupt);
    expect(h.draws).toHaveLength(0);

    // The next reply.start clears the gate and accepts media again.
    h.playback.startReply();
    await h.playback.handleAudioFrame(new ArrayBuffer(640), 2000);
    expect(h.starts.length).toBe(startsAfterInterrupt + 1);
    h.ctx.currentTime = 1.5;
    await h.playback.handleVideoFrame(new ArrayBuffer(8), 2030);
    h.runRaf();
    expect(h.draws.length).toBeGreaterThanOrEqual(1);
    h.playback.dispose();
  });
});
