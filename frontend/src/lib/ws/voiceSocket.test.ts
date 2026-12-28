import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { VoiceSocket } from './VoiceSocket';

class FakeSocket {
  static OPEN = 1;
  static CLOSED = 3;
  static instances: FakeSocket[] = [];
  url: string;
  readyState = 0;
  binaryType = 'blob';
  sent: string[] = [];
  onopen: ((event: Event) => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    FakeSocket.instances.push(this);
  }

  send(data: string | ArrayBufferLike | Blob | ArrayBufferView): void {
    this.sent.push(typeof data === 'string' ? data : 'binary');
  }

  close(): void {
    this.readyState = 3;
  }

  open(): void {
    this.readyState = 1;
    this.onopen?.(new Event('open'));
  }

  message(payload: string): void {
    this.onmessage?.({ data: payload } as MessageEvent);
  }

  serverClose(code = 1006): void {
    this.readyState = 3;
    this.onclose?.({ code } as CloseEvent);
  }
}

function createSocket(states: string[]) {
  return new VoiceSocket({
    sessionId: 's1',
    token: 't',
    urlBuilder: () => 'ws://test/ws/v1/sessions/s1?token=t',
    WebSocketImpl: FakeSocket as unknown as typeof WebSocket,
    onStateChange: (state) => states.push(state),
  });
}

describe('VoiceSocket reconnect policy (M3 P2-1)', () => {
  beforeEach(() => {
    FakeSocket.instances = [];
    vi.useFakeTimers();
    vi.stubGlobal('WebSocket', FakeSocket);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('reconnects when the connection drops before session.ready', () => {
    const states: string[] = [];
    const socket = createSocket(states);
    socket.connect();
    expect(FakeSocket.instances).toHaveLength(1);
    FakeSocket.instances[0].open();
    expect(FakeSocket.instances[0].sent[0]).toContain('"session.start"');

    FakeSocket.instances[0].serverClose(1006);
    expect(states[states.length - 1]).toBe('reconnecting');
    vi.advanceTimersByTime(500);
    expect(FakeSocket.instances).toHaveLength(2);
    socket.close();
  });

  it('does not auto-reconnect the same session after session.ready', () => {
    const states: string[] = [];
    const socket = createSocket(states);
    socket.connect();
    FakeSocket.instances[0].open();
    FakeSocket.instances[0].message(JSON.stringify({ type: 'session.ready', session_id: 's1' }));

    FakeSocket.instances[0].serverClose(1006);
    expect(socket.getState()).toBe('closed');
    expect(states[states.length - 1]).toBe('closed');
    vi.advanceTimersByTime(20_000);
    expect(FakeSocket.instances).toHaveLength(1);
  });
});
