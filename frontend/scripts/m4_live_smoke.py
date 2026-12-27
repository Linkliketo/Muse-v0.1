"""M4 live smoke test: real FastAPI backend (8000) + Vite frontend (5173, VITE_USE_MOCK=false).

Covers M4 v0.2.0 end-to-end against real services:
- public portal: all 5 series released/free with monochrome badges, no coming-soon copy; /muse still login-gated
- public series subscribe POST /series/{slug}/subscribe
- UI registration -> GET /account/summary (models + usage_today)
- (bootstrap admin from root .env, never printed) admin login -> PATCH /admin/models/{id} download toggle (restored)
- POST /admin/passes (tide) -> one-time plaintext + masked list
- UI redeem: POST /passes/preview -> modal -> POST /passes/redeem (Idempotency-Key) -> account shows entitlement
- API idempotent replay returns is_replayed=true; second redeem with a new key returns PASS_ALREADY_REDEEMED
- non-admin blocked on /admin/passes

Usage: python scripts/m4_live_smoke.py
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.request
import uuid
from pathlib import Path

import requests
from playwright.sync_api import Page, sync_playwright

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:5173")
BACKEND = os.environ.get("BACKEND_URL", "http://127.0.0.1:8000")
API = f"{BACKEND}/api/v1"
OUT = Path(__file__).resolve().parent.parent / "reports" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
RUN_ID = str(int(time.time()))
FORBIDDEN_CLASS_RE = re.compile(
    r"\b(chip-(?:green|red|amber|rose|lavender)|(?:text|bg|border)-(?:red|green|emerald|lime|amber|yellow|rose)-\d{2,3})\b"
)


def shot(page: Page, name: str, full_page: bool = False) -> None:
    page.wait_for_timeout(250)
    page.screenshot(path=str(OUT / name), full_page=full_page, type="jpeg", quality=82)
    print(f"  screenshot: {name}", flush=True)


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def assert_no_semantic_classes(page: Page, label: str) -> None:
    found = sorted(set(FORBIDDEN_CLASS_RE.findall(page.evaluate("document.body.innerHTML"))))
    check(not found, f"[{label}] forbidden semantic color classes: {found}")


def read_root_env() -> dict[str, str]:
    env: dict[str, str] = {}
    env_path = Path(__file__).resolve().parents[2] / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                key, value = line.strip().split("=", 1)
                env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def main() -> None:
    with urllib.request.urlopen(f"{API}/health", timeout=10) as response:
        health = json.loads(response.read().decode("utf-8"))
    print("backend health:", health.get("data", {}).get("status"), flush=True)
    check(health.get("data", {}).get("status") == "ok", "backend health must be ok")

    root_env = read_root_env()
    admin_email = os.environ.get("M4_ADMIN_EMAIL") or root_env.get("BOOTSTRAP_ADMIN_EMAIL", "")
    admin_password = os.environ.get("M4_ADMIN_PASSWORD") or root_env.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    check("@" in admin_email and bool(admin_password), "admin credentials missing (set M4_ADMIN_EMAIL/M4_ADMIN_PASSWORD or root .env)")

    errors: list[str] = []
    ts = str(int(time.time()))
    user_email = f"m4live{ts}@example.com"
    user_password = "FrontTest123"
    batch_name = f"M4 联调潮汐 {ts}"

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # 1. Anonymous public portal + subscribe + /muse gate
        print("[1] Public portal (5 series released/free) + subscribe + /muse login gate", flush=True)
        anon = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
        ap = anon.new_page()
        ap.on("pageerror", lambda err: errors.append(f"anon pageerror: {err}"))
        ap.on("console", lambda msg: errors.append(f"anon console.{msg.type}: {msg.text}") if msg.type == "error" else None)
        ap.goto(f"{BASE}/", wait_until="networkidle")
        ap.wait_for_selector("#series-panel-muse", timeout=10000)
        ap.wait_for_timeout(500)
        for series in ["Mirror", "Muse", "Mind", "Sense", "World"]:
            ap.get_by_role("tab", name=series).click()
            ap.wait_for_timeout(300)
            panel = ap.locator(f"#series-panel-{series.lower()}")
            text = panel.inner_text()
            check("Free · 免费体验" in text, f"{series}: Free badge missing on live portal")
            check("已上线" in text, f"{series}: live status missing on live portal")
            check("即将推出" not in text, f"{series}: coming soon placeholder must not appear")
            check(panel.get_by_role("link", name="立即体验").first.is_visible(), f"{series}: Try now CTA missing")
        ap.get_by_role("tab", name="Muse").click()
        ap.wait_for_timeout(250)
        hero_tag = ap.locator(".chip-muse").first
        tag_style = hero_tag.evaluate("el => { const s = getComputedStyle(el); return { cls: el.className, color: s.color, bg: s.backgroundColor, bgImage: s.backgroundImage }; }")
        check("chip-rose" not in tag_style["cls"] and tag_style["color"] != "rgb(154, 61, 98)" and (tag_style["bg"] != "rgba(0, 0, 0, 0)" or tag_style.get("bgImage", "none") != "none"), "hero Muse tag soft/monochrome")
        assert_no_semantic_classes(ap, "live-home")
        shot(ap, "m4-live-01-home.jpg", full_page=True)

        ap.goto(f"{BASE}/models/world", wait_until="networkidle")
        ap.wait_for_selector("text=World · Rivus", timeout=10000)
        detail_text = ap.locator("main").inner_text()
        check("Free · 免费体验" in detail_text and "已上线" in detail_text, "World detail live/free")
        check("即将推出" not in detail_text and "准备中" not in detail_text, "World detail no coming soon")
        sub_email = f"m4sub{ts}@example.com"
        ap.locator("#series-subscribe-email").fill(sub_email)
        with ap.expect_response(lambda r: "/api/v1/series/world/subscribe" in r.url and r.request.method == "POST") as sub_info:
            ap.get_by_role("button", name="订阅上线通知").click()
        sub_resp = sub_info.value
        print("  POST /series/world/subscribe ->", sub_resp.status, flush=True)
        check(sub_resp.status == 200, f"subscribe should return 200, got {sub_resp.status}")
        ap.wait_for_selector("text=已订阅，上线时我们会通知你。", timeout=5000)
        shot(ap, "m4-live-02-series-world.jpg", full_page=True)

        ap.goto(f"{BASE}/muse", wait_until="networkidle")
        ap.wait_for_timeout(300)
        check("/login" in ap.url and "redirect=" in ap.url, "live /muse still redirects unauthenticated users to login")
        anon.close()

        # 2. Register user -> account summary live
        print("[2] Register user -> GET /account/summary (models + usage_today)", flush=True)
        user_ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
        up = user_ctx.new_page()
        up.on("pageerror", lambda err: errors.append(f"user pageerror: {err}"))
        up.on("console", lambda msg: errors.append(f"user console.{msg.type}: {msg.text}") if msg.type == "error" else None)
        up.goto(f"{BASE}/register?redirect=%2Faccount", wait_until="networkidle")
        up.wait_for_timeout(300)
        up.locator("#register-nickname").fill("M4联调用户")
        up.locator("#register-email").fill(user_email)
        up.locator("#register-password").fill(user_password)
        up.locator("#register-confirm-password").fill(user_password)
        with up.expect_response(lambda r: r.url.endswith("/api/v1/auth/register") and r.request.method == "POST") as reg_info:
            up.locator("form").get_by_role("button", name="注册", exact=True).click()
        reg_resp = reg_info.value
        print("  POST /auth/register ->", reg_resp.status, flush=True)
        check(reg_resp.status == 201, f"register expected 201, got {reg_resp.status}")
        up.wait_for_url(re.compile(r"/account$"), timeout=10000)
        with up.expect_response(lambda r: "/api/v1/account/summary" in r.url and r.request.method == "GET") as acc_info:
            up.reload(wait_until="networkidle")
        acc_resp = acc_info.value
        print("  GET /account/summary ->", acc_resp.status, flush=True)
        check(acc_resp.status == 200, f"account summary expected 200, got {acc_resp.status}")
        up.wait_for_selector("text=模型可用状态", timeout=8000)
        up.wait_for_timeout(400)
        acc_text = up.locator("main").inner_text()
        check("统计日期" in acc_text and "我的通行票资格" in acc_text, "account summary sections visible")
        for name in ["Mirror · Rivus", "Muse · Rivus", "Mind · Rivus", "Sense · Rivus", "World · Rivus"]:
            check(name in acc_text, f"account summary model reachability includes {name}")
        check("码" not in acc_text, "account pass copy has no 码")
        assert_no_semantic_classes(up, "live-account")
        shot(up, "m4-live-03-account-new-user.jpg", full_page=True)

        # non-admin gate on /admin/passes
        up.goto(f"{BASE}/admin/passes", wait_until="networkidle")
        up.wait_for_timeout(350)
        check("需要管理员权限" in up.locator("main").inner_text(), "non-admin blocked on live /admin/passes")

        # 3. Admin: login, model PATCH toggle, pass batch creation
        print("[3] Admin login -> PATCH /admin/models download toggle (restored) -> POST /admin/passes", flush=True)
        admin_ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
        ad = admin_ctx.new_page()
        ad.on("pageerror", lambda err: errors.append(f"admin pageerror: {err}"))
        ad.on("console", lambda msg: errors.append(f"admin console.{msg.type}: {msg.text}") if msg.type == "error" else None)
        ad.goto(f"{BASE}/login?redirect=%2Fadmin%2Fmodels", wait_until="networkidle")
        ad.wait_for_timeout(300)
        ad.locator("#login-email").fill(admin_email)
        ad.locator("#login-password").fill(admin_password)
        with ad.expect_response(lambda r: r.url.endswith("/api/v1/auth/login") and r.request.method == "POST") as admin_login_info:
            ad.locator("form").get_by_role("button", name="登录", exact=True).click()
        admin_login_resp = admin_login_info.value
        print("  POST /auth/login (admin) ->", admin_login_resp.status, flush=True)
        check(admin_login_resp.status == 200, "admin login failed")
        ad.wait_for_url(re.compile(r"/admin/models$"), timeout=10000)
        ad.wait_for_selector("text=模型管理", timeout=10000)
        ad.wait_for_timeout(600)
        assert_no_semantic_classes(ad, "live-admin-models")
        shot(ad, "m4-live-04-admin-models.jpg", full_page=True)

        mirror_row = ad.locator("tr", has_text="Mirror · Rivus")
        download_switch = mirror_row.get_by_role("switch").last
        with ad.expect_response(lambda r: "/api/v1/admin/models/" in r.url and r.request.method == "PATCH") as patch1_info:
            download_switch.click()
        patch1 = patch1_info.value
        print("  PATCH /admin/models/{id} (download=true) ->", patch1.status, flush=True)
        check(patch1.status == 200, f"admin model patch expected 200, got {patch1.status}")
        ad.wait_for_selector("text=下载权限已更新。", timeout=5000)
        ad.wait_for_timeout(500)
        check("允许下载" in mirror_row.inner_text(), "Mirror download toggle ON reflected after refresh")
        # restore
        mirror_row.get_by_role("switch").last.click()
        ad.wait_for_timeout(900)
        check("禁止下载" in mirror_row.inner_text(), "Mirror download toggle restored to OFF")
        shot(ad, "m4-live-05-admin-models-toggled.jpg", full_page=True)

        ad.get_by_role("link", name="通行票管理").click()
        ad.wait_for_url(re.compile(r"/admin/passes$"), timeout=6000)
        ad.wait_for_selector("text=通行票列表", timeout=10000)
        ad.wait_for_timeout(600)
        check("码" not in ad.locator("main").inner_text(), "live admin passes copy has no 码")
        assert_no_semantic_classes(ad, "live-admin-passes")
        shot(ad, "m4-live-06-admin-passes.jpg", full_page=True)

        ad.get_by_role("button", name="生成潮汐票（限时免费畅行）").click()
        ad.wait_for_selector("h2:has-text('生成潮汐票批次')", timeout=5000)
        ad.locator("#pass-batch-name").fill(batch_name)
        ad.locator("#pass-quantity").fill("1")
        ad.locator("#pass-duration").fill("168")
        with ad.expect_response(lambda r: r.url.endswith("/api/v1/admin/passes") and r.request.method == "POST") as create_info:
            ad.get_by_role("button", name="生成通行票").click()
        create_resp = create_info.value
        create_text = create_resp.text()
        print("  POST /admin/passes ->", create_resp.status, "body bytes:", len(create_text), flush=True)
        check(create_resp.status == 201, f"admin passes create expected 201, got {create_resp.status}: {create_text[:200]}")
        create_body = json.loads(create_text)
        plain_from_api = create_body.get("data", {}).get("passes", [{}])[0].get("pass_plain", "")
        ad.wait_for_selector("h2:has-text('批次已生成')", timeout=8000)
        ad.wait_for_timeout(400)
        dialog = ad.get_by_role("dialog")
        dialog_text = dialog.inner_text()
        plains = sorted(set(v for v in re.findall(r"SL-MUSE-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}", dialog_text)))
        check(len(plains) == 1 and plains[0] == plain_from_api, "one-time plaintext in modal must match API response")
        plain = plains[0]
        tide_created = create_body.get("data", {}).get("passes", [])[0]
        check(tide_created.get("status") == "unused", f"new live pass status must be unused: {tide_created.get('status')}")
        tide_masked = tide_created.get("masked_pass", "")
        check("/redeem?pass=SL-MUSE-" in dialog_text, "invite URL shown in generation result")
        assert_no_semantic_classes(ad, "live-admin-pass-result")
        shot(ad, "m4-live-07-admin-pass-generated.jpg")
        ad.get_by_role("button", name="完成").click()
        ad.wait_for_timeout(800)
        ad.wait_for_selector(f"text={batch_name}", timeout=6000)
        list_text = ad.locator("main").inner_text()
        check(plain not in list_text, "live pass list must not contain plaintext")
        check("SL-MUSE-****" in list_text, "live pass list shows masked pass")
        check("未使用" in list_text, "live newly generated pass shows 未使用 status")
        check(tide_masked in list_text, "live list shows newly generated tide masked pass")
        shot(ad, "m4-live-08-admin-passes-list.jpg", full_page=True)

        # Generate a Swell Pass with default limited quota (quota_config must include all 3 keys)
        print("  generating swell pass (limited quota, default settings)", flush=True)
        swell_batch_name = f"M4 联调涌浪 {ts}"
        ad.get_by_role("button", name="生成涌浪票（标准限期限量）").click()
        ad.wait_for_selector("h2:has-text('生成涌浪票批次')", timeout=5000)
        ad.locator("#pass-batch-name").fill(swell_batch_name)
        ad.locator("#pass-quantity").fill("1")
        with ad.expect_response(lambda r: r.url.endswith("/api/v1/admin/passes") and r.request.method == "POST") as swell_info:
            ad.get_by_role("button", name="生成通行票").click()
        swell_resp = swell_info.value
        swell_request = swell_resp.request.post_data_json
        swell_text = swell_resp.text()
        print("  POST /admin/passes (swell) ->", swell_resp.status, flush=True)
        check(swell_resp.status == 201, f"admin passes swell create expected 201, got {swell_resp.status}: {swell_text[:200]}")
        check(swell_request.get("ticket_type") == "swell_pass", "swell request ticket_type")
        check(swell_request.get("is_unlimited_quota") is False, "swell default is_unlimited_quota=false")
        quota_sent = swell_request.get("quota_config") or {}
        check(
            all(key in quota_sent for key in ["daily_turns", "daily_video_seconds", "max_concurrency"]),
            f"swell quota_config must include all three required keys: {quota_sent}",
        )
        check(
            quota_sent["max_concurrency"] == swell_request.get("max_concurrency") == 1,
            "swell quota_config.max_concurrency matches top-level max_concurrency",
        )
        swell_body = json.loads(swell_text)
        swell_created = swell_body["data"]["passes"][0]
        check(swell_created.get("status") == "unused", "new swell pass status must be unused")
        swell_masked = swell_created.get("masked_pass", "")
        ad.wait_for_selector("h2:has-text('批次已生成')", timeout=8000)
        shot(ad, "m4-live-09-admin-swell-generated.jpg")
        ad.get_by_role("button", name="完成").click()
        ad.wait_for_timeout(800)
        ad.wait_for_selector(f"text={swell_batch_name}", timeout=6000)

        # UI status filter (client-side) + direct API check with contract enum status=unused
        ad.get_by_label("状态筛选").select_option("unused")
        ad.wait_for_timeout(400)
        filtered_table_text = ad.locator("table").inner_text()
        check("未使用" in filtered_table_text, "unused filter shows 未使用 rows")
        check(tide_masked in filtered_table_text and swell_masked in filtered_table_text, "unused filter includes new tide + swell passes")
        check("已用完" not in filtered_table_text, "unused filter excludes used seed pass")
        shot(ad, "m4-live-10-admin-passes-unused-filter.jpg", full_page=True)
        admin_token = ad.evaluate("JSON.parse(localStorage.getItem('sentiluna.auth.v1')).accessToken")
        unused_resp = requests.get(
            f"{API}/admin/passes",
            headers={"Authorization": f"Bearer {admin_token}"},
            params={"status": "unused", "limit": 200},
            timeout=10,
        )
        print("  GET /admin/passes?status=unused ->", unused_resp.status_code, flush=True)
        check(unused_resp.status_code == 200, f"GET /admin/passes?status=unused expected 200, got {unused_resp.status_code}")
        unused_data = unused_resp.json().get("data", {})
        check(
            unused_data.get("total", 0) >= 2
            and all(item.get("status") == "unused" for item in unused_data.get("items", [])),
            "status=unused API filter returns only unused passes including new tide + swell",
        )
        check(tide_masked in json.dumps(unused_data, ensure_ascii=False) and swell_masked in json.dumps(unused_data, ensure_ascii=False), "unused API list includes new tide + swell masked passes")
        admin_ctx.close()

        # 4. User redeems the generated pass (preview modal -> confirm -> account)
        print("[4] User redeem: preview -> modal -> redeem (Idempotency-Key) -> account entitlement", flush=True)
        up.goto(f"{BASE}/redeem", wait_until="networkidle")
        up.wait_for_timeout(400)
        up.locator("#pass-code").fill(plain)
        with up.expect_response(lambda r: r.url.endswith("/api/v1/passes/preview") and r.request.method == "POST") as prev_info:
            up.get_by_role("button", name="预览通行票").click()
        prev_resp = prev_info.value
        print("  POST /passes/preview ->", prev_resp.status, flush=True)
        check(prev_resp.status == 200, f"pass preview expected 200, got {prev_resp.status}")
        up.wait_for_selector("text=确认这张通行票", timeout=6000)
        dialog = up.get_by_role("dialog")
        check("潮汐票" in dialog.inner_text() and "Muse" in dialog.inner_text(), "preview modal shows tide + applicable model")
        assert_no_semantic_classes(up, "live-redeem-modal")
        shot(up, "m4-live-11-redeem-preview.jpg")
        with up.expect_response(lambda r: r.url.endswith("/api/v1/passes/redeem") and r.request.method == "POST") as redeem_info:
            up.get_by_role("button", name="确认激活").click()
        redeem_resp = redeem_info.value
        idem_key = redeem_resp.request.headers.get("idempotency-key", "")
        redeem_body = redeem_resp.json()
        print("  POST /passes/redeem ->", redeem_resp.status, "idempotency-key present:", bool(idem_key), flush=True)
        check(redeem_resp.status == 200, f"pass redeem expected 200, got {redeem_resp.status}")
        check(bool(idem_key), "Idempotency-Key header must be sent")
        check(redeem_body.get("data", {}).get("is_replayed") is False, "first redeem is_replayed=false")
        entitlement_id = redeem_body["data"]["entitlement"]["id"]
        up.wait_for_selector("text=通行票已激活", timeout=6000)
        assert_no_semantic_classes(up, "live-redeem-success")
        shot(up, "m4-live-12-redeem-success.jpg")

        up.goto(f"{BASE}/account", wait_until="networkidle")
        up.wait_for_timeout(700)
        acc_text = up.locator("main").inner_text()
        check("潮汐票" in acc_text and "SL-MUSE-****" in acc_text, "account shows redeemed entitlement card")
        assert_no_semantic_classes(up, "live-account-entitlement")
        shot(up, "m4-live-13-account-entitlement.jpg", full_page=True)

        # idempotent replay + duplicate different key via real API (token from page localStorage, never printed)
        token = up.evaluate("JSON.parse(localStorage.getItem('sentiluna.auth.v1')).accessToken")
        headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": idem_key}
        replay = requests.post(f"{API}/passes/redeem", headers=headers, json={"pass_plain": plain}, timeout=10)
        print("  replay same Idempotency-Key ->", replay.status_code, "is_replayed:", replay.json().get("data", {}).get("is_replayed"), flush=True)
        check(replay.status_code == 200 and replay.json()["data"]["is_replayed"] is True, "idempotent replay must return is_replayed=true")
        check(replay.json()["data"]["entitlement"]["id"] == entitlement_id, "replay returns original entitlement")
        dup = requests.post(
            f"{API}/passes/redeem",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": str(uuid.uuid4())},
            json={"pass_plain": plain},
            timeout=10,
        )
        print("  redeem same pass with new key ->", dup.status_code, dup.json().get("code"), flush=True)
        check(dup.status_code == 409 and dup.json().get("code") == "PASS_ALREADY_REDEEMED", "duplicate redeem must be 409 PASS_ALREADY_REDEEMED")

        user_ctx.close()
        browser.close()

    real_errors = [e for e in errors if "status of 401" not in e and "Failed to load resource" not in e]
    if errors:
        print("CONSOLE:", flush=True)
        for item in errors:
            print("  -", item, flush=True)
    if real_errors:
        raise SystemExit(1)
    print("M4 LIVE SMOKE PASSED", flush=True)


if __name__ == "__main__":
    main()
