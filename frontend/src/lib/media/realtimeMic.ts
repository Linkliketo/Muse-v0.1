import { TARGET_SAMPLE_RATE } from './pcm';
import { PcmFrameChunker } from './pcmStream';

export interface RealtimeMicOptions {
  /** Called with a 16 kHz mono s16le 640-byte frame and its relative timestamp (ms). */
  onFrame: (pcm: Uint8Array, timestampMs: number) => void;
}

const AUDIO_CONSTRAINTS: MediaTrackConstraints = {
  echoCancellation: true,
  noiseSuppression: true,
  autoGainControl: true,
};

const CAPTURE_WORKLET_CODE = `
class SentilunaPcmCaptureProcessor extends AudioWorkletProcessor {
  process(inputs) {
    const channel = inputs[0] && inputs[0][0];
    if (channel && channel.length) {
      this.port.postMessage(channel.slice(0));
    }
    return true;
  }
}
registerProcessor('sentiluna-pcm-capture', SentilunaPcmCaptureProcessor);
`;

/**
 * Microphone capture for realtime mode:
 * getUserMedia -> AudioContext (16 kHz when supported) -> AudioWorklet (fallback
 * ScriptProcessorNode) -> PcmFrameChunker -> 640-byte 16 kHz s16le frames.
 * Timestamps start at 0 on the first emitted frame and advance 20ms per frame
 * (relative to session.ready, since capture starts after the stream is ready).
 */
export class RealtimeMicCapture {
  private readonly options: RealtimeMicOptions;
  private active = false;
  private ctx: AudioContext | null = null;
  private stream: MediaStream | null = null;
  private sourceNode: MediaStreamAudioSourceNode | null = null;
  private workletNode: AudioWorkletNode | null = null;
  private processorNode: ScriptProcessorNode | null = null;
  private sinkNode: GainNode | null = null;
  private chunker: PcmFrameChunker | null = null;
  private sentSamples = 0;

  constructor(options: RealtimeMicOptions) {
    this.options = options;
  }

  get isActive(): boolean {
    return this.active;
  }

  async start(): Promise<boolean> {
    if (this.active) return true;
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) return false;
    const AudioCtor =
      window.AudioContext ??
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtor) return false;

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: AUDIO_CONSTRAINTS, video: false });
      this.stream = stream;
      let ctx: AudioContext;
      try {
        ctx = new AudioCtor({ sampleRate: TARGET_SAMPLE_RATE, latencyHint: 'interactive' });
      } catch {
        ctx = new AudioCtor({ latencyHint: 'interactive' });
      }
      this.ctx = ctx;
      if (ctx.state === 'suspended') {
        try {
          await ctx.resume();
        } catch {
          /* ignore */
        }
      }
      this.chunker = new PcmFrameChunker(ctx.sampleRate);
      this.sentSamples = 0;

      const source = ctx.createMediaStreamSource(stream);
      this.sourceNode = source;
      const sink = ctx.createGain();
      sink.gain.value = 0;
      sink.connect(ctx.destination);
      this.sinkNode = sink;

      let connected = false;
      if (ctx.audioWorklet && typeof AudioWorkletNode !== 'undefined' && typeof Blob !== 'undefined') {
        try {
          const blob = new Blob([CAPTURE_WORKLET_CODE], { type: 'application/javascript' });
          const url = URL.createObjectURL(blob);
          try {
            await ctx.audioWorklet.addModule(url);
          } finally {
            URL.revokeObjectURL(url);
          }
          const node = new AudioWorkletNode(ctx, 'sentiluna-pcm-capture', {
            numberOfInputs: 1,
            numberOfOutputs: 1,
            channelCount: 1,
          });
          this.active = true;
          node.port.onmessage = (event: MessageEvent) => {
            if (!this.active) return;
            const data = event.data;
            if (data instanceof Float32Array) this.handleSamples(data);
          };
          source.connect(node);
          node.connect(sink);
          this.workletNode = node;
          connected = true;
        } catch {
          connected = false;
        }
      }

      if (!connected && typeof ctx.createScriptProcessor === 'function') {
        const processor = ctx.createScriptProcessor(4096, 1, 1);
        this.active = true;
        processor.onaudioprocess = (event: AudioProcessingEvent) => {
          if (!this.active) return;
          const input = event.inputBuffer.getChannelData(0);
          this.handleSamples(new Float32Array(input));
        };
        source.connect(processor);
        processor.connect(sink);
        this.processorNode = processor;
        connected = true;
      }

      if (!connected) {
        this.stop();
        return false;
      }
      this.active = true;
      return true;
    } catch {
      this.stop();
      return false;
    }
  }

  private handleSamples(samples: Float32Array): void {
    if (!this.active || !this.chunker) return;
    const frames = this.chunker.push(samples);
    for (const frame of frames) {
      const timestampMs = Math.round((this.sentSamples * 1000) / TARGET_SAMPLE_RATE);
      this.sentSamples += frame.byteLength / 2;
      this.options.onFrame(frame, timestampMs);
    }
  }

  stop(): void {
    this.active = false;
    if (this.workletNode) {
      try {
        this.workletNode.port.onmessage = null;
        this.workletNode.disconnect();
      } catch {
        /* ignore */
      }
      this.workletNode = null;
    }
    if (this.processorNode) {
      try {
        this.processorNode.onaudioprocess = null;
        this.processorNode.disconnect();
      } catch {
        /* ignore */
      }
      this.processorNode = null;
    }
    if (this.sourceNode) {
      try {
        this.sourceNode.disconnect();
      } catch {
        /* ignore */
      }
      this.sourceNode = null;
    }
    if (this.sinkNode) {
      try {
        this.sinkNode.disconnect();
      } catch {
        /* ignore */
      }
      this.sinkNode = null;
    }
    if (this.stream) {
      for (const track of this.stream.getTracks()) {
        try {
          track.stop();
        } catch {
          /* ignore */
        }
      }
      this.stream = null;
    }
    if (this.ctx) {
      const ctx = this.ctx;
      this.ctx = null;
      try {
        void ctx.close().catch(() => undefined);
      } catch {
        /* ignore */
      }
    }
    this.chunker = null;
    this.sentSamples = 0;
  }
}
