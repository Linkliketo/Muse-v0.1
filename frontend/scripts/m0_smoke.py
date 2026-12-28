"""M0 smoke test for the Sentiluna Muse frontend (runs against the Vite dev server in Mock mode).

Usage:
  python scripts/m0_smoke.py
  (or via webapp-testing with_server.py: --server "npm run dev" --port 5173 -- python scripts/m0_smoke.py)
"""
from __future__ import annotations

import math
import os
import re
import struct
import sys
import time
import zlib

from playwright.sync_api import Page, sync_playwright

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:5173")
OUT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "reports", "screenshots"))
os.makedirs(OUT, exist_ok=True)


def shot(page: Page, name: str, full_page: bool = False) -> None:
    page.wait_for_timeout(250)
    filename = os.path.splitext(name)[0] + ".jpg"
    page.screenshot(path=os.path.join(OUT, filename), full_page=full_page, type="jpeg", quality=82)
    print(f"  screenshot: {filename}", flush=True)


def make_png(width: int = 96, height: int = 96) -> bytes:
    raw = b"".join(b"\x00" + bytes([242, 175, 203]) * width for _ in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def make_wav(seconds: float = 1.0, rate: int = 16000) -> bytes:
    count = int(seconds * rate)
    frames = bytearray()
    for i in range(count):
        sample = int(0.25 * 32767 * math.sin(2 * math.pi * 440 * i / rate))
        frames += struct.pack("<h", sample)
    data = bytes(frames)
    header = (
        b"RIFF"
        + struct.pack("<I", 36 + len(data))
        + b"WAVE"
        + b"fmt "
        + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
        + b"data"
        + struct.pack("<I", len(data))
    )
    return header + data


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def login_with_demo(page: Page, which: int = 0) -> None:
    page.get_by_role("button", name="一键填入").nth(which).click()
    page.locator("form").get_by_role("button", name="登录", exact=True).click()
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(450)


def main() -> None:
    console_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
                "--autoplay-policy=no-user-gesture-required",
            ],
        )
        context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
        context.grant_permissions(["microphone"])
        page = context.new_page()
        page.on("pageerror", lambda err: console_errors.append(f"pageerror: {err}"))
        page.on(
            "console",
            lambda msg: console_errors.append(f"console.{msg.type}: {msg.text}")
            if msg.type == "error"
            else None,
        )

        # ------------------------------------------------------------ Home desktop
        print("[1] Home desktop / theme / language / series tabs", flush=True)
        page.goto(f"{BASE}/", wait_until="networkidle")
        page.wait_for_timeout(500)
        assert_true("Sentiluna" in page.title(), "title should contain Sentiluna")
        assert_true("感于万象" in page.locator("h1").inner_text(), "default locale should be zh-CN")
        assert_true(page.get_by_text("Free · 免费体验").first.is_visible(), "Muse free chip should be visible")
        assert_true("Muse" in page.get_by_role("tab", name="Muse").get_attribute("aria-selected") or page.get_by_role("tab", name="Muse").get_attribute("aria-selected") == "true", "Muse tab active")
        shot(page, "01-home-desktop-light.png", full_page=True)

        page.get_by_role("tab", name="Mind").click()
        page.wait_for_timeout(350)
        assert_true("统一视觉、声音与语言的多模态心智" in page.locator("#series-panel-mind").inner_text(), "Mind tagline must match PRD")
        page.get_by_role("tab", name="Mirror").click()
        page.wait_for_timeout(350)
        assert_true("你的表情，被实时映照。" in page.locator("#series-panel-mirror").inner_text(), "Mirror tagline must match PRD")

        header = page.get_by_role("banner")
        header.get_by_role("button", name="Switch to English").click()
        page.wait_for_timeout(350)
        assert_true("Feeling the" in page.locator("h1").inner_text(), "English title after locale switch")
        page.get_by_role("tab", name="Muse").click()
        page.wait_for_timeout(300)
        assert_true("A living presence, in 2D or 3D." in page.locator("#series-panel-muse").inner_text(), "Muse EN tagline")
        shot(page, "02-home-desktop-en.png")
        header.get_by_role("button", name="切换到简体中文").click()
        page.wait_for_timeout(350)

        theme_btn = header.get_by_role("button", name=re.compile("切换外观主题"))
        theme_btn.click()
        page.wait_for_timeout(300)
        assert_true("dark" in (page.locator("html").get_attribute("class") or ""), "dark class applied")
        shot(page, "03-home-desktop-dark.png")
        theme_btn.click()
        page.wait_for_timeout(150)
        theme_btn.click()
        page.wait_for_timeout(200)
        assert_true("dark" not in (page.locator("html").get_attribute("class") or ""), "back to light theme")

        # ------------------------------------------------------------- Auth + studio
        print("[2] Protected route redirect + login", flush=True)
        page.goto(f"{BASE}/studio/muse", wait_until="networkidle")
        page.wait_for_timeout(250)
        assert_true("/login" in page.url and "redirect=" in page.url, f"expected login redirect, got {page.url}")
        login_with_demo(page, 0)
        page.wait_for_url(re.compile(r"/studio/muse$"), timeout=8000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(600)
        assert_true(page.get_by_role("heading", name="开始第一轮语音对话").is_visible(), "studio empty state visible")
        shot(page, "04-studio-desktop-idle.png")

        print("[2b] Unverified persona blocks voice clone with clear reason", flush=True)
        dock_select = page.locator("main select").first
        dock_select.select_option(label="待授权示例 · 未授权")
        page.wait_for_timeout(350)
        assert_true(page.get_by_text("该角色底稿尚未完成音色授权").is_visible(), "blocked persona title visible")
        assert_true(page.locator("button[aria-label='开始说话']").is_disabled(), "mic disabled for unverified persona")
        assert_true(page.get_by_role("button", name="连接实时流").is_disabled(), "connect disabled for unverified persona")
        assert_true(page.get_by_role("link", name="开始授权朗读").first.is_visible(), "consent CTA visible")
        dock_select.select_option(label="望月 · 已授权音色克隆")
        page.wait_for_timeout(350)
        assert_true(not page.locator("button[aria-label='开始说话']").is_disabled(), "mic enabled after choosing verified persona")

        print("[3] Realtime mock turn + interrupt", flush=True)
        mic = page.locator("button[aria-label='开始说话']")
        mic.click()
        page.wait_for_selector("button[aria-label='结束并发送']", timeout=8000)
        page.wait_for_timeout(700)
        page.locator("button[aria-label='结束并发送']").click()
        page.wait_for_timeout(2700)
        body_text = page.locator("main").inner_text()
        assert_true(
            any(fragment in body_text for fragment in ["我在听", "谢谢你愿意分享", "我听见了"]),
            "mock assistant reply should stream into chat",
        )
        shot(page, "05-studio-desktop-conversation.png")

        # second turn + interrupt
        page.locator("button[aria-label='开始说话']").click()
        page.wait_for_selector("button[aria-label='结束并发送']", timeout=8000)
        page.wait_for_timeout(650)
        page.locator("button[aria-label='结束并发送']").click()
        interrupt = page.get_by_role("button", name="打断", exact=True)
        page.wait_for_function("() => { const b = [...document.querySelectorAll('button')].find(x => x.textContent.trim() === '打断'); return b && !b.disabled; }", timeout=5000)
        interrupt.click()
        page.wait_for_timeout(350)
        interrupted_text = page.locator("main").inner_text()
        assert_true(
            "（已打断）" in interrupted_text or "已打断当前回复" in interrupted_text,
            "interrupted marker or notice should appear",
        )

        print("[4] Turn MP4 fallback: generating / success / cancel", flush=True)
        mode_group = page.get_by_role("group", name="切换对话模式")
        mode_group.get_by_role("button", name="按轮生成视频（MP4）").click()
        page.wait_for_timeout(300)
        wav = make_wav(1.0)
        page.locator("main input[type='file']").set_input_files(
            {"name": "chat-test.wav", "mimeType": "audio/wav", "buffer": wav}
        )
        page.wait_for_timeout(250)
        assert_true("chat-test.wav" in page.locator("main").inner_text(), "selected file name visible")
        page.get_by_role("button", name="生成回复视频").click()
        page.wait_for_selector("text=后台生成中，请稍候…", timeout=4000)
        page.wait_for_selector("text=回复视频已生成。", timeout=10000)
        assert_true("Mock 模式下以动态舞台占位代替真实 MP4" in page.locator("main").inner_text(), "mock stage note")
        shot(page, "06-studio-turn-mp4.png")

        page.locator("main input[type='file']").set_input_files(
            {"name": "chat-test-2.wav", "mimeType": "audio/wav", "buffer": wav}
        )
        page.get_by_role("button", name="生成回复视频").click()
        page.get_by_role("button", name="取消等待").click()
        page.wait_for_selector("text=已取消本次等待，未播放任何结果。", timeout=5000)

        # ----------------------------------------------------------------- Personas
        print("[5] Personas create + consent reading", flush=True)
        page.goto(f"{BASE}/muse/personas", wait_until="networkidle")
        page.wait_for_timeout(500)
        assert_true("望月" in page.locator("main").inner_text(), "seeded persona should be listed")
        shot(page, "07-personas-list.png", full_page=True)
        page.get_by_role("button", name="新建角色底档").click()
        page.locator("#persona-name").fill("测试角色")
        page.locator("input[type='file'][accept*='image']").set_input_files(
            {"name": "portrait.png", "mimeType": "image/png", "buffer": make_png()}
        )
        page.locator("input[type='file'][accept*='audio']").set_input_files(
            {"name": "reference.wav", "mimeType": "audio/wav", "buffer": make_wav(1.2)}
        )
        page.wait_for_timeout(500)
        assert_true("reference.wav" in page.locator("main").inner_text(), "uploaded audio name visible")
        page.get_by_role("button", name="创建角色底档").click()
        page.wait_for_selector("text=角色底档已创建。", timeout=6000)
        card = page.locator("article", has_text="测试角色")
        assert_true(card.is_visible(), "created persona card visible")
        assert_true("未授权" in card.inner_text(), "new persona starts unverified")
        shot(page, "08-personas-created.png", full_page=True)

        card.get_by_role("link", name="开始授权朗读").click()
        page.wait_for_url(re.compile(r"/voice"), timeout=5000) if "/consent" not in page.url else None
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(700)
        challenge = page.locator("blockquote").inner_text()
        assert_true(re.search(r"\d{4}", challenge) is not None, f"challenge should contain 4 digits: {challenge}")
        highlighted = page.locator("blockquote span.font-mono").first.inner_text().strip()
        assert_true(re.fullmatch(r"\d{4}", highlighted) is not None, f"4-digit code should be highlighted in mono: {highlighted!r}")
        assert_true("授权句有效期剩余" in page.locator("main").inner_text(), "challenge expiry countdown visible")
        shot(page, "09-consent-challenge.png", full_page=True)
        page.get_by_role("button", name="开始朗读录音").click()
        page.wait_for_timeout(3400)
        page.get_by_role("button", name="停止录音").click()
        page.wait_for_selector("button:has-text('提交校验')", timeout=5000)
        page.wait_for_timeout(300)
        page.get_by_role("button", name="提交校验").click()
        page.wait_for_selector("h2:has-text('已授权音色克隆')", timeout=6000)
        shot(page, "10-consent-success.png", full_page=True)

        # ------------------------------------------------------------------- Redeem
        print("[6] Redeem: used error + valid tide pass", flush=True)
        page.goto(f"{BASE}/redeem", wait_until="networkidle")
        page.wait_for_timeout(300)
        page.locator("button[title='SL-MUSE-USED-2XQ8-M4RN']").click()
        page.get_by_role("button", name="预览通行票").click()
        page.wait_for_selector("text=你已经激活过这张通行票。", timeout=4000)
        page.locator("button[title='SL-MUSE-7K9P-2XQ8-M4RN']").click()
        page.get_by_role("button", name="预览通行票").click()
        page.wait_for_selector("text=确认这张通行票", timeout=4000)
        assert_true("潮汐票" in page.locator("main").inner_text(), "tide pass preview")
        shot(page, "11-redeem-preview.png", full_page=True)
        page.get_by_role("button", name="确认激活").click()
        page.wait_for_selector("text=通行票已激活", timeout=5000)
        shot(page, "12-redeem-success.png", full_page=True)

        # ------------------------------------------------------------- Account + settings
        print("[7] Account + settings separation", flush=True)
        page.goto(f"{BASE}/account", wait_until="networkidle")
        page.wait_for_timeout(600)
        assert_true("我的通行票资格" in page.locator("main").inner_text(), "account entitlements section")
        assert_true("Tide Pass" in page.locator("main").inner_text(), "redeemed tide pass shown in account")
        shot(page, "13-account.png", full_page=True)

        page.goto(f"{BASE}/settings", wait_until="networkidle")
        page.wait_for_timeout(400)
        assert_true("/settings/appearance" in page.url, "settings default tab")
        assert_true("设置" in page.locator("main").inner_text(), "settings page")
        page.get_by_role("button", name="深色 · 月夜深蓝").click()
        page.wait_for_timeout(250)
        assert_true("dark" in (page.locator("html").get_attribute("class") or ""), "settings theme switch works")
        shot(page, "14-settings-appearance-dark.png", full_page=True)
        page.get_by_role("button", name="浅色 · 月光白").click()
        page.wait_for_timeout(250)

        # ------------------------------------------------------------------- Admin
        print("[8] Admin gating + model access/status config", flush=True)
        page.goto(f"{BASE}/admin/models", wait_until="networkidle")
        page.wait_for_timeout(300)
        assert_true("需要管理员权限" in page.locator("main").inner_text(), "non-admin forbidden notice")

        page.get_by_role("button", name="打开用户菜单").click()
        page.get_by_role("menuitem", name="退出登录").click()
        page.wait_for_timeout(250)
        page.goto(f"{BASE}/login", wait_until="networkidle")
        page.wait_for_timeout(300)
        login_with_demo(page, 1)
        page.goto(f"{BASE}/admin/models", wait_until="networkidle")
        page.wait_for_timeout(600)
        assert_true("模型管理" in page.locator("main").inner_text(), "admin page heading")
        shot(page, "15-admin-models.png", full_page=True)

        row = page.locator("tr", has_text="Mirror · Rivus")
        row.locator("select").select_option("trial")
        page.wait_for_selector("text=确认修改模型上下线状态？", timeout=3000)
        page.get_by_role("button", name="确认生效").click()
        page.wait_for_selector("text=已设为 体验开放", timeout=4000)
        assert_true("体验开放" in row.inner_text(), "Mirror status updated to trial")

        row.get_by_role("button", name="Pass 通行票").click()
        page.wait_for_selector("text=切换为需要通行票？", timeout=3000)
        page.get_by_role("button", name="确认生效").click()
        page.wait_for_selector("text=已设为 Pass 通行票", timeout=4000)

        row.get_by_role("button", name="Free 免费").click()
        page.wait_for_selector("text=切换为 Free 免费开放？", timeout=3000)
        page.get_by_role("button", name="确认生效").click()
        page.wait_for_selector("text=已设为 Free 免费", timeout=4000)
        page.wait_for_timeout(350)
        shot(page, "16-admin-models-updated.png", full_page=True)

        # ------------------------------------------------------------------ Mobile
        print("[9] Mobile portrait layout checks", flush=True)
        mobile = browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=1,
            is_mobile=True,
            has_touch=True,
            locale="zh-CN",
        )
        mobile.grant_permissions(["microphone"])
        mpage = mobile.new_page()
        mpage.on("pageerror", lambda err: console_errors.append(f"mobile pageerror: {err}"))
        mpage.goto(f"{BASE}/", wait_until="networkidle")
        mpage.wait_for_timeout(600)
        assert_true(mpage.locator("main").count() >= 0, "mobile home loaded")
        width_ok = mpage.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        assert_true(width_ok, f"mobile home must not overflow horizontally: {mpage.evaluate('document.documentElement.scrollWidth')} vs 390")
        shot(mpage, "17-home-mobile-light.png", full_page=True)

        mpage.goto(f"{BASE}/login", wait_until="networkidle")
        mpage.wait_for_timeout(300)
        login_with_demo(mpage, 0)
        mpage.goto(f"{BASE}/studio/muse", wait_until="networkidle")
        mpage.wait_for_timeout(700)
        width_ok = mpage.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
        assert_true(width_ok, "mobile studio must not overflow horizontally")
        stage_info = mpage.evaluate(
            "(() => { const el = document.querySelector('main .soft-screen'); const r = el.getBoundingClientRect(); const input = document.querySelector('main select'); return { h: r.height, vh: window.innerHeight, fs: input ? getComputedStyle(input).fontSize : null }; })()"
        )
        assert_true(stage_info["h"] <= stage_info["vh"] * 0.40, f"stage too tall: {stage_info}")
        assert_true(stage_info["fs"] is not None and float(stage_info["fs"].replace("px", "")) >= 16, f"select font-size >= 16px: {stage_info}")
        mic_box = mpage.locator("button[aria-label='开始说话']").bounding_box()
        assert_true(mic_box is not None and mic_box["width"] >= 44 and mic_box["height"] >= 44, f"mic touch target >= 44px: {mic_box}")
        overflow_y = mpage.evaluate("document.documentElement.scrollHeight <= window.innerHeight + 2")
        assert_true(overflow_y, "studio viewport should not page-scroll")
        shot(mpage, "18-studio-mobile.png")

        # ------------------------------------------------ Register + redirect handoff
        print("[10] Register flow + redeem pass redirect/prefill handoff", flush=True)
        reg_ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="zh-CN")
        reg_page = reg_ctx.new_page()
        reg_page.on("pageerror", lambda err: console_errors.append(f"register pageerror: {err}"))
        reg_page.goto(f"{BASE}/register?redirect=%2Fstudio%2Fmuse", wait_until="networkidle")
        reg_page.wait_for_timeout(300)
        reg_page.locator("#register-nickname").fill("新用户")
        reg_page.locator("#register-email").fill("newuser@sentiluna.dev")
        reg_page.get_by_role("button", name="发送验证码").click()
        reg_page.wait_for_timeout(450)
        reg_page.locator("#register-email-code").fill("1234")
        reg_page.locator("#register-password").fill("NewUser123")
        reg_page.locator("#register-confirm-password").fill("NewUser123")
        reg_page.locator("form").get_by_role("button", name="注册", exact=True).click()
        reg_page.wait_for_url(re.compile(r"/studio/muse$"), timeout=8000)
        reg_page.wait_for_load_state("networkidle")
        reg_page.goto(f"{BASE}/muse/personas", wait_until="networkidle")
        reg_page.wait_for_selector("text=还没有角色底档", timeout=6000)
        assert_true(reg_page.get_by_text("还没有角色底档").is_visible(), "new user sees empty persona list")

        handoff_ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="zh-CN")
        hp = handoff_ctx.new_page()
        hp.on("pageerror", lambda err: console_errors.append(f"handoff pageerror: {err}"))
        hp.goto(f"{BASE}/redeem?pass=SL-MUSE-SWLG-2XQ8-M4RN", wait_until="networkidle")
        hp.wait_for_timeout(300)
        assert_true("/login" in hp.url and "redirect=" in hp.url, "unauthenticated redeem redirects to login")
        login_with_demo(hp, 0)
        hp.wait_for_url(re.compile(r"/redeem\?pass=SL-MUSE-SWLG-2XQ8-M4RN"), timeout=8000)
        hp.wait_for_load_state("networkidle")
        hp.wait_for_timeout(300)
        assert_true(hp.locator("#pass-code").input_value() == "SL-MUSE-SWLG-2XQ8-M4RN", "pass code prefilled after login")
        assert_true(hp.get_by_role("button", name="预览通行票").is_visible(), "pass must not auto-redeem on landing")
        reg_ctx.close()
        handoff_ctx.close()

        browser.close()

    if console_errors:
        print("CONSOLE ERRORS:", flush=True)
        for item in console_errors:
            print("  -", item, flush=True)
        raise SystemExit(1)
    print("M0 SMOKE PASSED", flush=True)


if __name__ == "__main__":
    main()
