import { TARGET_SAMPLE_RATE, pcm16BytesToFloat32 } from './pcm';

/** Media clock alignment helpers (audio master clock). */
export class MediaClock {
  private anchorMediaMs: number | null = null;
  private anchorCtxSeconds = 0;

  get isAnchored(): boolean {
    return this.anchorMediaMs !== null;
  }

  reset(): void {
    this.anchorMediaMs = null;
    this.anchorCtxSeconds = 0;
  }

  /** Anchor first media timestamp to a context time (seconds); only the first call after reset wins. */
  anchor(mediaTimeMs: number, ctxSeconds: number): void {
    if (this.anchorMediaMs !== null) return;
    this.anchorMediaMs = mediaTimeMs;
    this.anchorCtxSeconds = ctxSeconds;
  }

  /** Re-anchor the master clock to a late/bursty frame so playback resumes from the arrival point. */
  reanchor(mediaTimeMs: number, ctxSeconds: number): void {
    this.anchorMediaMs = mediaTimeMs;
    this.anchorCtxSeconds = ctxSeconds;
  }

  /** Context time (seconds) at which a media timestamp should be presented. */
  ctxTimeFor(mediaTimeMs: number): number | null {
    if (this.anchorMediaMs === null) return null;
    return this.anchorCtxSeconds + (mediaTimeMs - this.anchorMediaMs) / 1000;
  }

  /** Current media timeline position (ms) for a given AudioContext time (seconds). */
  mediaTimeAt(ctxSeconds: number): number | null {
    if (this.anchorMediaMs === null) return null;
    return this.anchorMediaMs + (ctxSeconds - this.anchorCtxSeconds) * 1000;
  }
}

export interface QueuedVideoFrame<T> {
  timestampMs: number;
  frame: T;
}

/**
 * Timestamp-ordered video frame queue. The render loop calls takeDue(mediaTime)
 * on the audio master clock; frames older than maxStaleMs are discarded, and
 * only the newest due frame is drawn (older due frames are dropped) so playback
 * can never accumulate latency.
 */
export class VideoFrameQueue<T> {
  private items: QueuedVideoFrame<T>[] = [];

  get size(): number {
    return this.items.length;
  }

  push(timestampMs: number, frame: T, maxQueue = 180): T[] {
    this.items.push({ timestampMs, frame });
    this.items.sort((a, b) => a.timestampMs - b.timestampMs);
    const dropped: T[] = [];
    while (this.items.length > maxQueue) {
      const removed = this.items.shift();
      if (removed) dropped.push(removed.frame);
    }
    return dropped;
  }

  takeDue(
    mediaTimeMs: number,
    maxStaleMs = 120,
  ): { item: QueuedVideoFrame<T> | null; dropped: T[]; staleNewest: QueuedVideoFrame<T> | null } {
    const dropped: T[] = [];
    const cutoff = mediaTimeMs - maxStaleMs;
    let staleNewest: QueuedVideoFrame<T> | null = null;
    while (this.items.length > 0 && this.items[0].timestampMs < cutoff) {
      const stale = this.items.shift();
      if (stale) {
        staleNewest = stale;
        dropped.push(stale.frame);
      }
    }
    let chosen: QueuedVideoFrame<T> | null = null;
    while (this.items.length > 0 && this.items[0].timestampMs <= mediaTimeMs) {
      if (chosen) dropped.push(chosen.frame);
      chosen = this.items.shift() ?? null;
    }
    return { item: chosen, dropped, staleNewest };
  }

  /** Return the newest queued frame immediately (used before clock anchor / while audio is suspended). */
  takeLatest(): { item: QueuedVideoFrame<T> | null; dropped: T[] } {
    if (this.items.length === 0) return { item: null, dropped: [] };
    const item = this.items[this.items.length - 1];
    const dropped = this.items.slice(0, -1).map((entry) => entry.frame);
    this.items = [];
    return { item, dropped };
  }

  clear(): T[] {
    const frames = this.items.map((item) => item.frame);
    this.items = [];
    return frames;
  }
}

