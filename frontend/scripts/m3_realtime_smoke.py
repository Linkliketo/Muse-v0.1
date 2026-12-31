"""M3-02 realtime WS smoke (real frontend mode + Playwright WebSocket route + fake microphone).

Verifies:
- POST /sessions(realtime_stream) -> same-origin WS /ws/v1/sessions/{id}?token=...
- session.start -> session.ready gating (no mic frames before ready)
- 16 kHz PCM client 0x01 frames: 12-byte big-endian header + 640-byte payload, 20ms timestamp steps
- 0x02 PCM scheduled via Web Audio (320 samples @ 16k, 20ms spacing), 0x03 JPEG decoded and drawn to canvas
- reply.start/text_delta/interrupt/done events + subtitle updates
- barge-in button sends session.interrupt{reason:'user_barge_in'} and stops audio/canvas in < 1s
- route unmount closes WS, stops microphone tracks and closes AudioContext
- realtime WS close failure shows friendly fallback hint (not generic model error), turn_mp4 remains available
- mobile 390x844 realtime screenshot
"""
from __future__ import annotations

import io
import json
import math
import os
import re
import struct
import sys
import time
from pathlib import Path

from PIL import Image
from playwright.sync_api import Page, sync_playwright

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:5173")
OUT = Path(__file__).resolve().parent.parent / "reports" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)

USER = {
    "id": "00000000-0000-4000-8000-000000000001",
    "email": "realtime@example.com",
    "nickname": "Realtime Tester",
    "role": "user",
    "status": "active",
    "preferred_locale": "zh-CN",
    "preferred_theme": "light",
    "created_at": "2026-12-27T00:00:00Z",
}
PERSONA = {
    "id": "00000000-0000-4000-8000-000000000101",
    "user_id": USER["id"],
    "name": "望月",
    "portrait_file_key": "mock/portraits/wangyue.svg",
    "ref_audio_file_key": "mock/audio/wangyue.wav",
    "portrait_url": "",
    "ref_audio_url": "",
    "is_voice_consent_verified": True,
    "voice_consent_at": "2026-12-27T00:00:00Z",
    "created_at": "2026-12-27T00:00:00Z",
    "updated_at": "2026-12-27T00:00:00Z",
}
MODEL = {
    "id": "11111111-1111-4111-8111-111111111111",
    "model_key": "muse-rivus",
    "version_tag": "0.1.0",
    "series_slug": "muse",
    "display_name_zh": "Muse · Rivus",
    "display_name_en": "Muse · Rivus",
    "description_zh": "语音直通 2D 数字人",
    "description_en": "Voice-direct 2D digital human",
    "status": "released",
    "access_type": "free",
    "is_guest_allowed": True,
    "is_download_allowed": False,
    "is_mock": False,
    "adapter_type": "video_mp4",
    "interaction_mode": "voice_direct",
    "delivery_types": ["realtime_stream", "turn_mp4"],
    "input_modalities": ["audio"],
    "output_modalities": ["video"],
    "can_use_now": True,
    "required_action": "none",
    "is_ai_generated": True,
    "non_commercial_notice": "非商业科研预览（Non-commercial research preview）",
}
NOTICE = "非商业科研预览（Non-commercial research preview）"
SESSION_ID = "22222222-2222-4222-8222-222222222222"


def check(cond: bool, message: str) -> None:
    if not cond:
        raise AssertionError(message)


def envelope(data: object, code: str = "OK", message: str = "") -> str:
    return json.dumps({"code": code, "message": message, "data": data, "trace_id": "m3-smoke"})


def shot(page: Page, name: str, full_page: bool = False) -> None:
    page.wait_for_timeout(150)
    page.screenshot(path=str(OUT / name), full_page=full_page, type="jpeg", quality=82)
    print(f"  screenshot: {name}", flush=True)


