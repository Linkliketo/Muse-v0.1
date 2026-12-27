import { describe, expect, it } from 'vitest';
import {
  FRAME_HEADER_BYTES,
  FRAME_TYPE_CLIENT_AUDIO,
  FRAME_TYPE_SERVER_AUDIO,
  FRAME_TYPE_SERVER_VIDEO,
  encodeBinaryFrame,
  parseBinaryFrame,
  parseServerMessage,
} from './protocol';

describe('WS binary frame codec (contract §5.2)', () => {
  it('writes a 12-byte big-endian header and round-trips the payload', () => {
    const payload = new Uint8Array([1, 2, 3, 4, 250, 251]).buffer;
    const timestamp = 1_700_000_000_123;
    const frame = encodeBinaryFrame(FRAME_TYPE_SERVER_AUDIO, timestamp, payload);

    expect(frame.byteLength).toBe(FRAME_HEADER_BYTES + payload.byteLength);
    const view = new DataView(frame);
    expect(view.getUint8(0)).toBe(0x02);
    expect(view.getBigUint64(4, false)).toBe(BigInt(timestamp));

    const parsed = parseBinaryFrame(frame);
    expect(parsed.frameType).toBe(FRAME_TYPE_SERVER_AUDIO);
    expect(parsed.timestampMs).toBe(timestamp);
    expect(Array.from(new Uint8Array(parsed.payload))).toEqual([1, 2, 3, 4, 250, 251]);
  });

  it('decodes a hand-built frame using big-endian timestamps', () => {
    const buffer = new ArrayBuffer(FRAME_HEADER_BYTES + 2);
    const view = new DataView(buffer);
    view.setUint8(0, FRAME_TYPE_SERVER_VIDEO);
    view.setUint8(1, 0);
    view.setUint8(2, 0);
    view.setUint8(3, 0);
    // 0x0000000100000002 = 4294967298 (checks byte order beyond 32 bits)
    view.setBigUint64(4, 0x0000000100000002n, false);
    new Uint8Array(buffer, FRAME_HEADER_BYTES).set([0xff, 0xd8]);

    const parsed = parseBinaryFrame(buffer);
    expect(parsed.frameType).toBe(FRAME_TYPE_SERVER_VIDEO);
    expect(parsed.timestampMs).toBe(4294967298);
    expect(Array.from(new Uint8Array(parsed.payload))).toEqual([0xff, 0xd8]);
  });

  it('encodes client audio frames with type 0x01 and reserved zero bytes', () => {
    const pcm = new Uint8Array(640);
    const frame = encodeBinaryFrame(FRAME_TYPE_CLIENT_AUDIO, 40, pcm);
    const view = new DataView(frame);
    expect(view.getUint8(0)).toBe(0x01);
    expect([view.getUint8(1), view.getUint8(2), view.getUint8(3)]).toEqual([0, 0, 0]);
    expect(view.getBigUint64(4, false)).toBe(40n);
    expect(frame.byteLength).toBe(12 + 640);
  });

  it('rejects malformed buffers', () => {
    expect(() => parseBinaryFrame(new ArrayBuffer(8))).toThrow(/at least 12 bytes/);
    expect(() => encodeBinaryFrame(FRAME_TYPE_SERVER_AUDIO, -1, new ArrayBuffer(2))).toThrow();
  });
});

describe('WS server JSON events (contract §5.2)', () => {
  it('parses all server event types', () => {
    expect(parseServerMessage('{"type":"session.ready","session_id":"s1"}')).toEqual({
      type: 'session.ready',
      session_id: 's1',
    });
    expect(parseServerMessage('{"type":"reply.start","reply_id":"r1"}')).toEqual({
      type: 'reply.start',
      reply_id: 'r1',
    });
    expect(
      parseServerMessage('{"type":"reply.text_delta","reply_id":"r1","delta":"你好","is_final":false}'),
    ).toEqual({ type: 'reply.text_delta', reply_id: 'r1', delta: '你好', is_final: false });
    expect(parseServerMessage('{"type":"reply.interrupted","reply_id":"r1"}')).toEqual({
      type: 'reply.interrupted',
      reply_id: 'r1',
    });
    expect(parseServerMessage('{"type":"reply.done","reply_id":"r1","audio_duration_ms":1234}')).toEqual({
      type: 'reply.done',
      reply_id: 'r1',
      audio_duration_ms: 1234,
    });
    expect(parseServerMessage('{"type":"error","code":"QUEUE_BUSY","message":"busy"}')).toEqual({
      type: 'error',
      code: 'QUEUE_BUSY',
      message: 'busy',
    });
    expect(parseServerMessage('{"type":"session.pong","client_time_ms":10}')).toEqual({
      type: 'session.pong',
      client_time_ms: 10,
    });
  });

  it('ignores invalid, unknown and under-specified messages', () => {
    expect(parseServerMessage('not json')).toBeNull();
    expect(parseServerMessage('[]')).toBeNull();
    expect(parseServerMessage('{"type":"mystery"}')).toBeNull();
    expect(parseServerMessage('{"type":"reply.start"}')).toBeNull();
    expect(parseServerMessage('{"type":"reply.text_delta","reply_id":"r1"}')).toBeNull();
    expect(parseServerMessage('{"type":"reply.text_delta","reply_id":"r1","delta":"x"}')).toBeNull();
    expect(parseServerMessage('{"type":"reply.done","reply_id":"r1"}')).toBeNull();
    expect(parseServerMessage('{"type":"error","code":"QUEUE_BUSY"}')).toBeNull();
    expect(parseServerMessage('{"type":"session.pong","client_time_ms":-1}')).toBeNull();
  });
});
