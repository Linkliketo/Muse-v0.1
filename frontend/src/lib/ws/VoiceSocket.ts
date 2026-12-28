import { buildWsUrl } from '../api/client';
import {
  FRAME_TYPE_CLIENT_AUDIO,
  encodeBinaryFrame,
  parseBinaryFrame,
  parseServerMessage,
  type BinaryFrame,
  type ClientMessage,
  type ServerMessage,
} from './protocol';

export type VoiceSocketState = 'idle' | 'connecting' | 'open' | 'reconnecting' | 'closed';

export interface VoiceSocketOptions {
  sessionId: string;
  token: string;
  personaProfileId?: string;
  onMessage?: (message: ServerMessage) => void;
  onBinary?: (frame: BinaryFrame) => void;
  onStateChange?: (state: VoiceSocketState) => void;
  onError?: (code: string, message: string) => void;
  /** Test seams. */
  urlBuilder?: (sessionId: string, token: string) => string;
  WebSocketImpl?: typeof WebSocket;
}

const RECONNECT_DELAYS_MS = [500, 1000, 2000, 4000, 8000];
const HEARTBEAT_INTERVAL_MS = 15_000;
const CLOSE_CODE_PROTOCOL = 4400;
const CLOSE_CODE_UNAUTHORIZED = 4401;
const CLOSE_CODE_FORBIDDEN = 4403;

/**
 * WebSocket transport for /ws/v1/sessions/{session_id}?token=<jwt>.
 * Reconnect only re-establishes the realtime stream — it never re-submits REST
 * session creation, so quotas are not double-charged on network blips.
 */
export class VoiceSocket {
  private readonly options: VoiceSocketOptions;
  private ws: WebSocket | null = null;
  private state: VoiceSocketState = 'idle';
  private manuallyClosed = false;
  private reconnectAttempt = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private heartbeatTimer: ReturnType<typeof setInterval> | null = null;
  private sessionReady = false;

  constructor(options: VoiceSocketOptions) {
    this.options = options;
  }

  getState(): VoiceSocketState {
    return this.state;
  }

  connect(): void {
    if (this.ws && (this.state === 'open' || this.state === 'connecting')) return;
    this.manuallyClosed = false;
    this.reconnectAttempt = 0;
    this.sessionReady = false;
    this.openSocket();
  }

  private setState(next: VoiceSocketState): void {
    if (this.state === next) return;
    this.state = next;
    this.options.onStateChange?.(next);
  }

  private openSocket(): void {
    this.clearReconnectTimer();
    this.setState(this.reconnectAttempt > 0 ? 'reconnecting' : 'connecting');

    const Impl = this.options.WebSocketImpl ?? WebSocket;
    const builder = this.options.urlBuilder ?? buildWsUrl;
    let socket: WebSocket;
    try {
      socket = new Impl(builder(this.options.sessionId, this.options.token));
    } catch {
      this.scheduleReconnect();
      return;
    }
    socket.binaryType = 'arraybuffer';
    this.ws = socket;

    socket.onopen = () => {
      if (this.ws !== socket) return;
      this.reconnectAttempt = 0;
      this.setState('open');
      const start: ClientMessage = {
        type: 'session.start',
        sample_rate: 16000,
        ...(this.options.personaProfileId ? { persona_profile_id: this.options.personaProfileId } : {}),
      };
      this.sendJson(start);
      this.sendPing();
      this.startHeartbeat();
    };

    socket.onmessage = (event: MessageEvent) => {
      if (this.ws !== socket) return;
      void this.handleIncoming(event.data);
    };

    socket.onerror = () => {
      if (this.ws !== socket) return;
      this.options.onError?.('WS_ERROR', 'Realtime connection error');
    };

    socket.onclose = (event: CloseEvent) => {
      if (this.ws !== socket) return;
      this.ws = null;
      this.stopHeartbeat();
      if (this.manuallyClosed) {
        this.setState('closed');
        return;
      }
      if (event.code === CLOSE_CODE_UNAUTHORIZED) {
        this.setState('closed');
        this.options.onError?.('AUTH_TOKEN_INVALID', 'Access token missing, invalid or expired');
        return;
      }
      if (event.code === CLOSE_CODE_FORBIDDEN) {
        this.setState('closed');
        this.options.onError?.('AUTH_FORBIDDEN', 'Session owner verification failed');
        return;
      }
      if (event.code === CLOSE_CODE_PROTOCOL) {
        this.setState('closed');
        this.options.onError?.('WS_PROTOCOL_ERROR', 'Realtime protocol error');
        return;
      }
      // Once session.ready has been received the backend closes/releases the worker session
      // on disconnect; reconnecting the same session can only fail (closed + 4400).
      if (this.sessionReady) {
        this.setState('closed');
        return;
      }
      this.scheduleReconnect();
    };
  }

  private async handleIncoming(data: string | Blob | ArrayBuffer): Promise<void> {
    if (typeof data === 'string') {
      const message = parseServerMessage(data);
      if (message) {
        if (message.type === 'session.ready') this.sessionReady = true;
        this.options.onMessage?.(message);
      }
      return;
    }
    try {
      const buffer = data instanceof Blob ? await data.arrayBuffer() : data;
      const frame = parseBinaryFrame(buffer);
      this.options.onBinary?.(frame);
    } catch {
      this.options.onError?.('WS_BAD_FRAME', 'Malformed binary frame from server');
    }
  }

  private scheduleReconnect(): void {
    this.stopHeartbeat();
    if (this.manuallyClosed) return;
    if (this.reconnectAttempt >= RECONNECT_DELAYS_MS.length) {
      this.setState('closed');
      this.options.onError?.('WS_RECONNECT_EXHAUSTED', 'Realtime connection lost');
      return;
    }
    const delay = RECONNECT_DELAYS_MS[this.reconnectAttempt];
    this.reconnectAttempt += 1;
    this.setState('reconnecting');
    this.clearReconnectTimer();
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      if (!this.manuallyClosed) this.openSocket();
    }, delay);
  }

  private startHeartbeat(): void {
    this.stopHeartbeat();
    this.heartbeatTimer = setInterval(() => this.sendPing(), HEARTBEAT_INTERVAL_MS);
  }

  private stopHeartbeat(): void {
    if (this.heartbeatTimer) {
      clearInterval(this.heartbeatTimer);
      this.heartbeatTimer = null;
    }
  }

  private clearReconnectTimer(): void {
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  private sendJson(message: ClientMessage): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.ws.send(JSON.stringify(message));
  }

  sendPing(): void {
    this.sendJson({ type: 'session.ping', client_time_ms: Math.max(0, Math.round(Date.now())) });
  }

  /** Send 16 kHz mono pcm_s16le bytes as a 0x01 binary frame. */
  sendAudioPcm(payload: ArrayBuffer | ArrayBufferView, timestampMs: number): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.ws.send(encodeBinaryFrame(FRAME_TYPE_CLIENT_AUDIO, timestampMs, payload));
  }

  interrupt(reason: 'user_barge_in' = 'user_barge_in'): void {
    this.sendJson({ type: 'session.interrupt', reason });
  }

  close(): void {
    this.manuallyClosed = true;
    this.clearReconnectTimer();
    this.stopHeartbeat();
    if (this.ws) {
      const socket = this.ws;
      this.ws = null;
      socket.onopen = null;
      socket.onmessage = null;
      socket.onerror = null;
      socket.onclose = null;
      try {
        socket.close(1000, 'client closed');
      } catch {
        /* ignore */
      }
    }
    this.setState('closed');
  }
}