def make_jpeg(color: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", (512, 512), color)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80)
    return buf.getvalue()


def make_pcm_frame() -> bytes:
    samples = []
    for i in range(320):
        samples.append(int(0.12 * 32767 * math.sin(2 * math.pi * 440 * i / 16000)))
    return struct.pack("<320h", *samples)


def ws_frame(frame_type: int, timestamp_ms: int, payload: bytes) -> bytes:
    return struct.pack(">B3xQ", frame_type, timestamp_ms) + payload


class FakeRealtimeServer:
    def __init__(self, *, close_immediately: bool = False) -> None:
        self.close_immediately = close_immediately
        self.ws_url = ""
        self.client_messages: list[object] = []
        self.mic_frames: list[dict] = []
        self.mic_before_ready = 0
        self.audio_frames_sent = 0
        self.video_frames_sent = 0
        self.interrupt_payload: dict | None = None
        self.closed = False
        self.reply_sent = False
        self._ws = None
        self.jpeg = make_jpeg((210, 70, 110))
        self.jpeg_blue = make_jpeg((70, 120, 210))
        self.pcm = make_pcm_frame()

    def handle(self, ws) -> None:
        self._ws = ws
        self.ws_url = ws.url
        ws.on_message(self.on_message)
        ws.on_close(self.on_close)

    def on_close(self, code=None, reason=None) -> None:
        self.closed = True

    def _send_json(self, payload: dict) -> None:
        self._ws.send(json.dumps(payload, ensure_ascii=False))

    def on_message(self, message) -> None:
        ws = self._ws
        if isinstance(message, str):
            try:
                parsed = json.loads(message)
            except Exception:
                parsed = message
            self.client_messages.append(parsed)
            if isinstance(parsed, dict):
                if parsed.get("type") == "session.start":
                    if self.close_immediately:
                        ws.close(code=4401, reason="realtime ws unavailable")
                        return
                    self._send_json({"type": "session.ready", "session_id": SESSION_ID})
                elif parsed.get("type") == "session.interrupt":
                    self.interrupt_payload = parsed
                    # In-flight media may already be on the wire before reply.interrupted; client must ignore it.
                    try:
                        ws.send(ws_frame(0x02, 0, self.pcm))
                        ws.send(ws_frame(0x03, 0, self.jpeg))
                    except Exception:
                        pass
                    self._send_json({"type": "reply.interrupted", "reply_id": "r1"})
                    self._send_json({"type": "reply.done", "reply_id": "r1", "audio_duration_ms": 1200})
                elif parsed.get("type") == "session.ping":
                    pong = {"type": "session.pong"}
                    if "client_time_ms" in parsed:
                        pong["client_time_ms"] = parsed["client_time_ms"]
                    self._send_json(pong)
            return
        if isinstance(message, bytes):
            if len(message) < 12:
                return
            frame_type = message[0]
            reserved = list(message[1:4])
            timestamp = struct.unpack(">Q", message[4:12])[0]
            payload = message[12:]
            if frame_type == 0x01:
                ready_sent = any(isinstance(m, dict) and m.get("type") == "session.start" for m in self.client_messages)
                if not ready_sent:
                    self.mic_before_ready += 1
                self.mic_frames.append({
                    "type": frame_type,
                    "reserved": reserved,
                    "timestamp_ms": timestamp,
                    "payload_len": len(payload),
                    "total_len": len(message),
                })
            return

    def send_reply_start(self) -> None:
        self.reply_sent = True
        ws = self._ws
        ws.send(json.dumps({"type": "reply.start", "reply_id": "r1"}))
        ws.send(json.dumps({"type": "reply.text_delta", "reply_id": "r1", "delta": "你好，", "is_final": False}))
        ws.send(json.dumps({"type": "reply.text_delta", "reply_id": "r1", "delta": "我是 Sentiluna 实时数字人。", "is_final": True}))

    def send_reply_done(self, audio_duration_ms: int = 0) -> None:
        self._ws.send(json.dumps({"type": "reply.done", "reply_id": "r1", "audio_duration_ms": audio_duration_ms}))

    def send_cluster(self, start_tick: int, count: int, base_ms: int, jpeg: bytes) -> None:
        """Send paced-bridge-shaped frames for a tick range; base_ms mimics real bridge session-relative timestamps."""
        ws = self._ws
        for i in range(start_tick, start_tick + count):
            ts = base_ms + i * 40
            ws.send(ws_frame(0x02, ts, self.pcm))
            ws.send(ws_frame(0x02, ts + 20, self.pcm))
            ws.send(ws_frame(0x03, ts + 30, jpeg))
            self.audio_frames_sent += 2
            self.video_frames_sent += 1

    def send_media(self) -> None:
        # Real bridge base timestamps are session-relative (e.g. ~8.6s after 10s generation), not 0.
        self.send_cluster(0, 75, 8612, self.jpeg)


INIT_SCRIPT = """(() => {
  window.__rtAudioStarts = [];
  window.__rtAudioStops = 0;
  window.__rtPlayerMessages = [];
  window.__audioClosed = 0;
  window.__tracksStopped = 0;
  try {
    const MP = window.MessagePort && window.MessagePort.prototype;
    if (MP && MP.postMessage) {
      const origPost = MP.postMessage;
      MP.postMessage = function(msg, ...rest) {
        try {
          if (msg && typeof msg === 'object' && (msg.type === 'push' || msg.type === 'start' || msg.type === 'reset' || msg.type === 'config')) {
            window.__rtPlayerMessages.push({
              type: msg.type,
              len: msg.samples ? msg.samples.length : 0,
              startAt: typeof msg.startAt === 'number' ? msg.startAt : undefined,
              rebufferSamples: typeof msg.rebufferSamples === 'number' ? msg.rebufferSamples : undefined,
            });
          }
        } catch (e) {}
        return origPost.call(this, msg, ...rest);
      };
    }
  } catch (e) {}
  try {
    const proto = window.AudioBufferSourceNode && window.AudioBufferSourceNode.prototype;
    if (proto) {
      const origStart = proto.start;
      proto.start = function(...args) {
        try {
          window.__rtAudioStarts.push({
            when: typeof args[0] === 'number' ? args[0] : 0,
            length: this.buffer ? this.buffer.length : 0,
            sampleRate: this.buffer ? this.buffer.sampleRate : 0,
          });
        } catch (e) {}
        return origStart.apply(this, args);
      };
      const origStop = proto.stop;
      proto.stop = function(...args) {
        window.__rtAudioStops += 1;
        return origStop.apply(this, args);
      };
    }
    const AC = window.AudioContext || window.webkitAudioContext;
    if (AC && AC.prototype && AC.prototype.close) {
      const origClose = AC.prototype.close;
      AC.prototype.close = function(...args) {
        window.__audioClosed += 1;
        return origClose.apply(this, args);
      };
    }
    if (window.MediaStreamTrack && window.MediaStreamTrack.prototype && window.MediaStreamTrack.prototype.stop) {
      const origStop = window.MediaStreamTrack.prototype.stop;
      window.MediaStreamTrack.prototype.stop = function(...args) {
        window.__tracksStopped += 1;
        return origStop.apply(this, args);
      };
    }
  } catch (e) {}
  try {
    const md = navigator.mediaDevices;
    const origGum = md && md.getUserMedia ? md.getUserMedia.bind(md) : null;
    if (md) {
      md.getUserMedia = async (constraints) => {
        if (!window.__rtUseSyntheticMic) {
          if (origGum) return origGum(constraints);
          throw new Error('getUserMedia unavailable');
        }
        const Ctx = window.AudioContext || window.webkitAudioContext;
        const ctx = new Ctx({ sampleRate: 16000 });
        const osc = ctx.createOscillator();
        osc.frequency.value = 220;
        const gain = ctx.createGain();
        gain.gain.value = window.__rtMicAmplitude || 0;
        const dest = ctx.createMediaStreamDestination();
        osc.connect(gain);
        gain.connect(dest);
        osc.start();
        try { await ctx.resume(); } catch (e) {}
        window.__rtSyntheticMic = { ctx, gain };
        return dest.stream;
      };
      window.__rtSetMicAmplitude = (amp) => {
        if (window.__rtSyntheticMic) window.__rtSyntheticMic.gain.gain.value = amp;
      };
    }
  } catch (e) {}
})();"""


def install_rest_routes(context, session_mode: str = "ok") -> None:
    def handler(route) -> None:
        request = route.request
        path = request.url.split("/api/v1", 1)[-1].split("?")[0]
        method = request.method
        headers = {"content-type": "application/json; charset=utf-8"}
        if path == "/me":
            route.fulfill(status=200, headers=headers, body=envelope(USER))
            return
        if path == "/persona-profiles" and method == "GET":
            route.fulfill(status=200, headers=headers, body=envelope({"items": [PERSONA]}))
            return
        if path == "/models" and method == "GET":
            route.fulfill(status=200, headers=headers, body=envelope({"items": [MODEL]}))
            return
        if path == "/sessions" and method == "POST":
            if session_mode == "unavailable":
                route.fulfill(
                    status=503,
                    headers=headers,
                    body=json.dumps({"code": "MODEL_UNAVAILABLE", "message": "realtime ws not deployed", "data": None, "trace_id": "m3-smoke"}),
                )
                return
            route.fulfill(
                status=201,
                headers=headers,
                body=envelope({
                    "id": SESSION_ID,
                    "persona_profile_id": PERSONA["id"],
                    "model_version_id": MODEL["id"],
                    "interaction_mode": "voice_direct",
                    "delivery_type": "realtime_stream",
                    "status": "created",
                    "worker_session_id": "worker-m3-1",
                    "ws_path": f"/ws/v1/sessions/{SESSION_ID}",
                    "locale": "zh-CN",
                    "created_at": "2026-12-28T00:00:00Z",
                    "is_ai_generated": True,
                    "non_commercial_notice": NOTICE,
                }),
            )
            return
        route.fulfill(status=404, headers=headers, body=envelope(None, "RESOURCE_NOT_FOUND", "not mocked"))
    context.route("**/api/v1/**", handler)


def make_context(browser, *, mobile: bool = False, session_mode: str = "ok", ws_close: bool = False, synthetic_mic: bool = False):
    viewport = {"width": 390, "height": 844} if mobile else {"width": 1280, "height": 900}
    context = browser.new_context(
        viewport=viewport,
        locale="zh-CN",
        is_mobile=mobile,
        has_touch=mobile,
        permissions=["microphone"],
    )
    context.add_init_script(
        "window.__rtUseSyntheticMic = " + ("true" if synthetic_mic else "false") + ";"
        + "localStorage.setItem('sentiluna.auth.v1', JSON.stringify({accessToken:'test-token', refreshToken:'test-refresh', user:"
        + json.dumps(USER)
        + "})); localStorage.setItem('sentiluna.locale', 'zh-CN');"
        + INIT_SCRIPT
    )
    install_rest_routes(context, session_mode)
    server = FakeRealtimeServer(close_immediately=ws_close)
    context.route_web_socket("**/ws/v1/sessions/**", server.handle)
    return context, server


def canvas_pixel(page: Page) -> list[int]:
    return page.evaluate(
        """() => {
          const c = document.querySelector('main canvas');
          if (!c) return [0,0,0,0];
          const ctx = c.getContext('2d');
          const d = ctx.getImageData(Math.floor(c.width/2), Math.floor(c.height/2), 1, 1).data;
          return [d[0], d[1], d[2], d[3]];
        }"""
    )


def wait_canvas_painted(page: Page, timeout: int = 8000) -> list[int]:
    page.wait_for_function(
        """() => {
          const c = document.querySelector('main canvas');
          if (!c) return false;
          const ctx = c.getContext('2d');
          const d = ctx.getImageData(Math.floor(c.width/2), Math.floor(c.height/2), 1, 1).data;
          return d[0] > 120 && d[1] < 140 && d[2] > 40;
        }""",
        timeout=timeout,
    )
    return canvas_pixel(page)


def wait_canvas_blue(page: Page, timeout: int = 5000) -> list[int]:
    page.wait_for_function(
        """() => {
          const c = document.querySelector('main canvas');
          if (!c) return false;
          const ctx = c.getContext('2d');
          const d = ctx.getImageData(Math.floor(c.width/2), Math.floor(c.height/2), 1, 1).data;
          return d[2] > 150 && d[0] < 140;
        }""",
        timeout=timeout,
    )
    return canvas_pixel(page)


def wait_canvas_cleared(page: Page, timeout: int = 1000) -> None:
    page.wait_for_function(
        """() => {
          const c = document.querySelector('main canvas');
          if (!c) return true;
          const ctx = c.getContext('2d');
          const d = ctx.getImageData(Math.floor(c.width/2), Math.floor(c.height/2), 1, 1).data;
          return d[0] <= 20 && d[1] <= 25 && d[2] <= 35;
        }""",
        timeout=timeout,
    )


def assert_mic_frames(server: FakeRealtimeServer) -> None:
    check(len(server.mic_frames) >= 3, f"expected >=3 client mic frames, got {len(server.mic_frames)}")
    check(server.mic_before_ready == 0, "mic frames must not be sent before session.ready")
    for i, frame in enumerate(server.mic_frames[:12]):
        check(frame["type"] == 0x01, f"mic frame type must be 0x01: {frame}")
        check(frame["reserved"] == [0, 0, 0], f"mic frame reserved bytes must be zero: {frame}")
        check(frame["payload_len"] == 640, f"mic frame payload must be 640 bytes (20ms@16k): {frame}")
        check(frame["total_len"] == 652, f"mic frame total must be 12+640=652 bytes: {frame}")
        if i > 0:
            diff = frame["timestamp_ms"] - server.mic_frames[i - 1]["timestamp_ms"]
            check(diff == 20, f"mic timestamp step must be 20ms, got {diff} at frame {i}")


def run_success_flow(browser, *, mobile: bool = False) -> None:
    context, server = make_context(browser, mobile=mobile)
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda err: errors.append(f"pageerror: {err}"))
    page.goto(f"{BASE}/studio/muse", wait_until="networkidle")
    page.wait_for_timeout(800)

    # Realtime mode is the Muse default; no under-development block once backend WS is available.
    connect_btn = page.get_by_role("button", name="连接实时流")
    check(connect_btn.count() >= 1 and connect_btn.first.is_visible(), "live Studio should offer connect realtime button")
    connect_btn.first.click()
    page.wait_for_selector("text=已就绪", timeout=10000)
    page.wait_for_timeout(200)
    check(server.ws_url.startswith("ws://") and f"/ws/v1/sessions/{SESSION_ID}" in server.ws_url and "token=test-token" in server.ws_url, f"WS URL: {server.ws_url}")
    check(any(isinstance(m, dict) and m.get("type") == "session.start" and m.get("sample_rate") == 16000 for m in server.client_messages), "session.start sample_rate=16000 sent")

    # Start talking -> capture 16k PCM frames -> fake server sends reply frames.
    mic_btn = page.locator('button[aria-label="开始说话"]')
    check(mic_btn.count() == 1, "exact mic start button visible")
    mic_btn.first.click()
    deadline = time.monotonic() + 6.0
    while len(server.mic_frames) < 3 and time.monotonic() < deadline:
        page.wait_for_timeout(80)
    assert_mic_frames(server)
    # Stop talking -> generating wait state (first backend packet may take ~10-15s in production).
    stop_btn = page.locator('button[aria-label="结束并发送"]')
    check(stop_btn.count() == 1, "stop-and-send mic button visible while capturing")
    stop_btn.first.click()
    page.wait_for_timeout(350)
    wait_text = page.locator("main").inner_text()
    check("生成中…" in wait_text, "generating wait status visible after speech ends")
    check("正在生成回复" in wait_text, "generating wait hint visible")
    # reply.start may arrive ~10s before first media frame: UI must stay in Generating wait state.
    server.send_reply_start()
    page.wait_for_timeout(300)
    waiting_after_start = page.locator("main").inner_text()
    check("生成中…" in waiting_after_start, "reply.start without media must stay in generating wait state")
    check("回复中" not in waiting_after_start, "must not report speaking before first audio/video frame")
    server.send_media()
    page.wait_for_function("() => (window.__rtPlayerMessages || []).filter(m => m.type === 'push').length >= 150", timeout=10000)
    wait_canvas_painted(page)
    page.wait_for_timeout(250)
    check(server.reply_sent and server.audio_frames_sent == 150 and server.video_frames_sent == 75, "fake server sent reply audio/video frames")

    player_msgs = page.evaluate("() => window.__rtPlayerMessages")
    pushes = [m for m in player_msgs if m["type"] == "push"]
    check(len(pushes) >= 150, f"expected all 150 audio frames pushed to continuous player, got {len(pushes)}")
    check(sum(m["len"] for m in pushes) == 150 * 320, f"continuous PCM queue must keep every sample: {sum(m['len'] for m in pushes)}")
    check(any(m["type"] == "start" and isinstance(m.get("startAt"), (int, float)) for m in player_msgs), "player must receive start delay")
    cfg_msgs = [m for m in player_msgs if m["type"] == "config"]
    check(any(m.get("rebufferSamples") == int(round(0.9 * 16000)) for m in cfg_msgs), f"initial adaptive lead should be 900ms: {cfg_msgs[:3]}")
    audio_starts = page.evaluate("() => window.__rtAudioStarts")
    check(len(audio_starts) == 0, f"continuous player must not schedule per-frame AudioBufferSourceNode: {len(audio_starts)}")
    check(page.evaluate("() => window.__rtAudioStops") == 0, "small frames must never hard-stop audio (no stopAllAudio)")
    text = page.locator("main").inner_text()
    check("你好，我是 Sentiluna 实时数字人。" in text, "reply.text_delta subtitle/messages rendered")
    check("AI 生成" in text, "AI label visible")
    check("非商业科研预览 · 语音直通 (voice_direct)" not in text, "fine print must be folded into the '?' help tip, not resident")
    help_btn = page.get_by_role("button", name="工作台说明")
    check(help_btn.count() >= 1, "studio exposes the '?' help trigger")
    help_btn.first.click()
    page.wait_for_selector('[role="tooltip"]', timeout=3000)
    tip_text = page.locator('[role="tooltip"]').inner_text()
    check("非商业科研预览" in tip_text, f"non-commercial notice lives in the help tooltip: {tip_text[:160]}")
    page.keyboard.press("Escape")
    page.wait_for_timeout(150)
    check("回复中" in text, "speaking status visible")
    pixel = canvas_pixel(page)
    check(pixel[0] > 120 and pixel[1] < 140 and pixel[2] > 40, f"canvas should show decoded JPEG frame, got {pixel}")
    if not mobile:
        shot(page, "m3-realtime-speaking.jpg")
    else:
        shot(page, "m3-realtime-mobile.jpg")
        overflow = page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        check(overflow, "390x844 realtime studio must not overflow horizontally")

    # Interrupt: sends session.interrupt, stops audio + clears canvas immediately (<1s).
    interrupt_btn = page.get_by_role("button", name="打断", exact=True)
    check(interrupt_btn.count() >= 1 and interrupt_btn.first.is_enabled(), "interrupt button enabled while speaking")
    pushes_before_interrupt = page.evaluate("() => window.__rtPlayerMessages.filter(m => m.type === 'push').length")
    t0 = time.monotonic()
    interrupt_btn.first.click()
    page.wait_for_timeout(60)
    wait_canvas_cleared(page, timeout=900)
    elapsed = time.monotonic() - t0
    check(elapsed < 1.0, f"interrupt must stop audio/canvas within 1s, took {elapsed:.3f}s")
    page.wait_for_timeout(250)
    check(server.interrupt_payload is not None, "session.interrupt JSON not received by server")
    check(server.interrupt_payload.get("type") == "session.interrupt" and server.interrupt_payload.get("reason") == "user_barge_in", f"interrupt payload: {server.interrupt_payload}")
    check("已打断当前回复" in page.locator("main").inner_text(), "interrupted notice visible after barge-in")
    pixel_after = canvas_pixel(page)
    check(pixel_after[0] <= 20 and pixel_after[1] <= 25 and pixel_after[2] <= 35, f"canvas cleared after interrupt: {pixel_after}")
    page.wait_for_timeout(350)
    pushes_after_interrupt = page.evaluate("() => window.__rtPlayerMessages.filter(m => m.type === 'push').length")
    check(pushes_after_interrupt == pushes_before_interrupt, f"late audio after interrupt must not be pushed: {pushes_before_interrupt} -> {pushes_after_interrupt}")
    check(page.evaluate("() => window.__rtPlayerMessages.some(m => m.type === 'reset')"), "interrupt must reset the continuous player buffer")
    pixel_after2 = canvas_pixel(page)
    check(pixel_after2[0] <= 20 and pixel_after2[1] <= 25 and pixel_after2[2] <= 35, f"late video after interrupt must not redraw canvas: {pixel_after2}")
    if not mobile:
        shot(page, "m3-realtime-interrupted.jpg")

    # Unmount/route change -> close WS, stop mic tracks, close AudioContext.
    page.evaluate("window.history.pushState({}, '', '/'); window.dispatchEvent(new PopStateEvent('popstate'))")
    page.wait_for_timeout(600)
    cleanup = page.evaluate("() => ({ tracks: window.__tracksStopped, audioClosed: window.__audioClosed })")
    check(cleanup["tracks"] >= 1, f"microphone tracks must be stopped on unmount: {cleanup}")
    check(cleanup["audioClosed"] >= 1, f"AudioContext must be closed on unmount: {cleanup}")
    check(server.closed, "WebSocket must be closed when leaving Studio")
    check(not errors, f"page errors: {errors}")
    perr = [e for e in errors if "Failed to load resource" not in e]
    check(not perr, f"unexpected page errors: {perr}")
    context.close()
    print(f"  realtime success flow ({'mobile' if mobile else 'desktop'}) PASS; interrupt latency {elapsed:.3f}s", flush=True)