export function isAudioFrameLate(scheduledCtxSeconds: number, nowCtxSeconds: number, toleranceSeconds = 0.035): boolean {
  return scheduledCtxSeconds < nowCtxSeconds - toleranceSeconds;
}

export interface RealtimePlaybackOptions {
  getCanvas: () => HTMLCanvasElement | null;
  onError?: (code: string, message: string) => void;
  /** Test seam; defaults to window.AudioContext / webkitAudioContext. */
  createAudioContext?: () => AudioContext;
  leadSeconds?: number;
  maxStaleFrameMs?: number;
}

type FrameBitmap = ImageBitmap | HTMLImageElement;

function closeBitmap(frame: FrameBitmap): void {
  if (typeof ImageBitmap !== 'undefined' && frame instanceof ImageBitmap) {
    try {
      frame.close();
    } catch {
      /* ignore */
    }
  }
}

/**
 * Realtime reply playback:
 * - 0x02 PCM (16 kHz mono s16le) scheduled on Web Audio at server timestamps
 *   relative to the reply's audio master clock;
 * - 0x03 JPEG decoded with createImageBitmap and drawn to the stage canvas on
 *   the same audio clock, dropping stale frames;
 * - new reply.start / interrupt / dispose clears audio sources, queues and
 *   pending decodes immediately.
 */
export class RealtimePlayback {
  private readonly options: RealtimePlaybackOptions;
  private readonly leadSeconds: number;
  private readonly maxStaleFrameMs: number;
  private readonly audioLateToleranceSeconds = 0.035;
  private ctx: AudioContext | null = null;
  private gain: GainNode | null = null;
  private readonly clock = new MediaClock();
  private readonly videoQueue = new VideoFrameQueue<FrameBitmap>();
  private readonly activeSources = new Set<AudioBufferSourceNode>();
  private rafId: number | null = null;
  private disposed = false;
  private generation = 0;
  private muted = false;
  /** After local barge-in, ignore in-flight audio/video frames until the next reply.start. */
  private ignoreIncoming = false;
  private lastDrawnTimestamp: number | null = null;
  lateAudioFrames = 0;
  reanchoredAudioFrames = 0;
  droppedVideoFrames = 0;
  drawnVideoFrames = 0;

  constructor(options: RealtimePlaybackOptions) {
    this.options = options;
    // Jitter buffer: 350ms lead absorbs public-network bursts (p95 ~140ms, max ~420ms) without starving video/audio.
    this.leadSeconds = options.leadSeconds ?? 0.35;
    this.maxStaleFrameMs = options.maxStaleFrameMs ?? 120;
  }

  /** Must be called from a user gesture (connect/mic click) to allow AudioContext.autoplay. */
  prime(): void {
    if (this.disposed) return;
    const ctx = this.ensureContext();
    if (!ctx) return;
    if (ctx.state === 'suspended') {
      void ctx.resume().catch(() => undefined);
    }
  }

