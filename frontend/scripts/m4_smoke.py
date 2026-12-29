"""M4 UX/completeness smoke test (Mock mode via `npm run dev:mock`, 127.0.0.1:5173).

Covers: all five series public with Free/live pastel emboss badges, hero soft Muse tag, AI-tone copy cleanup,
non-commercial footer, no red/green semantic classes, series subscribe, Studio download note + AI badge,
redeem modal + no "码" copy, account summary layout, settings theme persistence + logout,
admin models download toggle, admin pass generation validation + one-time plaintext + CSV download + list,
non-admin /admin/passes gate, mobile 390x844 checks.
"""
from __future__ import annotations

import os
import re
import sys

from playwright.sync_api import Page, sync_playwright

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:5173")
OUT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "reports", "screenshots"))
os.makedirs(OUT, exist_ok=True)

FORBIDDEN_CLASS_RE = re.compile(
    r"\b(chip-(?:green|red|amber|rose|lavender)|(?:text|bg|border)-(?:red|green|emerald|lime|amber|yellow|rose)-\d{2,3})\b"
)


def shot(page: Page, name: str, full_page: bool = False) -> None:
    page.wait_for_timeout(250)
    page.screenshot(path=os.path.join(OUT, name), full_page=full_page, type="jpeg", quality=82)
    print(f"  screenshot: {name}", flush=True)


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def assert_no_semantic_classes(page: Page, label: str) -> None:
    html = page.evaluate("document.body.innerHTML")
    found = sorted(set(FORBIDDEN_CLASS_RE.findall(html)))
    check(not found, f"[{label}] forbidden semantic color classes found: {found}")


def login_demo(page: Page, which: int = 0, redirect: str | None = None) -> None:
    target = f"{BASE}/login?redirect={redirect}" if redirect else f"{BASE}/login"
    page.goto(target, wait_until="networkidle")
    page.wait_for_timeout(250)
    page.get_by_role("button", name="一键填入").nth(which).click()
    page.locator("form").get_by_role("button", name="登录", exact=True).click()
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)