def run_failure_flow(browser, *, ws_close: bool) -> None:
    context, server = make_context(browser, session_mode="ok" if ws_close else "unavailable", ws_close=ws_close)
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.goto(f"{BASE}/studio/muse", wait_until="networkidle")
    page.wait_for_timeout(800)
    connect = page.get_by_role("button", name=re.compile("连接实时流|重试实时连接"))
    check(connect.count() >= 1, "connect button visible")
    connect.first.click()
    page.wait_for_selector("text=实时语音直通暂不可用，请使用按轮生成视频（MP4）", timeout=12000)
    body_text = page.locator("main").inner_text()
    check("实时语音直通暂不可用，请切换到按轮生成视频（MP4）继续体验。" in body_text, "friendly realtime fallback hint shown")
    check("模型服务暂不可用" not in body_text and "模型服务待接入" not in body_text, "WS failure must not show misleading model-unavailable copy")
    switch = page.get_by_role("button", name="切换到按轮生成视频（MP4）").first
    check(switch.is_visible(), "fallback alert offers switch-to-turn-MP4 action")
    if not ws_close:
        shot(page, "m3-realtime-fallback.jpg")
    switch.click()
    page.wait_for_timeout(400)
    check(page.locator("#turn-record-button").count() == 1, "switching to turn_mp4 works after realtime failure")
    check(not errors, f"page errors: {errors}")
    context.close()
    print(f"  realtime failure flow ({'ws close' if ws_close else 'REST 503'}) PASS", flush=True)


