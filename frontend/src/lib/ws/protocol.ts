/**
 * Muse-v0.1 realtime WebSocket protocol — contract §5.2.
 *
 * Binary frame layout (Big-Endian / network byte order):
 *   offset 0      : uint8  frame_type (0x01 client audio, 0x02 server audio, 0x03 server JPEG)
 *   offset 1..3   : reserved zero bytes
 *   offset 4..11  : uint64 timestamp_ms (relative to session start)
 *   offset 12..   : payload (0x01/0x02: 16 kHz mono pcm_s16le, 20 ms = 640 bytes; 0x03: JPEG 512x512)
 */

export const FRAME_HEADER_BYTES = 12;
export const FRAME_TYPE_CLIENT_AUDIO = 0x01;
export const FRAME_TYPE_SERVER_AUDIO = 0x02;
export const FRAME_TYPE_SERVER_VIDEO = 0x03;

export type FrameType =
  | typeof FRAME_TYPE_CLIENT_AUDIO
  | typeof FRAME_TYPE_SERVER_AUDIO
  | typeof FRAME_TYPE_SERVER_VIDEO;

export function isKnownFrameType(value: number): value is FrameType {
  return (
    value === FRAME_TYPE_CLIENT_AUDIO ||
    value === FRAME_TYPE_SERVER_AUDIO ||
    value === FRAME_TYPE_SERVER_VIDEO
  );
}

export interface BinaryFrame {
  frameType: number;
  timestampMs: number;
  payload: ArrayBuffer;
}

/** Parse a 12-byte Big-Endian header + payload. Throws on malformed frames. */
export function parseBinaryFrame(buffer: ArrayBuffer): BinaryFrame {
  if (buffer.byteLength < FRAME_HEADER_BYTES) {
    throw new Error(`Invalid binary frame: expected at least ${FRAME_HEADER_BYTES} bytes, got ${buffer.byteLength}`);
  }
  const view = new DataView(buffer);
  const frameType = view.getUint8(0);
  const timestampBigInt = view.getBigUint64(4, false);
  if (timestampBigInt > BigInt(Number.MAX_SAFE_INTEGER)) {
    throw new Error('Invalid binary frame: timestamp_ms exceeds safe integer range');
  }
  return {
    frameType,
    timestampMs: Number(timestampBigInt),
    payload: buffer.slice(FRAME_HEADER_BYTES),
  };
}

/** Build a 12-byte Big-Endian header + payload frame. */
export function encodeBinaryFrame(frameType: FrameType, timestampMs: number, payload: ArrayBuffer | ArrayBufferView): ArrayBuffer {
  if (!Number.isFinite(timestampMs) || timestampMs < 0) {
    throw new Error('Invalid timestamp_ms: must be a non-negative finite number');
  }
  const payloadBytes =
    payload instanceof ArrayBuffer
      ? new Uint8Array(payload)
      : new Uint8Array(payload.buffer, payload.byteOffset, payload.byteLength);
  const out = new ArrayBuffer(FRAME_HEADER_BYTES + payloadBytes.byteLength);
  const view = new DataView(out);
  view.setUint8(0, frameType);
  view.setUint8(1, 0);
  view.setUint8(2, 0);
  view.setUint8(3, 0);
  view.setBigUint64(4, BigInt(Math.round(timestampMs)), false);
  new Uint8Array(out, FRAME_HEADER_BYTES).set(payloadBytes);
  return out;
}

/* ---------------------------- JSON control/events --------------------------- */

export interface ClientSessionStart {
  type: 'session.start';
  persona_profile_id?: string;
  sample_rate: 16000;
}

export interface ClientSessionInterrupt {
  type: 'session.interrupt';
  reason?: 'user_barge_in';
}

export interface ClientSessionPing {
  type: 'session.ping';
  client_time_ms: number;
}

export type ClientMessage = ClientSessionStart | ClientSessionInterrupt | ClientSessionPing;

export interface ServerSessionReady {
  type: 'session.ready';
  session_id: string;
}

export interface ServerSessionPong {
  type: 'session.pong';
  client_time_ms?: number;
}

export interface ServerReplyStart {
  type: 'reply.start';
  reply_id: string;
}

export interface ServerReplyTextDelta {
  type: 'reply.text_delta';
  reply_id: string;
  delta: string;
  is_final: boolean;
}

export interface ServerReplyInterrupted {
  type: 'reply.interrupted';
  reply_id: string;
}

export interface ServerReplyDone {
  type: 'reply.done';
  reply_id: string;
  audio_duration_ms: number;
}

export interface ServerError {
  type: 'error';
  code: string;
  message: string;
}

export type ServerMessage =
  | ServerSessionReady
  | ServerSessionPong
  | ServerReplyStart
  | ServerReplyTextDelta
  | ServerReplyInterrupted
  | ServerReplyDone
  | ServerError;

/** Parse an incoming text frame. Returns null for malformed or unknown messages. */
export function parseServerMessage(raw: string): ServerMessage | null {
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return null;
  }
  if (typeof parsed !== 'object' || parsed === null) return null;
  const msg = parsed as Record<string, unknown>;
  if (typeof msg.type !== 'string') return null;

  const isReplyId = (value: unknown): value is string =>
    typeof value === 'string' && value.length >= 1 && value.length <= 64;

  switch (msg.type) {
    case 'session.ready':
      return typeof msg.session_id === 'string' && msg.session_id.length > 0
        ? { type: 'session.ready', session_id: msg.session_id }
        : null;
    case 'session.pong':
      if (msg.client_time_ms === undefined) return { type: 'session.pong' };
      if (typeof msg.client_time_ms !== 'number' || !Number.isInteger(msg.client_time_ms) || msg.client_time_ms < 0) {
        return null;
      }
      return { type: 'session.pong', client_time_ms: msg.client_time_ms };
    case 'reply.start':
      return isReplyId(msg.reply_id) ? { type: 'reply.start', reply_id: msg.reply_id } : null;
    case 'reply.text_delta':
      if (!isReplyId(msg.reply_id) || typeof msg.delta !== 'string' || typeof msg.is_final !== 'boolean') return null;
      return {
        type: 'reply.text_delta',
        reply_id: msg.reply_id,
        delta: msg.delta,
        is_final: msg.is_final,
      };
    case 'reply.interrupted':
      return isReplyId(msg.reply_id) ? { type: 'reply.interrupted', reply_id: msg.reply_id } : null;
    case 'reply.done':
      if (
        !isReplyId(msg.reply_id) ||
        typeof msg.audio_duration_ms !== 'number' ||
        !Number.isInteger(msg.audio_duration_ms) ||
        msg.audio_duration_ms < 0
      ) {
        return null;
      }
      return {
        type: 'reply.done',
        reply_id: msg.reply_id,
        audio_duration_ms: msg.audio_duration_ms,
      };
    case 'error':
      if (typeof msg.code !== 'string' || !/^[A-Z][A-Z0-9_]+$/.test(msg.code) || typeof msg.message !== 'string') {
        return null;
      }
      return {
        type: 'error',
        code: msg.code,
        message: msg.message,
      };
    default:
      return null;
  }
}