def main() -> None:
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
        page = context.new_page()
        page.on("pageerror", lambda err: errors.append(f"pageerror: {err}"))
        page.on("console", lambda msg: errors.append(f"console.{msg.type}: {msg.text}") if msg.type == "error" else None)

        # 1. Account (mock summary v0.2) + monochrome
        print("[1] Account summary layout + footer non-commercial + monochrome classes", flush=True)
        login_demo(page, 0, "%2Faccount")
        page.wait_for_selector("text=我的通行票资格", timeout=8000)
        page.wait_for_timeout(450)
        account_text = page.locator("main").inner_text()
        check("模型可用状态" in account_text, "account shows model reachability")
        check("统计日期" in account_text, "account shows usage_today")
        check("码" not in account_text, "account pass copy must not contain 码")
        check("非商业科研预览" in page.locator("footer").inner_text(), "footer shows non-commercial notice")
        assert_no_semantic_classes(page, "account")
        shot(page, "m4-01-account.jpg", full_page=True)

        # 2. Home: all five series public with Free/live status, no coming soon, soft hero tag
        print("[2] Home: five series public, Free + live badges, soft Muse hero tag", flush=True)
        page.goto(f"{BASE}/", wait_until="networkidle")
        page.wait_for_selector("#series-panel-muse", timeout=8000)
        page.wait_for_timeout(400)
        for series in ["Mirror", "Muse", "Mind", "Sense", "World"]:
            page.get_by_role("tab", name=series).click()
            page.wait_for_timeout(300)
            panel = page.locator(f"#series-panel-{series.lower()}")
            panel_text = panel.inner_text()
            check("Free · 免费体验" in panel_text, f"{series} panel should show Free access")
            check("已上线" in panel_text and "体验开放" in panel_text, f"{series} panel should show live/trial status: {panel_text[:120]}")
            check("即将推出" not in panel_text and "Coming soon" not in panel_text, f"{series} must not show coming soon")
            try_link = panel.get_by_role("link", name="立即体验").first
            check(try_link.is_visible(), f"{series} has Try now CTA")
            href = try_link.get_attribute("href") or ""
            check(href == f"/studio/{series.lower()}", f"{series} Try now should go to its own series studio, got {href}")
        page.get_by_role("tab", name="Muse").click()
        page.wait_for_timeout(250)
        hero_tag = page.locator(".chip-muse").first
        check(hero_tag.is_visible(), "hero Muse tag visible")
        tag_style = hero_tag.evaluate(
            "el => { const s = getComputedStyle(el); return { color: s.color, bg: s.backgroundColor, bgImage: s.backgroundImage, cls: el.className }; }"
        )
        check("chip-rose" not in tag_style["cls"], "hero Muse tag must not use chip-rose")
        check(tag_style["color"] != "rgb(154, 61, 98)", f"hero Muse tag color must not be deep rose: {tag_style['color']}")
        check(tag_style["bg"] != "rgba(0, 0, 0, 0)" or tag_style.get("bgImage", "none") != "none", "hero Muse tag should have a soft background")
        page.wait_for_timeout(250)
        check("不是文字接龙" not in page.locator("main").inner_text(), "AI-tone phrase removed (zh)")
        check("CUG刘袁缘课题组" in page.locator("footer").inner_text(), "footer carries exact zh attribution CUG刘袁缘课题组")
        assert_no_semantic_classes(page, "home")
        shot(page, "m4-02-home-all-series.jpg", full_page=True)

        # English copy check
        header = page.get_by_role("banner")
        header.get_by_role("button", name="Switch to English").click()
        page.wait_for_timeout(350)
        check("Voice straight through, expression follows" in page.locator("main").inner_text(), "AI-tone phrase fixed (en)")
        check("Not a text relay" not in page.locator("main").inner_text(), "old EN AI-tone phrase removed")
        check("Free · Open access" in page.locator("main").inner_text(), "EN Free badge present for all series")
        check("CUG Liu Yuanyuan Research Group" in page.locator("footer").inner_text(), "footer carries EN attribution")
        header.get_by_role("button", name="切换到简体中文").click()
        page.wait_for_timeout(350)

        # 3. Series detail: public model card + subscribe form (always available)
        print("[3] Series detail Mind: live model + subscribe form", flush=True)
        page.goto(f"{BASE}/models/mind", wait_until="networkidle")
        page.wait_for_selector("text=Mind · Rivus", timeout=8000)
        detail_text = page.locator("main").inner_text()
        check("Free · 免费体验" in detail_text, "Mind detail shows Free")
        check("已上线" in detail_text, "Mind detail shows live status")
        check("即将推出" not in detail_text and "准备中" not in detail_text, "Mind detail has no coming-soon copy")
        check("码" not in detail_text, "series detail has no 码 copy")
        page.locator("#series-subscribe-email").fill(f"m4sub{int(__import__('time').time())}@example.com")
        page.get_by_role("button", name="订阅上线通知").click()
        page.wait_for_selector("text=已订阅，上线时我们会通知你。", timeout=5000)
        assert_no_semantic_classes(page, "series")
        shot(page, "m4-03-series-mind.jpg", full_page=True)

        # 4. Studio download note + AI badge + non-commercial
        print("[4] Studio: AI badge, non-commercial, download disabled note", flush=True)
        page.goto(f"{BASE}/studio/muse", wait_until="networkidle")
        page.wait_for_timeout(700)
        studio_text = page.locator("body").inner_text()
        check("AI 生成" in studio_text, "studio has AI-generated badge")
        check("非商业科研预览" in studio_text, "studio keeps non-commercial chip")
        # Fine print (capabilities / download note) is folded into the single '?' help tip.
        studio_help = page.get_by_role("button", name="工作台说明")
        check(studio_help.count() >= 1, "studio exposes the workbench '?' help trigger")
        studio_help.first.click()
        page.wait_for_selector('[role="tooltip"]', timeout=3000)
        tip_text = page.locator('[role="tooltip"]').inner_text()
        check("非商业科研预览" in tip_text and "暂不支持下载" in tip_text, f"studio help tip carries fine print: {tip_text[:160]}")
        page.keyboard.press("Escape")
        page.wait_for_timeout(150)
        check("nonCommercialFull" not in studio_text and "暂不支持下载" not in studio_text, "fine print removed from studio page body")
        assert_no_semantic_classes(page, "studio")
        shot(page, "m4-04-studio-download-note.jpg")

        # 5. Redeem modal flow + no "码" copy
        print("[5] Redeem confirm modal + pass copy rules", flush=True)
        page.goto(f"{BASE}/redeem", wait_until="networkidle")
        page.wait_for_timeout(400)
        check("码" not in page.locator("main").inner_text(), "redeem page must not contain 码")
        page.locator("button[title='SL-MUSE-7K9P-2XQ8-M4RN']").click()
        page.get_by_role("button", name="预览通行票").click()
        page.wait_for_selector("text=确认这张通行票", timeout=5000)
        check(page.get_by_role("dialog").is_visible(), "confirm preview is a modal dialog")
        check("Muse · Rivus" in page.get_by_role("dialog").inner_text(), "preview shows applicable model names")
        check("码" not in page.locator("body").inner_text(), "redeem modal body has no 码 copy")
        assert_no_semantic_classes(page, "redeem-modal")
        shot(page, "m4-05-redeem-modal.jpg")
        page.get_by_role("button", name="确认激活").click()
        page.wait_for_selector("text=通行票已激活", timeout=5000)
        check("码" not in page.locator("main").inner_text(), "redeem success has no 码 copy")
        assert_no_semantic_classes(page, "redeem-success")

        # 6. Settings persistence + logout
        print("[6] Settings theme persistence + logout", flush=True)
        page.goto(f"{BASE}/settings", wait_until="networkidle")
        page.wait_for_timeout(350)
        page.get_by_role("button", name="深色 · 月夜深蓝").click()
        page.wait_for_timeout(250)
        check("dark" in (page.locator("html").get_attribute("class") or ""), "dark theme applied")
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(350)
        check("dark" in (page.locator("html").get_attribute("class") or ""), "theme persists after reload")
        page.get_by_role("button", name="浅色 · 月光白").click()
        page.wait_for_timeout(250)
        check("dark" not in (page.locator("html").get_attribute("class") or ""), "light theme restored")
        page.get_by_role("button", name="退出登录").click()
        page.wait_for_timeout(450)
        check(page.url.rstrip("/") == BASE, f"logout navigates home, got {page.url}")
        check(page.evaluate("localStorage.getItem('sentiluna.auth.v1') === null"), "logout clears stored session")

        # 7. Admin models: download toggle + audit notice
        print("[7] Admin models: is_download_allowed toggle + refresh notice", flush=True)
        login_demo(page, 1, "%2Fadmin%2Fmodels")
        page.wait_for_url(re.compile(r"/admin/models$"), timeout=8000)
        page.wait_for_selector("text=模型管理", timeout=8000)
        page.wait_for_timeout(500)
        check(page.get_by_role("link", name="通行票管理").is_visible(), "admin nav has Passes tab")
        assert_no_semantic_classes(page, "admin-models")
        shot(page, "m4-06-admin-models.jpg", full_page=True)
        mirror_row = page.locator("tr", has_text="Mirror · Rivus")
        mirror_row.get_by_role("switch").last.click()
        page.wait_for_selector("text=下载权限已更新。", timeout=5000)
        page.wait_for_timeout(350)
        check("允许下载" in mirror_row.inner_text(), "Mirror download permission updated")
        shot(page, "m4-07-admin-models-download.jpg", full_page=True)

        # 8. Admin passes: validation, generation, one-time plaintext, CSV, list (masked only)
        print("[8] Admin passes: generate tide/swell, validation, CSV, masked list", flush=True)
        page.get_by_role("link", name="通行票管理").click()
        page.wait_for_url(re.compile(r"/admin/passes$"), timeout=5000)
        page.wait_for_selector("text=通行票列表", timeout=8000)
        page.wait_for_timeout(500)
        check("SL-MUSE-****-****-M4RN" in page.locator("main").inner_text(), "seeded masked pass visible")
        check("码" not in page.locator("main").inner_text(), "admin passes copy has no 码")
        assert_no_semantic_classes(page, "admin-passes")
        shot(page, "m4-08-admin-passes.jpg", full_page=True)
        rows_before = page.locator("table tbody tr").count()

        page.get_by_role("button", name="生成潮汐票（限时免费畅行）").click()
        page.wait_for_selector("h2:has-text('生成潮汐票批次')", timeout=4000)
        page.get_by_role("button", name="生成通行票").click()
        page.wait_for_selector("text=请填写批次名称。", timeout=3000)
        page.locator("#pass-batch-name").fill("M4 自动测试批次")
        page.locator("#pass-duration").fill("")
        page.get_by_role("button", name="生成通行票").click()
        page.wait_for_selector("text=请填写 1–8760 之间的有效时长。", timeout=3000)
        page.locator("#pass-duration").fill("240")
        page.locator("#pass-quantity").fill("2")
        page.get_by_role("button", name="生成通行票").click()
        page.wait_for_selector("h2:has-text('批次已生成')", timeout=6000)
        page.wait_for_timeout(400)
        dialog = page.get_by_role("dialog")
        dialog_text = dialog.inner_text()
        check("共生成 2 张" in dialog_text, "generation result shows count")
        plain_values = re.findall(r"SL-MUSE-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}", dialog_text)
        plains = sorted(set(v for v in plain_values if not v.startswith("SL-MUSE-****")))
        check(len(plains) >= 2, f"one-time plaintext values shown: {plain_values}")
        check("invite_url" not in dialog_text or "/redeem?pass=" in dialog_text, "invite link shown")
        check("/redeem?pass=SL-MUSE-" in dialog_text, "invite URL appears in result")
        assert_no_semantic_classes(page, "admin-passes-result")
        shot(page, "m4-09-admin-passes-generated.jpg")

        with page.expect_download(timeout=5000) as download_info:
            page.get_by_role("button", name="下载 CSV").click()
        download = download_info.value
        csv_path = download.path()
        check(csv_path is not None, "CSV download produced a file")
        csv_content = open(csv_path, "r", encoding="utf-8-sig").read()
        check(csv_content.startswith("pass_plain,masked_pass,invite_url,status,ticket_type"), "CSV header")
        for plain in plains:
            check(plain in csv_content, f"CSV contains plaintext {plain}")
        check("M4 自动测试批次" in csv_content, "CSV contains batch name")

        page.get_by_role("button", name="完成").click()
        page.wait_for_selector("h2:has-text('批次已生成')", state="detached", timeout=4000)
        page.wait_for_timeout(600)
        page.wait_for_selector("text=M4 自动测试批次", timeout=5000)
        rows_after = page.locator("table tbody tr").count()
        check(rows_after >= rows_before + 2, f"list refreshed with generated passes ({rows_before} -> {rows_after})")
        list_text = page.locator("main").inner_text()
        for plain in plains:
            check(plain not in list_text, "list must only contain masked pass, never plaintext")
        check("SL-MUSE-****" in list_text, "masked pass visible in list")

        # swell batch (defaults) + filter
        page.get_by_role("button", name="生成涌浪票（标准限期限量）").click()
        page.wait_for_selector("h2:has-text('生成涌浪票批次')", timeout=4000)
        page.locator("#pass-batch-name").fill("M4 自动涌浪批次")
        page.locator("#pass-quantity").fill("1")
        page.get_by_role("button", name="生成通行票").click()
        page.wait_for_selector("h2:has-text('批次已生成')", timeout=6000)
        page.get_by_role("button", name="完成").click()
        page.wait_for_timeout(700)
        page.wait_for_selector("text=M4 自动涌浪批次", timeout=5000)
        check("码" not in page.locator("main").inner_text(), "admin passes list copy has no 码")
        page.get_by_label("票种筛选").select_option("tide_pass")
        page.wait_for_timeout(300)
        table_text = page.locator("table").inner_text()
        check("潮汐票" in table_text and "涌浪票" not in table_text, "ticket type filter works")

        # 9. Non-admin gate on /admin/passes
        gate_ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="zh-CN")
        gp = gate_ctx.new_page()
        gp.on("pageerror", lambda err: errors.append(f"gate pageerror: {err}"))
        login_demo(gp, 0)
        gp.goto(f"{BASE}/admin/passes", wait_until="networkidle")
        gp.wait_for_timeout(350)
        check("需要管理员权限" in gp.locator("main").inner_text(), "non-admin blocked on /admin/passes")
        gate_ctx.close()

        # 10. Mobile: admin passes modal font-size/touch, home hero chip/no overflow
        print("[10] Mobile 390x844 admin passes modal + home checks", flush=True)
        mobile = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="zh-CN")
        mp = mobile.new_page()
        mp.on("pageerror", lambda err: errors.append(f"mobile pageerror: {err}"))
        mp.on("console", lambda msg: errors.append(f"mobile console.{msg.type}: {msg.text}") if msg.type == "error" else None)
        login_demo(mp, 1, "%2Fadmin%2Fpasses")
        mp.wait_for_url(re.compile(r"/admin/passes$"), timeout=8000)
        mp.wait_for_selector("text=通行票列表", timeout=8000)
        mp.wait_for_timeout(500)
        check(mp.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "mobile admin passes no horizontal overflow")
        assert_no_semantic_classes(mp, "mobile-admin-passes")
        shot(mp, "m4-10-admin-passes-mobile.jpg", full_page=True)
        mp.get_by_role("button", name="生成潮汐票（限时免费畅行）").click()
        mp.wait_for_selector("h2:has-text('生成潮汐票批次')", timeout=4000)
        font_size = mp.locator("#pass-batch-name").evaluate("el => getComputedStyle(el).fontSize")
        check(float(font_size.replace("px", "")) >= 16, f"mobile pass modal input font-size >= 16px: {font_size}")
        dialog_box = mp.get_by_role("dialog").bounding_box()
        check(dialog_box is not None and dialog_box["width"] <= 390, "mobile modal fits viewport width")
        gen_box = mp.get_by_role("button", name="生成通行票").bounding_box()
        check(gen_box is not None and gen_box["height"] >= 44, "mobile modal action >= 44px")
        shot(mp, "m4-11-admin-passes-mobile-modal.jpg")
        mp.get_by_role("button", name="取消").click()
        mp.goto(f"{BASE}/", wait_until="networkidle")
        mp.wait_for_selector(".chip-muse", timeout=8000)
        check(mp.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "mobile home no horizontal overflow")
        assert_no_semantic_classes(mp, "mobile-home")
        shot(mp, "m4-12-home-mobile.jpg", full_page=True)
        mobile.close()

        context.close()
        browser.close()

    real_errors = [e for e in errors if "status of 401" not in e and "Failed to load resource" not in e]
    if errors:
        print("CONSOLE:", flush=True)
        for item in errors:
            print("  -", item, flush=True)
    if real_errors:
        raise SystemExit(1)
    print("M4 SMOKE PASSED", flush=True)


if __name__ == "__main__":
    main()