def run_bursty_flow(browser) -> None:
    """Public-network regression: bursty/lagged frames must still update audio clock and draw latest video.

    First cluster is played, then the clock advances past the next cluster's media timestamps (simulating
    200-720ms delivery clusters / slower-than-realtime tunnel); the second (blue) cluster arrives very late.
    Old behavior dropped late audio and all stale video -> canvas stayed red/black; fixed playback re-anchors
    the audio clock and draws the newest stale frame.
    """
    context, server = make_context(browser)
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.goto(f"{BASE}/studio/muse", wait_until="networkidle")
    page.wait_for_timeout(700)
    page.get_by_role("button", name="连接实时流").first.click()
    page.wait_for_selector("text=已就绪", timeout=10000)
    page.wait_for_timeout(150)
    page.locator('button[aria-label="开始说话"]').first.click()
    deadline = time.monotonic() + 5
    while len(server.mic_frames) < 3 and time.monotonic() < deadline:
        page.wait_for_timeout(80)
    page.locator('button[aria-label="结束并发送"]').first.click()
    page.wait_for_timeout(300)
    server.send_reply_start()
    base = 12000
    # Cluster A: 30 ticks = 60 audio frames (1.2s media) so the 900ms prebuffer can start playback.
    server.send_cluster(0, 30, base, server.jpeg)
    wait_canvas_painted(page, timeout=6000)
    page.wait_for_timeout(1500)
    # Cluster B arrives after cluster A's 1.2s media has drained -> forced underrun -> rebuffer at 1050ms.
    server.send_cluster(30, 30, base, server.jpeg_blue)
    blue = wait_canvas_blue(page, timeout=6000)
    check(blue[2] > 150 and blue[0] < 140, f"lagged burst must draw the newest video frame (blue), got {blue}")
    page.wait_for_timeout(250)
    check(server.audio_frames_sent == 120 and server.video_frames_sent == 60, f"burst frames sent: {server.audio_frames_sent}/{server.video_frames_sent}")
    page.wait_for_function("() => window.__rtPlayerMessages.filter(m => m.type === 'push').reduce((a, m) => a + m.len, 0) >= 120 * 320", timeout=5000)
    p_msgs = page.evaluate("() => window.__rtPlayerMessages")
    check(sum(m["len"] for m in p_msgs if m["type"] == "push") == 120 * 320, "bursty delivery must push every audio sample without drops")
    start_index = next((i for i, m in enumerate(p_msgs) if m["type"] == "start"), -1)
    check(start_index >= 0, "player start message present in bursty flow")
    check(not any(m["type"] == "reset" for m in p_msgs[start_index:]), "bursty/lagged frames must not reset/hard-cut the audio player")
    check(any(m["type"] == "config" and (m.get("rebufferSamples") or 0) >= 1050 * 16 for m in p_msgs), "underrun must raise adaptive rebuffer lead to >=1050ms (900+150)")
    check(page.evaluate("() => window.__rtAudioStops") == 0, "bursty delivery must not hard-stop audio sources")
    shot(page, "m7-bursty-lag-latest-frame.jpg")
    page.get_by_role("button", name="打断", exact=True).first.click()
    page.wait_for_timeout(350)
    check(not errors, f"bursty flow page errors: {errors}")
    context.close()
    print("  realtime bursty/lagged flow PASS; audio re-anchored, latest stale video frame drawn", flush=True)


