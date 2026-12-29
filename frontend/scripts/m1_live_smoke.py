"""M1 live smoke test: FastAPI backend on 127.0.0.1:8000 + Vite frontend on 127.0.0.1:5173 (VITE_USE_MOCK=false).

Covers: portal models, register, live Studio offline state, persona creation (real multipart + media token),
token refresh on 401 (/me), login, and voice-consent start/verify. When the consent ASR bridge (18091) is ready,
generates the challenge sentence with Windows SAPI (Huihui) and feeds it through a synthetic MediaStream so the
real verify endpoint can pass; otherwise it still exercises the failure/error path.

Usage:
  python scripts/m1_live_smoke.py
"""
from __future__ import annotations

import base64
import json
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
import zlib
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:5173")
BACKEND = os.environ.get("BACKEND_URL", "http://127.0.0.1:8000")
OUT = Path(__file__).resolve().parent.parent / "reports" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
RUN_ID = str(int(time.time()))


def shot(page: Page, name: str, full_page: bool = False) -> None:
    page.wait_for_timeout(250)
    page.screenshot(path=str(OUT / name), full_page=full_page, type="jpeg", quality=82)
    print(f"  screenshot: {name}", flush=True)


def make_png(width: int = 128, height: int = 128) -> bytes:
    raw = b"".join(b"\x00" + bytes([157, 187, 247]) * width for _ in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def make_wav(seconds: float = 4.0, rate: int = 16000) -> bytes:
    count = int(seconds * rate)
    frames = bytearray()
    for i in range(count):
        sample = int(0.2 * 32767 * math.sin(2 * math.pi * 220 * i / rate))
        frames += struct.pack("<h", sample)
    data = bytes(frames)
    return (
        b"RIFF"
        + struct.pack("<I", 36 + len(data))
        + b"WAVE"
        + b"fmt "
        + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
        + b"data"
        + struct.pack("<I", len(data))
        + data
    )


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def backend_health() -> dict:
    with urllib.request.urlopen(f"{BACKEND}/api/v1/health", timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def consent_asr_ready() -> bool:
    try:
        with urllib.request.urlopen("http://127.0.0.1:18091/health/ready", timeout=2) as response:
            data = json.loads(response.read().decode("utf-8"))
            return bool(data.get("ready")) or data.get("status") == "ready"
    except Exception:
        return False


def synthesize_speech_wav(text: str) -> Path | None:
    """Use the installed Windows zh-CN SAPI voice (Microsoft Huihui Desktop) to render a WAV."""
    try:
        tmp_dir = Path(tempfile.gettempdir())
        txt_path = tmp_dir / f"muse_tts_{RUN_ID}.txt"
        wav_path = tmp_dir / f"muse_tts_{RUN_ID}.wav"
        txt_path.write_text(text, encoding="utf-8")
        ps = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.SelectVoice('Microsoft Huihui Desktop'); "
            f"$s.SetOutputToWaveFile('{wav_path.as_posix()}'); "
            f"$t = [IO.File]::ReadAllText('{txt_path.as_posix()}', [Text.Encoding]::UTF8); "
            "$s.Speak($t); $s.Dispose()"
        )
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", ps],
            check=True,
            timeout=90,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        if wav_path.exists() and wav_path.stat().st_size > 2000:
            return wav_path
    except Exception as exc:  # pragma: no cover - environment dependent
        print(f"  TTS synthesis unavailable: {exc}", flush=True)
    return None


def inject_synthetic_mic(page: Page, wav_path: Path) -> None:
    """Replace getUserMedia with a synthetic MediaStream playing the given WAV (for consent verification)."""
    wav_b64 = base64.b64encode(wav_path.read_bytes()).decode("ascii")
    page.evaluate(
        """async ({ b64 }) => {
            const bin = atob(b64);
            const bytes = new Uint8Array(bin.length);
            for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
            const Ctx = window.AudioContext || window.webkitAudioContext;
            const ctx = new Ctx();
            const buffer = await ctx.decodeAudioData(bytes.buffer);
            const dest = ctx.createMediaStreamDestination();
            const src = ctx.createBufferSource();
            src.buffer = buffer;
            src.connect(dest);
            window.__museTtsEnded = false;
            window.__museTtsUsed = false;
            navigator.mediaDevices.getUserMedia = async () => {
                if (!window.__museTtsUsed) {
                    window.__museTtsUsed = true;
                    try { await ctx.resume(); } catch (e) {}
                    src.onended = () => { window.__museTtsEnded = true; };
                    src.start();
                }
                return dest.stream;
            };
        }""",
        {"b64": wav_b64},
    )


def main() -> None:
    health = backend_health()
    print("backend health:", json.dumps(health.get("data", {}).get("status"), ensure_ascii=False), flush=True)
    check(health.get("data", {}).get("status") == "ok", "backend health must be ok (db+redis up)")

    asr_ready = consent_asr_ready()
    print("consent ASR 18091 ready:", asr_ready, flush=True)
    ts = str(int(time.time()))
    email = f"m1front{ts}@sentiluna.dev"
    password = "FrontTest123"
    console_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"],
        )
        context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
        context.grant_permissions(["microphone"])
        page = context.new_page()
        page.on("pageerror", lambda err: console_errors.append(f"pageerror: {err}"))
        page.on("console", lambda msg: console_errors.append(f"console.{msg.type}: {msg.text}") if msg.type == "error" else None)

        # 1. Live portal
        print("[1] Live portal / models", flush=True)
        page.goto(f"{BASE}/", wait_until="networkidle")
        page.wait_for_selector("#series-panel-muse", timeout=8000)
        page.wait_for_selector("#series-panel-muse >> text=Free · 免费体验", timeout=8000)
        check("Muse" in page.locator("h1").inner_text() or "感于万象" in page.locator("h1").inner_text(), "home hero rendered")
        check(page.get_by_role("tab", name="World").is_visible(), "World tab present")
        check(page.get_by_text("Free · 免费体验").first.is_visible(), "live free chip visible")
        shot(page, "m1-live-01-home.jpg", full_page=True)

        # 2. Register (live) -> /muse
        print("[2] Register live user -> /muse (offline model notice)", flush=True)
        page.goto(f"{BASE}/register?redirect=%2Fmuse", wait_until="networkidle")
        page.wait_for_timeout(300)
        page.locator("#register-nickname").fill("联调用户")
        page.locator("#register-email").fill(email)
        page.locator("#register-password").fill(password)
        page.locator("#register-confirm-password").fill(password)
        with page.expect_response(lambda r: r.url.endswith("/api/v1/auth/register") and r.request.method == "POST") as reg_info:
            page.locator("form").get_by_role("button", name="注册", exact=True).click()
        reg_resp = reg_info.value
        print("  POST /auth/register ->", reg_resp.status, flush=True)
        check(reg_resp.status == 201, f"register should return 201, got {reg_resp.status}")
        page.wait_for_url(re.compile(r"/muse$"), timeout=10000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(900)
        live_offline_text = "模型服务待接入"
        body = page.locator("body").inner_text()
        check(live_offline_text in body, "live Studio must show model service pending notice")
        check("高算力服务暂未上线" in body, "live Studio must explain high-compute service is offline")
        check("我在听" not in body, "live mode must not fabricate mock replies")
        shot(page, "m1-live-02-studio-offline.jpg")

        # 3. Persona create (live multipart)
        print("[3] Persona create live multipart + media token", flush=True)
        page.goto(f"{BASE}/muse/personas", wait_until="networkidle")
        page.wait_for_timeout(500)
        page.get_by_role("button", name="新建角色底档").first.click()
        page.locator("#persona-name").fill("联调角色")
        page.locator("input[type='file'][accept*='image']").set_input_files(
            {"name": "portrait.png", "mimeType": "image/png", "buffer": make_png()}
        )
        page.locator("input[type='file'][accept*='audio']").set_input_files(
            {"name": "reference.wav", "mimeType": "audio/wav", "buffer": make_wav(4.0)}
        )
        page.wait_for_timeout(600)
        with page.expect_response(lambda r: r.url.endswith("/api/v1/persona-profiles") and r.request.method == "POST") as create_info:
            page.get_by_role("button", name="创建角色底档").click()
        create_resp = create_info.value
        print("  POST /persona-profiles ->", create_resp.status, flush=True)
        check(create_resp.status == 201, f"persona create should return 201, got {create_resp.status}")
        page.wait_for_selector("text=角色底档已创建。", timeout=8000)
        card = page.locator("article", has_text="联调角色")
        check(card.is_visible(), "created persona card visible")
        check("未授权" in card.inner_text(), "new live persona starts unverified")
        page.wait_for_function(
            "() => { const img = document.querySelector('article img'); return img && img.complete && img.naturalWidth > 0; }",
            timeout=8000,
        )
        audio_src = card.locator("audio").get_attribute("src") or ""
        check("token=" in audio_src, f"media audio URL should carry ?token=: {audio_src}")
        check("/api/v1/media/" in audio_src, f"media audio URL should be /api/v1/media: {audio_src}")
        shot(page, "m1-live-03-persona-created.jpg", full_page=True)
        consent_href = card.get_by_role("link", name="开始授权朗读").get_attribute("href") or ""
        persona_id = consent_href.split("/personas/")[1].split("/consent")[0]

        # 4. Token refresh on 401 (/me) with corrupted access token but valid refresh token
        print("[4] 401 -> /auth/refresh retry on /me", flush=True)
        before = page.evaluate("JSON.parse(localStorage.getItem('sentiluna.auth.v1'))")
        page.evaluate(
            """() => {
                const s = JSON.parse(localStorage.getItem('sentiluna.auth.v1'));
                s.accessToken = 'invalid.access.token';
                localStorage.setItem('sentiluna.auth.v1', JSON.stringify(s));
            }"""
        )
        with page.expect_response(lambda r: r.url.endswith("/api/v1/auth/refresh") and r.request.method == "POST") as refresh_info:
            page.reload(wait_until="networkidle")
        refresh_resp = refresh_info.value
        print("  POST /auth/refresh ->", refresh_resp.status, flush=True)
        check(refresh_resp.status == 200, f"refresh should return 200, got {refresh_resp.status}")
        page.wait_for_selector("text=我的角色底档", timeout=8000)
        check("/muse/personas" in page.url, "user remains on protected page after silent refresh")
        after = page.evaluate("JSON.parse(localStorage.getItem('sentiluna.auth.v1'))")
        check(after["accessToken"] != "invalid.access.token", "access token replaced after refresh")
        check(after["accessToken"].count(".") == 2, "new access token looks like a JWT")
        check(after["refreshToken"] != before["refreshToken"], "refresh token rotated")
        print("  token refresh OK (access+refresh rotated)", flush=True)

        # 5. Consent start + on-site reading + verify
        print("[5] Consent start/verify live", flush=True)
        page.goto(f"{BASE}/muse/personas/{persona_id}/consent", wait_until="networkidle")
        try:
            page.wait_for_selector("blockquote", timeout=8000)
        except Exception:
            shot(page, "_debug-consent.jpg", full_page=True)
            print("CONSENT PAGE TEXT:", page.locator("main").inner_text()[:900], flush=True)
            print("CONSOLE:", console_errors[-5:], flush=True)
            raise
        page.wait_for_timeout(400)
        challenge_text = page.locator("blockquote").inner_text().strip()
        digits_match = re.search(r"\d{4}", challenge_text)
        check(digits_match is not None, f"challenge must contain 4 digits: {challenge_text}")
        highlighted = page.locator("blockquote span.font-mono").first.inner_text().strip()
        check(re.fullmatch(r"\d{4}", highlighted) is not None, f"digits should be mono-highlighted: {highlighted!r}")
        check("授权句有效期剩余" in page.locator("main").inner_text(), "expiry countdown visible")
        shot(page, "m1-live-04-consent-challenge.jpg", full_page=True)

        tts_path: Path | None = None
        if asr_ready:
            # Speak digits one by one so ASR transcribes the 4 digits explicitly.
            tts_text = re.sub(r"\d{4}", lambda m: " ".join(m.group(0)), challenge_text)
            tts_path = synthesize_speech_wav(tts_text)
            print("  TTS challenge wav:", tts_path, flush=True)
        if tts_path is not None:
            inject_synthetic_mic(page, tts_path)

        page.get_by_role("button", name="开始朗读录音").click()
        page.wait_for_timeout(700)
        if tts_path is not None:
            deadline = time.time() + 40
            while time.time() < deadline and not page.evaluate("window.__museTtsEnded === true"):
                page.wait_for_timeout(400)
            check(page.evaluate("window.__museTtsEnded === true"), "TTS audio should finish playing")
            page.wait_for_timeout(300)
        else:
            page.wait_for_timeout(3400)
        page.get_by_role("button", name="停止录音").click()
        page.wait_for_selector("button:has-text('提交校验')", timeout=8000)
        page.wait_for_timeout(500)
        with page.expect_response(lambda r: "/voice-consent/verify" in r.url and r.request.method == "POST", timeout=60000) as verify_info:
            page.get_by_role("button", name="提交校验").click()
        verify_resp = verify_info.value
        print("  POST /voice-consent/verify ->", verify_resp.status, flush=True)
        page.wait_for_timeout(600)
        if verify_resp.status == 200:
            page.wait_for_selector("h2:has-text('参考录音已授权')", timeout=8000)
            shot(page, "m1-live-05-consent-success.jpg", full_page=True)
            print("  consent verification PASSED live", flush=True)
        else:
            verify_body = verify_resp.text()
            print("  verify error body:", verify_body[:300], flush=True)
            page.wait_for_selector("text=校验未通过", timeout=8000)
            shot(page, "m1-live-05-consent-failure.jpg", full_page=True)
            if tts_path is not None:
                raise AssertionError(f"expected consent verify pass with TTS, got {verify_resp.status}: {verify_body}")

        # 6. Login again live (new context with cleared storage)
        print("[6] Login live user", flush=True)
        context.close()
        login_ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="zh-CN")
        lp = login_ctx.new_page()
        lp.on("pageerror", lambda err: console_errors.append(f"login pageerror: {err}"))
        lp.goto(f"{BASE}/login?redirect=%2Fmuse%2Fpersonas", wait_until="networkidle")
        lp.wait_for_timeout(300)
        lp.locator("#login-email").fill(email)
        lp.locator("#login-password").fill(password)
        with lp.expect_response(lambda r: r.url.endswith("/api/v1/auth/login") and r.request.method == "POST") as login_info:
            lp.locator("form").get_by_role("button", name="登录", exact=True).click()
        login_resp = login_info.value
        print("  POST /auth/login ->", login_resp.status, flush=True)
        check(login_resp.status == 200, f"login should return 200, got {login_resp.status}")
        lp.wait_for_url(re.compile(r"/muse/personas$"), timeout=10000)
        lp.wait_for_selector("text=联调角色", timeout=8000)
        shot(lp, "m1-live-06-login-personas.jpg", full_page=True)
        login_ctx.close()
        browser.close()

    if console_errors:
        print("CONSOLE ERRORS:", flush=True)
        for item in console_errors:
            print("  -", item, flush=True)
        # 401 from the intentionally corrupted token is expected and handled by refresh; ignore resource errors for that probe.
        real_errors = [e for e in console_errors if "status of 401" not in e and "Failed to load resource" not in e]
        if real_errors:
            raise SystemExit(1)
    print("M1 LIVE SMOKE PASSED", flush=True)


if __name__ == "__main__":
    main()
