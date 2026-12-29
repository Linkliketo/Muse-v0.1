"""M2-03 live-mode smoke (mocked network): Studio turn_mp4 record -> upload -> MP4 playback + AI/non-commercial/download guards.

Uses real frontend mode (VITE_USE_MOCK=false) with Playwright network interception, a fake microphone device,
and a synthetic /sessions + /sessions/{id}/turn-mp4 backend response so the Studio recording/upload/playback path is
verified without needing the GPU worker. Also verifies no offline banner before a real failure, and the "模型服务暂不可用，请稍后重试" banner + localized error when the bridge is down.

Run:
  python <webapp-testing>/scripts/with_server.py --server "npm run dev" --port 5173 -- python scripts/m2_turn_smoke.py
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import Page, Route, sync_playwright

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:5173")
OUT = Path(__file__).resolve().parent.parent / "reports" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)

USER = {
    "id": "00000000-0000-4000-8000-000000000001",
    "email": "turn-live@example.com",
    "nickname": "Turn Tester",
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
    "id": "00000000-0000-4000-8000-000000000301",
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


def check(cond: bool, message: str) -> None:
    if not cond:
        raise AssertionError(message)


def envelope(data: object, code: str = "OK", message: str = "") -> str:
    return json.dumps({"code": code, "message": message, "data": data, "trace_id": "m2-smoke"})


def shot(page: Page, name: str, full_page: bool = False) -> None:
    page.wait_for_timeout(200)
    page.screenshot(path=str(OUT / name), full_page=full_page, type="jpeg", quality=82)
    print(f"  screenshot: {name}", flush=True)


def install_routes(
    context,
    state: dict,
) -> None:
    """state: download_allowed(bool), bridge_down(bool), captures(dict)."""
    def handler(route: Route) -> None:
        request = route.request
        url = request.url
        method = request.method
        path = url.split("/api/v1", 1)[-1].split("?")[0]
        headers = {"content-type": "application/json; charset=utf-8"}
        if path == "/me":
            route.fulfill(status=200, headers=headers, body=envelope(USER))
            return
        if path == "/persona-profiles" and method == "GET":
            route.fulfill(status=200, headers=headers, body=envelope({"items": [PERSONA]}))
            return
        if path == "/models" and method == "GET":
            model = {**MODEL, "is_download_allowed": bool(state.get("download_allowed"))}
            route.fulfill(status=200, headers=headers, body=envelope({"items": [model]}))
            return
        if path == "/sessions" and method == "POST":
            try:
                state.setdefault("session_bodies", []).append(json.loads(request.post_data or "{}"))
            except Exception:
                state.setdefault("session_bodies", []).append({})
            route.fulfill(
                status=201,
                headers=headers,
                body=envelope({
                    "id": "11111111-1111-4111-8111-111111111111",
                    "persona_profile_id": PERSONA["id"],
                    "model_version_id": MODEL["id"],
                    "interaction_mode": "voice_direct",
                    "delivery_type": "turn_mp4",
                    "status": "created",
                    "worker_session_id": "worker-turn-1",
                    "ws_path": None,
                    "locale": "zh-CN",
                    "created_at": "2026-12-28T00:00:00Z",
                    "is_ai_generated": True,
                    "non_commercial_notice": NOTICE,
                }),
            )
            return
        if re.search(r"/sessions/[^/]+/turn-mp4$", path) and method == "POST":
            raw = request.post_data_buffer or b""
            state.setdefault("turn_requests", []).append({
                "content_type": request.headers.get("content-type", ""),
                "has_audio_file": b'name="audio_file"' in raw,
                "bytes": len(raw),
            })
            if state.get("bridge_down"):
                route.fulfill(
                    status=502,
                    headers=headers,
                    body=json.dumps({
                        "code": "MODEL_UNAVAILABLE",
                        "message": "model bridge unavailable",
                        "data": None,
                        "trace_id": "m2-smoke",
                    }),
                )
                return
            route.fulfill(
                status=200,
                headers=headers,
                body=envelope({
                    "turn_id": "22222222-2222-4222-8222-222222222222",
                    "reply_text": "我在听，你的语音已经收到。",
                    "audio_url": "/api/v1/media/33333333-3333-4333-8333-333333333333/play",
                    "video_mp4_url": "/api/v1/media/44444444-4444-4444-8444-444444444444/play",
                    "duration_ms": 3200,
                    "is_ai_generated": True,
                    "non_commercial_notice": NOTICE,
                }),
            )
            return
        if path.startswith("/media/"):
            # Keep media probing quiet; element/attribute assertions cover playback wiring.
            route.fulfill(status=200, headers={"content-type": "video/mp4"}, body=b"")
            return
        route.fulfill(status=404, headers=headers, body=envelope(None, "RESOURCE_NOT_FOUND", "not mocked"))
    context.route("**/api/v1/**", handler)


def open_turn_mode(page: Page, target: str = "turn_mp4") -> None:
    page.goto(f"{BASE}/studio/muse", wait_until="networkidle")
    page.wait_for_timeout(900)
    if target == "turn_mp4":
        page.locator('button[aria-pressed]').filter(has_text=re.compile("按轮")).first.click()
        page.wait_for_timeout(350)
    else:
        page.wait_for_timeout(250)


def record_turn(page: Page, wait_ms: int = 1300) -> None:
    record = page.locator("#turn-record-button")
    check(record.count() == 1, "turn record button present")
    record.click()
    page.wait_for_timeout(wait_ms)
    # Button text should switch to stop while recording.
    check("结束录音并生成" in record.inner_text(), "record button switches to stop state while recording")
    record.click()


def main() -> None:
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"],
        )

        # ---- Case 1: bridge available, download disabled (is_download_allowed=false) ----
        state1: dict = {"download_allowed": False, "bridge_down": False}
        ctx1 = browser.new_context(viewport={"width": 1280, "height": 900}, locale="zh-CN", permissions=["microphone"])
        ctx1.add_init_script(
            "localStorage.setItem('sentiluna.auth.v1', JSON.stringify({accessToken:'test-token', refreshToken:'test-refresh', user:"
            + json.dumps(USER)
            + "})); localStorage.setItem('sentiluna.locale', 'zh-CN');"
        )
        install_routes(ctx1, state1)
        page1 = ctx1.new_page()
        page1.on("pageerror", lambda err: errors.append(f"case1 pageerror: {err}"))
        open_turn_mode(page1)
        check(page1.locator("#turn-record-button").count() == 1, "turn_mp4 panel visible")
        # Before any real failure, live mode is unknown/online: turn_mp4 must not show an offline banner.
        pre_text1 = page1.locator("main").inner_text()
        check("模型服务待接入" not in pre_text1 and "模型服务暂不可用" not in pre_text1, "turn_mp4 hides offline banner before first real failure")
        check("高算力服务暂未上线" not in pre_text1, "no legacy high-compute-offline copy by default")
        record_turn(page1)
        # Wait for the mocked turn-mp4 response and playback element.
        page1.wait_for_selector("main video", timeout=12000)
        page1.wait_for_timeout(400)
        check(len(state1.get("session_bodies", [])) == 1, "POST /sessions called once")
        session_body = state1["session_bodies"][0]
        check(session_body.get("delivery_type") == "turn_mp4", f"session delivery_type turn_mp4: {session_body}")
        check(session_body.get("persona_profile_id") == PERSONA["id"], "session persona_profile_id sent")
        check(session_body.get("model_version_id") == MODEL["id"], f"session model_version_id sent: {session_body}")
        check(session_body.get("interaction_mode") == "voice_direct", "session interaction_mode voice_direct")
        turns1 = state1.get("turn_requests", [])
        check(len(turns1) == 1, "POST /sessions/{id}/turn-mp4 called once")
        check(turns1[0]["has_audio_file"] and turns1[0]["bytes"] > 500, f"multipart audio_file uploaded: {turns1[0]}")
        check("multipart/form-data" in turns1[0]["content_type"], "turn upload is multipart/form-data")

        video = page1.locator("main video").first
        check(video.count() == 1, "video element rendered")
        check(video.get_attribute("controls") is not None, "video has native controls (play/pause/seek/volume)")
        check(video.evaluate("el => el.playsInline === true"), "video is playsInline")
        check(video.get_attribute("controlslist") is not None and "nodownload" in video.get_attribute("controlslist").lower(), "video controlsList nodownload")
        check("/api/v1/media/" in (video.get_attribute("src") or ""), "video src is controlled media URL")
        check("token=" in (video.get_attribute("src") or ""), "video src carries media token")
        main_text1 = page1.locator("main").inner_text()
        check("AI 生成" in main_text1, "AI-generated badge present")
        check(NOTICE not in main_text1 and "暂不支持下载" not in main_text1, "fine print is no longer resident on the turn panel")
        result_help = page1.get_by_role("button", name="回复视频说明")
        check(result_help.count() >= 1, "turn result exposes '?' help trigger")
        result_help.first.click()
        page1.wait_for_selector('[role="tooltip"]', timeout=3000)
        tip_text1 = page1.locator('[role="tooltip"]').inner_text()
        check(NOTICE in tip_text1, f"non-commercial notice present in result tooltip: {tip_text1[:160]}")
        check("暂不支持下载" in tip_text1, f"download disabled note shown in result tooltip: {tip_text1[:160]}")
        page1.keyboard.press("Escape")
        page1.wait_for_timeout(150)
        check(page1.get_by_role("link", name="下载视频").count() == 0, "download link hidden when is_download_allowed=false")
        check("模型服务待接入" not in page1.locator("main").inner_text() and "模型服务暂不可用" not in page1.locator("main").inner_text(), "offline notice clears after successful turn")
        check("回复视频已生成" in page1.locator("main").inner_text(), "turn success notice shown")
        shot(page1, "m2-turn-01-recorded-result-no-download.jpg")

        # ---- Case 2: bridge available, download allowed (is_download_allowed=true) ----
        state1["download_allowed"] = True
        open_turn_mode(page1)
        record_turn(page1)
        page1.wait_for_selector("main video", timeout=12000)
        page1.wait_for_timeout(400)
        download_link = page1.get_by_role("link", name="下载视频")
        check(download_link.count() == 1, "download link shown when is_download_allowed=true")
        href = download_link.first.get_attribute("href") or ""
        check("/api/v1/media/" in href and "token=" in href, f"download link uses media token URL: {href[:120]}")
        check("暂不支持下载" not in page1.locator("main").inner_text(), "disabled note hidden from page when download allowed")
        page1.get_by_role("button", name="回复视频说明").first.click()
        page1.wait_for_selector('[role="tooltip"]', timeout=3000)
        tip_text2 = page1.locator('[role="tooltip"]').inner_text()
        check("暂不支持下载" not in tip_text2, f"disabled note absent from tooltip when download allowed: {tip_text2[:160]}")
        page1.keyboard.press("Escape")
        page1.wait_for_timeout(150)
        shot(page1, "m2-turn-02-download-allowed.jpg")
        ctx1.close()

        # ---- Case 3: bridge unavailable -> graceful "模型服务待接入" fallback ----
        state3: dict = {"download_allowed": False, "bridge_down": True}
        ctx3 = browser.new_context(viewport={"width": 1280, "height": 900}, locale="zh-CN", permissions=["microphone"])
        ctx3.add_init_script(
            "localStorage.setItem('sentiluna.auth.v1', JSON.stringify({accessToken:'test-token', refreshToken:'test-refresh', user:"
            + json.dumps(USER)
            + "})); localStorage.setItem('sentiluna.locale', 'zh-CN');"
        )
        install_routes(ctx3, state3)
        page3 = ctx3.new_page()
        page3.on("pageerror", lambda err: errors.append(f"case3 pageerror: {err}"))
        open_turn_mode(page3)
        pre_text3 = page3.locator("main").inner_text()
        check("模型服务暂不可用" not in pre_text3 and "模型服务待接入" not in pre_text3, "turn_mp4 hides offline banner before failure")
        record_turn(page3)
        page3.wait_for_timeout(1200)
        text3 = page3.locator("main").inner_text()
        check(len(state3.get("turn_requests", [])) == 1, "failed turn request sent")
        check("模型服务暂不可用" in text3, "real model failure shows unavailable banner")
        check("模型服务暂不可用，请稍后重试" in text3, "unavailable banner/error contains retry-later copy")
        check("模型服务待接入" not in text3 and "高算力服务暂未上线" not in text3, "legacy pending/high-compute copy removed after failure")
        check(page3.locator("main video").count() == 0, "no fake video when bridge unavailable")
        shot(page3, "m2-turn-03-bridge-unavailable.jpg")
        ctx3.close()

        browser.close()

    if errors:
        print("PAGE ERRORS:", flush=True)
        for item in errors:
            print("  -", item, flush=True)
        raise SystemExit(1)
    print("M2 TURN SMOKE PASSED", flush=True)


if __name__ == "__main__":
    main()