def run_half_duplex_flow(browser) -> None:
    """P1 regression: idle silence before speaking never gates; gate closes only after speech+silence or reply.start.

    Uses a synthetic controllable mic stream (amplitude 0 = silence, >0 = speech tone) to cover:
    a) listening with 1.3s silence -> speak still sends 0x01;
    b) speech + >=1s silence gates uplink -> reply.start keeps gate -> reply.done + drain guard resumes;
       after resume another 1.3s idle silence does NOT gate; subsequent speech still uplink normally.
    """
    context, server = make_context(browser, synthetic_mic=True)
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.goto(f"{BASE}/studio/muse", wait_until="networkidle")
    page.wait_for_timeout(700)
    page.get_by_role("button", name="连接实时流").first.click()
    page.wait_for_selector("text=已就绪", timeout=10000)
    page.wait_for_timeout(150)
    page.locator('button[aria-label="开始说话"]').first.click()
    deadline = time.monotonic() + 6
    while len(server.mic_frames) < 3 and time.monotonic() < deadline:
        page.wait_for_timeout(80)
    check(len(server.mic_frames) >= 3, "synthetic silent mic still produces 0x01 frames")

    # Scenario (a): initial 1.3s of pure silence must NOT enter generating/gate the uplink.
    page.wait_for_timeout(1300)
    text_idle = page.locator("main").inner_text()
    check("生成中…" not in text_idle, "idle silence before speaking must not enter generating state")
    count_idle_a = len(server.mic_frames)
    page.wait_for_timeout(260)
    check(len(server.mic_frames) > count_idle_a, "idle silence before speaking must keep sending 0x01")
    # Ultra-short blip (<160ms) must not mark speechSeen or gate/thinking.
    page.evaluate("window.__rtSetMicAmplitude(0.28)")
    page.wait_for_timeout(60)
    page.evaluate("window.__rtSetMicAmplitude(0)")
    page.wait_for_timeout(1150)
    check("生成中…" not in page.locator("main").inner_text(), "sub-160ms voice blip must not enter generating/gate")
    count_blip = len(server.mic_frames)
    page.wait_for_timeout(250)
    check(len(server.mic_frames) > count_blip, "sub-160ms voice blip must not close uplink")
    # Speak after idle silence: uplink continues normally.
    page.evaluate("window.__rtSetMicAmplitude(0.28)")
    page.wait_for_timeout(350)
    count_spoke = len(server.mic_frames)
    page.wait_for_timeout(260)
    check(len(server.mic_frames) > count_spoke, "speech after initial idle silence must keep uplink active")

    # Speech has been seen; silence >=1000ms now closes the half-duplex gate and enters generating state.
    page.evaluate("window.__rtSetMicAmplitude(0)")
    page.wait_for_timeout(1180)
    check("生成中…" in page.locator("main").inner_text(), "speech followed by silence enters generating state")
    page.wait_for_timeout(320)
    gated_count = len(server.mic_frames)
    page.wait_for_timeout(420)
    check(len(server.mic_frames) == gated_count, f"uplink must stop after speech+silence gate: {gated_count} -> {len(server.mic_frames)}")
    # reply.start keeps the gate closed through thinking/speaking.
    server.send_reply_start()
    page.wait_for_timeout(260)
    reply_count = len(server.mic_frames)
    page.wait_for_timeout(450)
    check(len(server.mic_frames) == reply_count, f"0x01 must stay gated during reply: {reply_count} -> {len(server.mic_frames)}")
    # reply.done drains + 350ms guard -> uplink resumes.
    server.send_reply_done(0)
    page.wait_for_timeout(180)
    early = len(server.mic_frames)
    deadline = time.monotonic() + 3.0
    while len(server.mic_frames) <= early and time.monotonic() < deadline:
        page.wait_for_timeout(80)
    check(len(server.mic_frames) > early, f"uplink must resume after reply.done drain guard: {early} -> {len(server.mic_frames)}")

    # Scenario (b): after resume, 1.3s idle silence must NOT gate; speech then still uplinks normally.
    page.wait_for_timeout(1300)
    resumed_idle_text = page.locator("main").inner_text()
    check("生成中…" not in resumed_idle_text, "idle silence after reply.done resume must not enter generating state")
    count_idle_b = len(server.mic_frames)
    page.wait_for_timeout(260)
    check(len(server.mic_frames) > count_idle_b, "idle silence after reply.done resume must keep sending 0x01")
    page.evaluate("window.__rtSetMicAmplitude(0.28)")
    page.wait_for_timeout(350)
    count_spoke_b = len(server.mic_frames)
    page.wait_for_timeout(260)
    check(len(server.mic_frames) > count_spoke_b, "speech after reply.done idle silence must keep uplink active")

    stop_btn = page.locator('button[aria-label="结束并发送"]')
    if stop_btn.count():
        stop_btn.first.click()
    page.wait_for_timeout(200)
    check(not errors, f"half-duplex page errors: {errors}")
    context.close()
    print("  realtime half-duplex P1 flow PASS; idle silence never gates, speech+silence/reply.start gate, done resumes, post-resume idle+speech works", flush=True)

def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
                "--autoplay-policy=no-user-gesture-required",
            ],
        )
        run_success_flow(browser, mobile=False)
        run_success_flow(browser, mobile=True)
        run_bursty_flow(browser)
        run_half_duplex_flow(browser)
        run_failure_flow(browser, ws_close=False)
        run_failure_flow(browser, ws_close=True)
        browser.close()
    print("M3 REALTIME SMOKE PASSED", flush=True)


if __name__ == "__main__":
    main()