  private ensureContext(): AudioContext | null {
    if (this.ctx) return this.ctx;
    try {
      const Ctor =
        this.options.createAudioContext ??
        (() => {
          const AudioCtor =
            window.AudioContext ??
            (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
          if (!AudioCtor) throw new Error('AudioContext unavailable');
          return new AudioCtor({ latencyHint: 'interactive' });
        });
      const ctx = Ctor();
      const gain = ctx.createGain();
      gain.gain.value = 1;
      gain.connect(ctx.destination);
      this.ctx = ctx;
      this.gain = gain;
      return ctx;
    } catch {
      this.options.onError?.('AUDIO_CONTEXT_FAILED', 'Realtime audio playback could not be initialised');
      return null;
    }
  }

  private setGain(value: number): void {
    if (!this.ctx || !this.gain) return;
    const now = this.ctx.currentTime;
    try {
      this.gain.gain.cancelScheduledValues(now);
      this.gain.gain.setValueAtTime(value, now);
    } catch {
      /* ignore */
    }
    this.muted = value === 0;
  }

  private stopAllAudio(): void {
    for (const source of this.activeSources) {
      source.onended = null;
      try {
        source.stop();
      } catch {
        /* already stopped */
      }
      try {
        source.disconnect();
      } catch {
        /* ignore */
      }
    }
    this.activeSources.clear();
  }

  private clearVideoQueue(): void {
    const dropped = this.videoQueue.clear();
    this.droppedVideoFrames += dropped.length;
    for (const frame of dropped) closeBitmap(frame);
  }

  async handleAudioFrame(payload: ArrayBuffer, timestampMs: number): Promise<void> {
    if (this.disposed || this.ignoreIncoming) return;
    const generation = this.generation;
    const samples = pcm16BytesToFloat32(payload);
    if (samples.length === 0) return;
    const ctx = this.ensureContext();
    if (!ctx) return;
    if (ctx.state === 'suspended') {
      // Do not block the clock anchor on autoplay resume; video must keep rendering even while audio resumes.
      void ctx.resume().catch(() => undefined);
    }
    if (this.disposed || generation !== this.generation) return;
    const now = ctx.currentTime;
    if (!this.clock.isAnchored) {
      this.clock.anchor(timestampMs, now + this.leadSeconds);
    }
    let scheduled = this.clock.ctxTimeFor(timestampMs);
    if (scheduled === null) return;
    if (isAudioFrameLate(scheduled, now, this.audioLateToleranceSeconds)) {
      // Bursty/lagged network delivery: re-anchor the master clock to this late frame and schedule it now
      // instead of dropping audio (which would leave the clock ahead of arrivals and starve video).
      this.lateAudioFrames += 1;
      this.reanchoredAudioFrames += 1;
      this.stopAllAudio();
      const reanchorLead = 0.03;
      this.clock.reanchor(timestampMs, now + reanchorLead);
      scheduled = now + reanchorLead;
    }
    if (this.muted) this.setGain(1);
    const buffer = ctx.createBuffer(1, samples.length, TARGET_SAMPLE_RATE);
    buffer.getChannelData(0).set(samples);
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(this.gain as GainNode);
    const startAt = Math.max(scheduled, now);
    try {
      source.start(startAt);
    } catch {
      return;
    }
    this.activeSources.add(source);
    source.onended = () => {
      this.activeSources.delete(source);
      try {
        source.disconnect();
      } catch {
        /* ignore */
      }
    };
    this.startLoop();
  }

  async handleVideoFrame(payload: ArrayBuffer, timestampMs: number): Promise<void> {
    if (this.disposed || this.ignoreIncoming) return;
    const generation = this.generation;
    let bitmap: FrameBitmap;
    try {
      if (typeof createImageBitmap === 'function') {
        try {
          bitmap = await createImageBitmap(new Blob([payload], { type: 'image/jpeg' }));
        } catch {
          // Some browsers/JPEG edge cases reject createImageBitmap; fall back to an Image element decode.
          bitmap = await this.decodeViaImageElement(payload);
        }
      } else {
        bitmap = await this.decodeViaImageElement(payload);
      }
    } catch {
      this.options.onError?.('WS_BAD_FRAME', 'Invalid JPEG video frame');
      return;
    }
    if (this.disposed || generation !== this.generation || this.ignoreIncoming) {
      closeBitmap(bitmap);
      return;
    }
    const dropped = this.videoQueue.push(timestampMs, bitmap);
    this.droppedVideoFrames += dropped.length;
    for (const frame of dropped) closeBitmap(frame);
    this.startLoop();
  }

  private decodeViaImageElement(payload: ArrayBuffer): Promise<HTMLImageElement> {
    return new Promise((resolve, reject) => {
      const url = URL.createObjectURL(new Blob([payload], { type: 'image/jpeg' }));
      const image = new Image();
      image.onload = () => {
        URL.revokeObjectURL(url);
        resolve(image);
      };
      image.onerror = () => {
        URL.revokeObjectURL(url);
        reject(new Error('JPEG decode failed'));
      };
      image.src = url;
    });
  }

  private startLoop(): void {
    if (this.disposed || this.rafId !== null) return;
    if (typeof requestAnimationFrame !== 'function') return;
    const tick = () => {
      this.rafId = null;
      if (this.disposed) return;
      this.drawDueFrame();
      if (this.videoQueue.size > 0 || this.activeSources.size > 0) {
        this.rafId = requestAnimationFrame(tick);
      }
    };
    this.rafId = requestAnimationFrame(tick);
  }

  private stopLoop(): void {
    if (this.rafId !== null && typeof cancelAnimationFrame === 'function') {
      cancelAnimationFrame(this.rafId);
    }
    this.rafId = null;
  }

  private drawDueFrame(): void {
    if (!this.ctx) return;
    const mediaTime = this.clock.mediaTimeAt(this.ctx.currentTime);
    if (mediaTime === null || this.ctx.state !== 'running') {
      // Before the audio clock anchors (or while audio is suspended), show the newest arrived frame
      // immediately so the stage never stays black waiting for audio.
      const { item, dropped } = this.videoQueue.takeLatest();
      this.droppedVideoFrames += dropped.length;
      for (const frame of dropped) closeBitmap(frame);
      if (item && item.timestampMs !== this.lastDrawnTimestamp) {
        this.lastDrawnTimestamp = item.timestampMs;
        this.drawFrame(item.frame);
      }
      if (item) closeBitmap(item.frame);
      return;
    }
    const { item, dropped, staleNewest } = this.videoQueue.takeDue(mediaTime, this.maxStaleFrameMs);
    this.droppedVideoFrames += dropped.length;
    // If everything is stale (lagging/bursty public network), still draw the newest arrived frame
    // instead of leaving the canvas frozen; queue bloat is still pruned by maxStaleMs.
    const chosen = item ?? staleNewest;
    for (const frame of dropped) {
      if (chosen && frame === chosen.frame) continue;
      closeBitmap(frame);
    }
    if (!chosen) return;
    if (chosen.timestampMs === this.lastDrawnTimestamp) {
      closeBitmap(chosen.frame);
      return;
    }
    this.lastDrawnTimestamp = chosen.timestampMs;
    this.drawFrame(chosen.frame);
    closeBitmap(chosen.frame);
  }

  private drawFrame(frame: FrameBitmap): void {
    const canvas = this.options.getCanvas();
    if (!canvas) return;
    const context = canvas.getContext('2d');
    if (!context) return;
    const width = 'width' in frame ? frame.width : 512;
    const height = 'height' in frame ? frame.height : 512;
    if (width > 0 && height > 0 && (canvas.width !== width || canvas.height !== height)) {
      canvas.width = width;
      canvas.height = height;
    }
    try {
      context.drawImage(frame, 0, 0, canvas.width, canvas.height);
      this.drawnVideoFrames += 1;
    } catch {
      /* ignore draw errors for disposed canvas */
    }
  }

  private clearCanvas(): void {
    const canvas = this.options.getCanvas();
    if (!canvas) return;
    const context = canvas.getContext('2d');
    if (!context) return;
    try {
      context.save();
      context.fillStyle = '#0b0e1a';
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.restore();
    } catch {
      /* ignore */
    }
  }

  /** New reply.start: clear previous unplayed audio + video queues and reset the clock. */
  startReply(): void {
    if (this.disposed) return;
    this.generation += 1;
    this.ignoreIncoming = false;
    this.stopAllAudio();
    this.clock.reset();
    this.clearVideoQueue();
    this.lastDrawnTimestamp = null;
    this.stopLoop();
    this.setGain(1);
  }

  /** Local barge-in / reply.interrupted: silence immediately, clear queues and blank the stage. */
  interrupt(): void {
    if (this.disposed) return;
    this.generation += 1;
    this.ignoreIncoming = true;
    this.stopAllAudio();
    this.clock.reset();
    this.clearVideoQueue();
    this.lastDrawnTimestamp = null;
    this.stopLoop();
    this.setGain(0);
    this.clearCanvas();
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.generation += 1;
    this.stopAllAudio();
    this.clearVideoQueue();
    this.stopLoop();
    this.clearCanvas();
    if (this.ctx) {
      const ctx = this.ctx;
      this.ctx = null;
      this.gain = null;
      try {
        void ctx.close().catch(() => undefined);
      } catch {
        /* ignore */
      }
    }
  }
}
