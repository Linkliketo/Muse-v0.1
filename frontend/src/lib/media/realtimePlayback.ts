import { TARGET_SAMPLE_RATE, pcm16BytesToFloat32, resampleLinear } from './pcm';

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

  /** Shift the context anchor when audio paused for an underrun/rebuffer gap, keeping video in sync. */
  shiftCtx(seconds: number): void {
    if (this.anchorMediaMs === null) return;
    this.anchorCtxSeconds += seconds;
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

/** Simple float32 ring buffer (used by the ScriptProcessor fallback and unit tests). */
export class PcmRingBuffer {
  private readonly ring: Float32Array;
  private readIndex = 0;
  private writeIndex = 0;
  private count = 0;

  constructor(capacity: number) {
    this.ring = new Float32Array(Math.max(1, Math.floor(capacity)));
  }

  get size(): number {
    return this.count;
  }

  get capacity(): number {
    return this.ring.length;
  }

  /** Push samples; returns how many oldest samples had to be dropped on overflow. */
  push(samples: Float32Array): number {
    let dropped = 0;
    for (let i = 0; i < samples.length; i += 1) {
      if (this.count >= this.ring.length) {
        this.readIndex = (this.readIndex + 1) % this.ring.length;
        this.count -= 1;
        dropped += 1;
      }
      this.ring[this.writeIndex] = samples[i] ?? 0;
      this.writeIndex = (this.writeIndex + 1) % this.ring.length;
      this.count += 1;
    }
    return dropped;
  }

  shift(): number {
    if (this.count <= 0) return 0;
    const value = this.ring[this.readIndex];
    this.readIndex = (this.readIndex + 1) % this.ring.length;
    this.count -= 1;
    return value;
  }

  clear(): void {
    this.readIndex = 0;
    this.writeIndex = 0;
    this.count = 0;
  }
}

const PLAYER_WORKLET_CODE = `
class SentilunaPcmPlayer extends AudioWorkletProcessor {
  constructor() {
    super();
    this.capacity = Math.max(sampleRate * 12, sampleRate * 2);
    this.ring = new Float32Array(this.capacity);
    this.readIndex = 0;
    this.writeIndex = 0;
    this.size = 0;
    this.startAt = Infinity;
    this.rebufferSamples = Math.round(0.9 * sampleRate);
    this.buffering = false;
    this.underrunAt = 0;
    this.fade = 0;
    this.fadeSamples = Math.max(1, Math.round(sampleRate * 0.012));
    this.fadeStep = 1 / this.fadeSamples;
    this.reportedDrained = true;
    this.streamEnded = false;
    this.started = false;
    this.port.onmessage = (event) => {
      const msg = event.data || {};
      if (msg.type === 'push' && msg.samples) {
        const samples = msg.samples;
        for (let i = 0; i < samples.length; i++) {
          if (this.size >= this.capacity) {
            this.readIndex = (this.readIndex + 1) % this.capacity;
            this.size--;
          }
          this.ring[this.writeIndex] = samples[i];
          this.writeIndex = (this.writeIndex + 1) % this.capacity;
          this.size++;
        }
        this.reportedDrained = false;
        this.streamEnded = false;
      } else if (msg.type === 'reset') {
        this.readIndex = 0;
        this.writeIndex = 0;
        this.size = 0;
        this.startAt = Infinity;
        this.buffering = false;
        this.underrunAt = 0;
        this.fade = 0;
        this.reportedDrained = true;
        this.streamEnded = false;
        this.started = false;
      } else if (msg.type === 'start') {
        this.startAt = typeof msg.startAt === 'number' ? msg.startAt : Infinity;
        this.buffering = false;
        this.underrunAt = 0;
        this.fade = 0;
        this.streamEnded = false;
        this.started = false;
      } else if (msg.type === 'end') {
        this.streamEnded = true;
      } else if (msg.type === 'config') {
        if (typeof msg.rebufferSamples === 'number' && msg.rebufferSamples > 0) {
          this.rebufferSamples = Math.round(msg.rebufferSamples);
        }
        if (typeof msg.fadeSamples === 'number' && msg.fadeSamples > 0) {
          this.fadeSamples = Math.max(1, Math.round(msg.fadeSamples));
          this.fadeStep = 1 / this.fadeSamples;
        }
      }
    };
  }

  process(inputs, outputs) {
    const out = outputs[0] && outputs[0][0];
    if (!out) return true;
    const t = currentTime;
    if (!this.started) {
      if (t >= this.startAt && this.size >= this.rebufferSamples) {
        this.started = true;
        this.buffering = false;
        this.underrunAt = 0;
        this.fade = 0;
        this.port.postMessage({ type: 'started', at: t });
      } else {
        out.fill(0);
        return true;
      }
    }
    if (this.buffering) {
      if (this.size >= this.rebufferSamples) {
        this.buffering = false;
        const gapSeconds = this.underrunAt > 0 ? Math.max(0, t - this.underrunAt) : 0;
        this.underrunAt = 0;
        this.fade = 0;
        this.port.postMessage({ type: 'resumed', gapSeconds });
      } else {
        out.fill(0);
        return true;
      }
    }
    if (this.size <= 0) {
      out.fill(0);
      if (!this.streamEnded && this.underrunAt <= 0) {
        this.underrunAt = t;
        this.buffering = true;
        this.port.postMessage({ type: 'underrun', at: t });
      }
      return true;
    }
    let wrote = 0;
    for (let i = 0; i < out.length; i++) {
      if (this.size <= 0) {
        for (let j = i; j < out.length; j++) out[j] = 0;
        if (!this.streamEnded && this.underrunAt <= 0) {
          this.underrunAt = t;
          this.buffering = true;
          this.port.postMessage({ type: 'underrun', at: t });
        }
        break;
      }
      let value = this.ring[this.readIndex];
      this.readIndex = (this.readIndex + 1) % this.capacity;
      this.size--;
      if (this.fade < 1) {
        this.fade = Math.min(1, this.fade + this.fadeStep);
        value *= this.fade;
      }
      out[i] = value;
      wrote++;
    }
    if (this.size <= 0 && wrote > 0 && !this.reportedDrained) {
      this.reportedDrained = true;
      this.port.postMessage({ type: 'drained' });
    }
    return true;
  }
}
registerProcessor('sentiluna-pcm-player', SentilunaPcmPlayer);
`;

export interface RealtimePlaybackEvent {
  type: 'start' | 'started' | 'lead' | 'underrun' | 'resumed' | 'drained' | 'reset';
  at: number;
  value?: number;
}

export interface RealtimePlaybackDiagnostics {
  underrunCount: number;
  maxBufferLagMs: number;
  lateAudioFrames: number;
  currentLeadMs: number;
  pushedAudioFrames: number;
  drawnVideoFrames: number;
  droppedVideoFrames: number;
  totalUnderrunGapMs: number;
  events: RealtimePlaybackEvent[];
}

export interface RealtimePlaybackOptions {
  getCanvas: () => HTMLCanvasElement | null;
  onError?: (code: string, message: string) => void;
  /** Test seam; defaults to window.AudioContext / webkitAudioContext. */
  createAudioContext?: () => AudioContext;
  /** Initial jitter buffer lead in seconds (default 0.9s). */
  leadSeconds?: number;
  /** Maximum adaptive lead in seconds (default 1.4s). */
  maxLeadSeconds?: number;
  /** Lead increment per underrun in ms (default 150ms). */
  leadStepMs?: number;
  /** Lead decay step in ms (default 50ms). */
  leadDecayStepMs?: number;
  /** Stable interval in seconds before each decay step (default 2.5s). */
  leadDecayIntervalSeconds?: number;
  /** Fade-in duration in ms after start/underrun resume (default 12ms). */
  fadeInMs?: number;
  maxStaleFrameMs?: number;
}

type FrameBitmap = ImageBitmap | HTMLImageElement;
type PlayerMessage = {
  type?: string;
  samples?: Float32Array;
  startAt?: number;
  rebufferSamples?: number;
  gapSeconds?: number;
  at?: number;
  fadeSamples?: number;
};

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
 * - 0x02 PCM (16 kHz mono s16le) is appended into a continuous ring buffer played by an AudioWorklet
 *   (ScriptProcessor fallback). Frames are never scheduled as separate 20ms sources and small network
 *   jitter never stops currently playing audio; underruns fade in/out and trigger adaptive re-buffering
 *   (initial lead 550ms, rising to 800ms on underrun, slowly decaying back when stable).
 * - 0x03 JPEG is decoded with createImageBitmap and drawn on the same audio master clock, keeping the
 *   newest due frame / latest stale frame so the stage never freezes on bursty public networks.
 * - interrupt ignores in-flight frames until the next reply.start.
 */
export class RealtimePlayback {
  private readonly options: RealtimePlaybackOptions;
  private readonly initialLeadMs: number;
  private readonly maxLeadMs: number;
  private readonly leadStepMs: number;
  private readonly leadDecayStepMs: number;
  private readonly leadDecayIntervalSeconds: number;
  private readonly fadeInMs: number;
  private readonly maxStaleFrameMs: number;
  private ctx: AudioContext | null = null;
  private gain: GainNode | null = null;
  private workletNode: AudioWorkletNode | null = null;
  private fallbackProcessor: ScriptProcessorNode | null = null;
  private playerReady = false;
  private playerPromise: Promise<boolean> | null = null;
  private pumping = false;
  private pendingAudio: Array<{ samples: Float32Array; timestampMs: number }> = [];
  private fallbackRing: PcmRingBuffer | null = null;
  private fallbackStartAt = Infinity;
  private fallbackBuffering = false;
  private fallbackStarted = false;
  private fallbackUnderrunAt = 0;
  private fallbackFade = 0;
  private fallbackRebufferSamples = TARGET_SAMPLE_RATE * 0.9;
  private fallbackFadeSamples = Math.round(TARGET_SAMPLE_RATE * 0.012);
  private fallbackReportedDrained = true;
  private fallbackStreamEnded = false;
  private fallbackSilentSource: ConstantSourceNode | null = null;

  private readonly clock = new MediaClock();
  private readonly videoQueue = new VideoFrameQueue<FrameBitmap>();
  private rafId: number | null = null;
  private disposed = false;
  private generation = 0;
  private muted = false;
  /** After local barge-in, ignore in-flight audio/video frames until the next reply.start. */
  private ignoreIncoming = false;
  private replyHasAudio = false;
  private audioDrained = true;
  private drainedWaiters: Array<{ finish: () => void; timer: ReturnType<typeof setTimeout> | null }> = [];
  private lastDrawnTimestamp: number | null = null;
  private lastUnderrunAt = -Infinity;
  private lastLeadDecayAt = -Infinity;
  private replyFirstTimestampMs: number | null = null;

  // Diagnostics (also covered by unit/Playwright tests).
  currentLeadMs: number;
  lateAudioFrames = 0;
  reanchoredAudioFrames = 0;
  droppedVideoFrames = 0;
  drawnVideoFrames = 0;
  pushedAudioFrames = 0;
  underrunCount = 0;
  totalUnderrunGapMs = 0;
  maxBufferLagMs = 0;
  private eventLog: RealtimePlaybackEvent[] = [];

  constructor(options: RealtimePlaybackOptions) {
    this.options = options;
    // Initial jitter buffer: 900ms absorbs public long-reply bursts (benchmark max arrival offset ~1.3s).
    this.initialLeadMs = Math.round((options.leadSeconds ?? 0.9) * 1000);
    this.maxLeadMs = Math.max(this.initialLeadMs, Math.round((options.maxLeadSeconds ?? 1.4) * 1000));
    this.leadStepMs = Math.max(0, options.leadStepMs ?? 150);
    this.leadDecayStepMs = Math.max(1, options.leadDecayStepMs ?? 50);
    this.leadDecayIntervalSeconds = Math.max(0.1, options.leadDecayIntervalSeconds ?? 2.5);
    this.fadeInMs = Math.min(15, Math.max(8, options.fadeInMs ?? 12));
    this.currentLeadMs = this.initialLeadMs;
    this.fallbackRebufferSamples = Math.round(this.initialLeadMs * TARGET_SAMPLE_RATE / 1000);
    this.fallbackFadeSamples = Math.max(1, Math.round(TARGET_SAMPLE_RATE * this.fadeInMs / 1000));
    this.maxStaleFrameMs = options.maxStaleFrameMs ?? 120;
  }

  private recordEvent(type: RealtimePlaybackEvent['type'], value?: number): void {
    const at = typeof performance !== 'undefined' ? performance.now() : Date.now();
    this.eventLog.push({ type, at, ...(value !== undefined ? { value } : {}) });
    if (this.eventLog.length > 400) this.eventLog.splice(0, this.eventLog.length - 400);
  }

  getDiagnostics(): RealtimePlaybackDiagnostics {
    return {
      underrunCount: this.underrunCount,
      maxBufferLagMs: this.maxBufferLagMs,
      lateAudioFrames: this.lateAudioFrames,
      currentLeadMs: this.currentLeadMs,
      pushedAudioFrames: this.pushedAudioFrames,
      drawnVideoFrames: this.drawnVideoFrames,
      droppedVideoFrames: this.droppedVideoFrames,
      totalUnderrunGapMs: this.totalUnderrunGapMs,
      events: this.eventLog.map((event) => ({ ...event })),
    };
  }

  /** Must be called from a user gesture (connect/mic click) to allow AudioContext.autoplay. */
  prime(): void {
    if (this.disposed) return;
    const ctx = this.ensureContext();
    if (!ctx) return;
    if (ctx.state === 'suspended') {
      void ctx.resume().catch(() => undefined);
    }
    void this.ensurePlayer(ctx);
  }

  private ensureContext(): AudioContext | null {
    if (this.ctx) return this.ctx;
    try {
      let ctx: AudioContext;
      if (this.options.createAudioContext) {
        ctx = this.options.createAudioContext();
      } else {
        const AudioCtor =
          window.AudioContext ??
          (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
        if (!AudioCtor) throw new Error('AudioContext unavailable');
        try {
          ctx = new AudioCtor({ sampleRate: TARGET_SAMPLE_RATE, latencyHint: 'interactive' });
        } catch {
          // Safari/older browsers may reject 16k contexts; fall back to device rate and resample PCM on main thread.
          ctx = new AudioCtor({ latencyHint: 'interactive' });
        }
      }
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

  private ensurePlayer(ctx: AudioContext): Promise<boolean> {
    if (this.playerReady) return Promise.resolve(true);
    if (this.playerPromise) return this.playerPromise;
    this.playerPromise = this.setupPlayer(ctx).then((ok) => {
      if (!ok) this.playerPromise = null;
      return ok;
    });
    return this.playerPromise;
  }

  private async setupPlayer(ctx: AudioContext): Promise<boolean> {
    const WorkletCtor =
      typeof AudioWorkletNode !== 'undefined'
        ? AudioWorkletNode
        : (globalThis as unknown as { AudioWorkletNode?: typeof AudioWorkletNode }).AudioWorkletNode;
    if (ctx.audioWorklet && typeof WorkletCtor === 'function' && typeof Blob !== 'undefined' && typeof URL !== 'undefined') {
      try {
        const blob = new Blob([PLAYER_WORKLET_CODE], { type: 'application/javascript' });
        const url = URL.createObjectURL(blob);
        try {
          await ctx.audioWorklet.addModule(url);
        } finally {
          URL.revokeObjectURL(url);
        }
        if (this.disposed) return false;
        const node = new WorkletCtor(ctx, 'sentiluna-pcm-player', {
          numberOfInputs: 0,
          numberOfOutputs: 1,
          outputChannelCount: [1],
        });
        node.port.onmessage = (event: MessageEvent) => this.handlePlayerMessage(event.data as PlayerMessage);
        node.connect(this.gain as GainNode);
        this.workletNode = node;
        this.playerReady = true;
        this.sendConfig();
        return true;
      } catch {
        /* fall through to ScriptProcessor */
      }
    }
    if (typeof (ctx as unknown as { createScriptProcessor?: AudioContext['createScriptProcessor'] }).createScriptProcessor === 'function') {
      try {
        const processor = ctx.createScriptProcessor(1024, 1, 1);
        const ctxRate = ctx.sampleRate || TARGET_SAMPLE_RATE;
        this.fallbackRing = new PcmRingBuffer(ctxRate * 12);
        this.fallbackProcessor = processor;
        if (typeof (ctx as unknown as { createConstantSource?: AudioContext['createConstantSource'] }).createConstantSource === 'function') {
          try {
            const silent = ctx.createConstantSource();
            silent.offset.value = 0;
            silent.connect(processor);
            silent.start();
            this.fallbackSilentSource = silent;
          } catch {
            this.fallbackSilentSource = null;
          }
        }
        processor.onaudioprocess = (event: AudioProcessingEvent) => {
          if (this.disposed) return;
          const out = event.outputBuffer.getChannelData(0);
          this.renderFallback(out, this.ctx ? this.ctx.currentTime : 0);
        };
        processor.connect(this.gain as GainNode);
        this.playerReady = true;
        this.sendConfig();
        return true;
      } catch {
        /* no audio player available */
      }
    }
    return false;
  }

  private outputSampleRate(): number {
    return this.ctx?.sampleRate || TARGET_SAMPLE_RATE;
  }

  private sendConfig(): void {
    const rate = this.outputSampleRate();
    const rebufferSamples = Math.max(1, Math.round((this.currentLeadMs * rate) / 1000));
    const fadeSamples = Math.max(1, Math.round((this.fadeInMs * rate) / 1000));
    this.fallbackRebufferSamples = rebufferSamples;
    this.fallbackFadeSamples = fadeSamples;
    this.postToPlayer({ type: 'config', rebufferSamples, fadeSamples });
  }

  private postToPlayer(message: PlayerMessage): void {
    if (this.workletNode) {
      try {
        this.workletNode.port.postMessage(message);
      } catch {
        /* ignore */
      }
      return;
    }
    if (!this.fallbackProcessor) return;
    if (message.type === 'reset') {
      this.fallbackRing?.clear();
      this.fallbackStartAt = Infinity;
      this.fallbackBuffering = false;
      this.fallbackStarted = false;
      this.fallbackUnderrunAt = 0;
      this.fallbackFade = 0;
      this.fallbackReportedDrained = true;
      this.fallbackStreamEnded = false;
    } else if (message.type === 'start') {
      this.fallbackStartAt = typeof message.startAt === 'number' ? message.startAt : Infinity;
      this.fallbackBuffering = false;
      this.fallbackStarted = false;
      this.fallbackUnderrunAt = 0;
      this.fallbackFade = 0;
      this.fallbackStreamEnded = false;
    } else if (message.type === 'end') {
      this.fallbackStreamEnded = true;
    } else if (message.type === 'push' && message.samples) {
      this.fallbackRing?.push(message.samples);
      this.fallbackReportedDrained = false;
      this.fallbackStreamEnded = false;
    } else if (message.type === 'config') {
      if (message.rebufferSamples) this.fallbackRebufferSamples = Math.round(message.rebufferSamples);
      if (message.fadeSamples) this.fallbackFadeSamples = Math.max(1, Math.round(message.fadeSamples));
    }
  }

  private handlePlayerMessage(message: PlayerMessage): void {
    switch (message.type) {
      case 'started': {
        if (this.replyFirstTimestampMs !== null && typeof message.at === 'number') {
          this.clock.reanchor(this.replyFirstTimestampMs, message.at);
          this.recordEvent('started', this.clock.ctxTimeFor(this.replyFirstTimestampMs) ?? undefined);
        }
        break;
      }
      case 'underrun': {
        this.underrunCount += 1;
        this.lastUnderrunAt = this.ctx ? this.ctx.currentTime : 0;
        this.recordEvent('underrun', this.currentLeadMs);
        const nextLead = Math.min(this.maxLeadMs, this.currentLeadMs + this.leadStepMs);
        if (nextLead > this.currentLeadMs) {
          this.currentLeadMs = nextLead;
          this.recordEvent('lead', this.currentLeadMs);
          this.sendConfig();
        }
        break;
      }
      case 'resumed': {
        const gapSeconds = typeof message.gapSeconds === 'number' ? Math.max(0, message.gapSeconds) : 0;
        this.recordEvent('resumed', gapSeconds * 1000);
        if (gapSeconds > 0) {
          this.totalUnderrunGapMs += gapSeconds * 1000;
          this.clock.shiftCtx(gapSeconds);
        }
        break;
      }
      case 'drained': {
        this.audioDrained = true;
        this.recordEvent('drained');
        this.resolveDrained();
        break;
      }
      default:
        break;
    }
  }

  private resolveDrained(): void {
    const waiters = this.drainedWaiters;
    this.drainedWaiters = [];
    for (const waiter of waiters) {
      if (waiter.timer !== null) {
        globalThis.clearTimeout(waiter.timer);
        waiter.timer = null;
      }
      try {
        waiter.finish();
      } catch {
        /* ignore */
      }
    }
  }

  /** Signal reply.done: an empty buffer after draining is the normal end, not an underrun. */
  markReplyDone(): void {
    if (this.disposed) return;
    this.postToPlayer({ type: 'end' });
    if (this.audioDrained && this.pendingAudio.length === 0 && !this.pumping) {
      this.resolveDrained();
    }
  }

  /** Resolves when the current reply's buffered audio has drained (or on timeout / no audio). */
  waitForDrained(timeoutMs = 2500): Promise<void> {
    const pendingWork = this.pendingAudio.length > 0 || this.pumping;
    if (!pendingWork && (!this.replyHasAudio || this.audioDrained)) {
      return Promise.resolve();
    }
    return new Promise((resolve) => {
      let settled = false;
      const entry: { finish: () => void; timer: ReturnType<typeof setTimeout> | null } = { finish: () => {}, timer: null };
      const finish = () => {
        if (settled) return;
        settled = true;
        if (entry.timer !== null) {
          globalThis.clearTimeout(entry.timer);
          entry.timer = null;
        }
        resolve();
      };
      entry.finish = finish;
      entry.timer = globalThis.setTimeout(() => {
        const index = this.drainedWaiters.indexOf(entry);
        if (index >= 0) this.drainedWaiters.splice(index, 1);
        finish();
      }, timeoutMs);
      this.drainedWaiters.push(entry);
    });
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

  private clearVideoQueue(): void {
    const dropped = this.videoQueue.clear();
    this.droppedVideoFrames += dropped.length;
    for (const frame of dropped) closeBitmap(frame);
  }

  async handleAudioFrame(payload: ArrayBuffer, timestampMs: number): Promise<void> {
    if (this.disposed || this.ignoreIncoming) return;
    const samples = pcm16BytesToFloat32(payload);
    if (samples.length === 0) return;
    const ctx = this.ensureContext();
    if (!ctx) return;
    if (ctx.state === 'suspended') {
      // Do not block buffering/clock anchor on autoplay resume; video must keep rendering.
      void ctx.resume().catch(() => undefined);
    }
    if (this.disposed || this.ignoreIncoming) return;
    this.pendingAudio.push({ samples, timestampMs });
    await this.pumpPendingAudio();
  }

  private async pumpPendingAudio(): Promise<void> {
    if (this.pumping) return;
    if (this.pendingAudio.length === 0) return;
    this.pumping = true;
    const generation = this.generation;
    try {
      const ctx = this.ctx;
      if (!ctx) return;
      const ready = await this.ensurePlayer(ctx);
      if (!ready) {
        this.pendingAudio = [];
        return;
      }
      while (this.pendingAudio.length > 0) {
        if (this.disposed || this.ignoreIncoming || generation !== this.generation) {
          this.pendingAudio = [];
          break;
        }
        const item = this.pendingAudio.shift();
        if (item) this.enqueueAudio(item.samples, item.timestampMs);
      }
    } finally {
      this.pumping = false;
      if (!this.disposed && !this.ignoreIncoming && this.pendingAudio.length > 0) {
        void this.pumpPendingAudio();
      } else if (this.pendingAudio.length === 0 && !this.replyHasAudio && this.audioDrained) {
        this.resolveDrained();
      }
    }
  }

  private enqueueAudio(samples: Float32Array, timestampMs: number): void {
    const ctx = this.ctx;
    if (!ctx) return;
    const now = ctx.currentTime;
    // Slowly decay adaptive lead by 50ms every 2.5s of stable playback, never below the 900ms floor.
    if (
      this.currentLeadMs > this.initialLeadMs &&
      now - Math.max(this.lastUnderrunAt, this.lastLeadDecayAt) >= this.leadDecayIntervalSeconds
    ) {
      this.currentLeadMs = Math.max(this.initialLeadMs, this.currentLeadMs - this.leadDecayStepMs);
      this.lastLeadDecayAt = now;
      this.recordEvent('lead', this.currentLeadMs);
      this.sendConfig();
    }
    if (!this.replyHasAudio) {
      this.replyHasAudio = true;
      this.audioDrained = false;
      this.replyFirstTimestampMs = timestampMs;
      const startAt = now + this.currentLeadMs / 1000;
      this.clock.anchor(timestampMs, startAt);
      this.recordEvent('start', this.currentLeadMs);
      this.postToPlayer({ type: 'start', startAt });
    }
    const scheduled = this.clock.ctxTimeFor(timestampMs);
    if (scheduled !== null) {
      const lagMs = (now - scheduled) * 1000;
      if (lagMs > 0) {
        if (lagMs > 35) this.lateAudioFrames += 1;
        if (lagMs > this.maxBufferLagMs) this.maxBufferLagMs = lagMs;
      }
    }
    if (this.muted) this.setGain(1);
    const rate = this.outputSampleRate();
    const outputSamples = rate === TARGET_SAMPLE_RATE ? samples : resampleLinear(samples, TARGET_SAMPLE_RATE, rate);
    this.postToPlayer({ type: 'push', samples: outputSamples });
    this.pushedAudioFrames += 1;
    this.audioDrained = false;
    this.startLoop();
  }

  private renderFallback(out: Float32Array, now: number): void {
    if (!this.fallbackRing) return;
    if (!this.fallbackStarted) {
      if (now >= this.fallbackStartAt && this.fallbackRing.size >= this.fallbackRebufferSamples) {
        this.fallbackStarted = true;
        this.fallbackBuffering = false;
        this.fallbackUnderrunAt = 0;
        this.fallbackFade = 0;
        this.handlePlayerMessage({ type: 'started', at: now });
      } else {
        out.fill(0);
        return;
      }
    }
    if (this.fallbackBuffering) {
      if (this.fallbackRing.size >= this.fallbackRebufferSamples) {
        this.fallbackBuffering = false;
        const gapSeconds = this.fallbackUnderrunAt > 0 ? Math.max(0, now - this.fallbackUnderrunAt) : 0;
        this.fallbackUnderrunAt = 0;
        this.fallbackFade = 0;
        this.handlePlayerMessage({ type: 'resumed', gapSeconds });
      } else {
        out.fill(0);
        return;
      }
    }
    if (this.fallbackRing.size <= 0) {
      out.fill(0);
      if (!this.fallbackStreamEnded && this.fallbackUnderrunAt <= 0) {
        this.fallbackUnderrunAt = now;
        this.fallbackBuffering = true;
        this.handlePlayerMessage({ type: 'underrun', at: now });
      }
      return;
    }
    const fadeStep = 1 / Math.max(1, this.fallbackFadeSamples);
    let wrote = 0;
    for (let i = 0; i < out.length; i += 1) {
      if (this.fallbackRing.size <= 0) {
        for (let j = i; j < out.length; j += 1) out[j] = 0;
        if (!this.fallbackStreamEnded && this.fallbackUnderrunAt <= 0) {
          this.fallbackUnderrunAt = now;
          this.fallbackBuffering = true;
          this.handlePlayerMessage({ type: 'underrun', at: now });
        }
        break;
      }
      let value = this.fallbackRing.shift();
      if (this.fallbackFade < 1) {
        this.fallbackFade = Math.min(1, this.fallbackFade + fadeStep);
        value *= this.fallbackFade;
      }
      out[i] = value;
      wrote += 1;
    }
    if (this.fallbackRing.size <= 0 && wrote > 0 && !this.fallbackReportedDrained) {
      this.fallbackReportedDrained = true;
      this.handlePlayerMessage({ type: 'drained' });
    }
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
      if (this.videoQueue.size > 0 || (this.replyHasAudio && !this.audioDrained)) {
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

  /** Stop any buffered audio before opening the microphone for a new turn (half-duplex echo guard). */
  silence(): void {
    if (this.disposed) return;
    this.generation += 1;
    this.replyHasAudio = false;
    this.audioDrained = true;
    this.replyFirstTimestampMs = null;
    this.pendingAudio = [];
    this.postToPlayer({ type: 'reset' });
    this.clock.reset();
    this.stopLoop();
    this.setGain(0);
    this.resolveDrained();
  }

  /** New reply.start: clear previous unplayed audio + video queues and reset the clock/gate. */
  startReply(): void {
    if (this.disposed) return;
    this.generation += 1;
    this.ignoreIncoming = false;
    this.replyHasAudio = false;
    this.audioDrained = true;
    this.replyFirstTimestampMs = null;
    this.pendingAudio = [];
    this.postToPlayer({ type: 'reset' });
    this.clock.reset();
    this.clearVideoQueue();
    this.lastDrawnTimestamp = null;
    this.stopLoop();
    this.setGain(1);
    this.resolveDrained();
  }

  /** Local barge-in / reply.interrupted: silence immediately, clear queues and blank the stage. */
  interrupt(): void {
    if (this.disposed) return;
    this.generation += 1;
    this.ignoreIncoming = true;
    this.replyHasAudio = false;
    this.audioDrained = true;
    this.replyFirstTimestampMs = null;
    this.pendingAudio = [];
    this.postToPlayer({ type: 'reset' });
    this.clock.reset();
    this.clearVideoQueue();
    this.lastDrawnTimestamp = null;
    this.stopLoop();
    this.setGain(0);
    this.clearCanvas();
    this.resolveDrained();
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.generation += 1;
    this.replyHasAudio = false;
    this.audioDrained = true;
    this.replyFirstTimestampMs = null;
    this.pendingAudio = [];
    try {
      this.postToPlayer({ type: 'reset' });
    } catch {
      /* ignore */
    }
    if (this.workletNode) {
      try {
        this.workletNode.port.onmessage = null;
        this.workletNode.disconnect();
      } catch {
        /* ignore */
      }
      this.workletNode = null;
    }
    if (this.fallbackProcessor) {
      try {
        this.fallbackProcessor.onaudioprocess = null;
        this.fallbackProcessor.disconnect();
      } catch {
        /* ignore */
      }
      this.fallbackProcessor = null;
    }
    if (this.fallbackSilentSource) {
      try {
        this.fallbackSilentSource.stop();
        this.fallbackSilentSource.disconnect();
      } catch {
        /* ignore */
      }
      this.fallbackSilentSource = null;
    }
    this.clearVideoQueue();
    this.stopLoop();
    this.clearCanvas();
    this.resolveDrained();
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
