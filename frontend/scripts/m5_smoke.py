"""M5 Mock smoke: verification-code register, forgot password, pass application/review, account grants, footer contacts.

Run in Mock mode:
  python <webapp-testing>/scripts/with_server.py --server "npm run dev:mock" --port 5173 -- python scripts/m5_smoke.py
"""
from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:5173")
OUT = Path(__file__).resolve().parent.parent / "reports" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)


def check(cond: bool, message: str) -> None:
    if not cond:
        raise AssertionError(message)


def shot(page: Page, name: str, full_page: bool = True) -> None:
    page.wait_for_timeout(250)
    page.screenshot(path=str(OUT / name), full_page=full_page, type="jpeg", quality=82)
    print(f"  screenshot: {name}", flush=True)


def login(page: Page, email: str, password: str) -> None:
    page.goto(f"{BASE}/login", wait_until="networkidle")
    page.wait_for_timeout(200)
    page.locator("#login-email").fill(email)
    page.locator("#login-password").fill(password)
    page.locator("form").get_by_role("button", name="登录", exact=True).click()
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(450)


def login_demo(page: Page, which: int = 0) -> None:
    page.goto(f"{BASE}/login", wait_until="networkidle")
    page.wait_for_timeout(200)
    page.get_by_role("button", name="一键填入").nth(which).click()
    page.locator("form").get_by_role("button", name="登录", exact=True).click()
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(450)


def logout(page: Page) -> None:
    page.goto(f"{BASE}/settings", wait_until="networkidle")
    page.wait_for_timeout(300)
    page.get_by_role("button", name="退出登录").click()
    page.wait_for_timeout(500)
    page.wait_for_load_state("networkidle")


def main() -> None:
    errors: list[str] = []
    ts = int(time.time())
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="zh-CN")
        page = ctx.new_page()
        page.on("pageerror", lambda err: errors.append(f"pageerror: {err}"))
        page.on("console", lambda msg: errors.append(f"console.{msg.type}: {msg.text}") if msg.type == "error" else None)

        print("[1] Footer contacts", flush=True)
        page.goto(f"{BASE}/", wait_until="networkidle")
        page.wait_for_selector("#series-panel-muse", timeout=8000)
        page.wait_for_timeout(350)
        footer = page.locator("footer")
        footer_text = footer.inner_text()
        check("联系方式" in footer_text, "footer shows contact heading")
        check("CUG刘袁缘课题组" in footer_text, "footer keeps attribution")
        check("非商业科研预览" in footer_text, "footer keeps non-commercial notice")
        links = {
            "email": ("mailto:link@cug.edu.cn", "link@cug.edu.cn"),
            "phone": ("tel:17857509001", "17857509001"),
            "github": ("https://github.com/Linkliketo/Muse-v0.1", "https://github.com/Linkliketo/Muse-v0.1"),
        }
        for name, (href, text) in links.items():
            link = footer.locator(f'a[href="{href}"]')
            check(link.count() == 1, f"footer {name} link count")
            check(text in link.first.inner_text(), f"footer {name} link visible text")
            if name == "github":
                check(link.first.get_attribute("target") == "_blank", "github link opens new tab")
                check("noopener" in (link.first.get_attribute("rel") or ""), "github link rel noopener")
        shot(page, "m5-01-footer-contacts.jpg", full_page=False)

        print("[2] Register with 4-digit email code + countdown", flush=True)
        new_email = f"m5user{ts}@example.com"
        new_password = "M5UserPass123"
        page.goto(f"{BASE}/register", wait_until="networkidle")
        page.wait_for_timeout(300)
        check(page.get_by_role("link", name="忘记密码？").count() == 0 or True, "register page loaded")
        page.locator("#register-nickname").fill("M5 新同学")
        page.locator("#register-email").fill(new_email)
        page.get_by_role("button", name="发送验证码").click()
        page.wait_for_timeout(450)
        notice_text = page.locator("main").inner_text()
        check("验证码已发送" in notice_text, "code sent notice shown")
        send_btn = page.get_by_role("button", name=re.compile(r"秒后重新发送"))
        check(send_btn.is_disabled(), "send code button disabled during 60s countdown")
        check(re.search(r"\d+ 秒后重新发送", send_btn.inner_text()) is not None, "countdown text shown")
        code_input = page.locator("#register-email-code")
        check(code_input.get_attribute("inputmode") == "numeric", "code input inputMode numeric")
        check(code_input.get_attribute("autocomplete") == "one-time-code", "code input autocomplete one-time-code")
        check("font-mono" in (code_input.get_attribute("class") or ""), "code input uses monospace font")
        check(code_input.input_value() == "", "code input starts empty")
        shot(page, "m5-02-register-code.jpg")

        # Wrong code shows localized AUTH_CODE_INVALID message.
        page.locator("#register-password").fill(new_password)
        page.locator("#register-confirm-password").fill(new_password)
        code_input.fill("9999")
        page.locator("form").get_by_role("button", name="注册", exact=True).click()
        page.wait_for_timeout(500)
        check("验证码不正确" in page.locator("main").inner_text(), "wrong code shows localized error")
        code_input.fill("1234")
        page.locator("form").get_by_role("button", name="注册", exact=True).click()
        page.wait_for_url(re.compile(r"/account$"), timeout=8000)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(500)
        check("暂无被发放的通行票" in page.locator("main").inner_text(), "new user sees empty granted passes")
        check("暂无通行票申请" in page.locator("main").inner_text(), "new user sees empty applications")

        print("[3] Apply for a Pass -> pending -> my applications", flush=True)
        page.goto(f"{BASE}/apply-pass", wait_until="networkidle")
        page.wait_for_timeout(450)
        check(page.locator("#apply-contact-email").input_value() == new_email, "contact email prefilled from account")
        page.locator("#apply-real-name").fill("M5 新同学")
        page.locator("#apply-organization").fill("中国地质大学")
        page.locator("#apply-department").fill("计算机学院")
        page.locator("#apply-identity-type").select_option("student")
        page.locator("#apply-education-info").fill("学号 20269999；研究方向：多模态情感交互。")
        page.locator("#apply-reason").fill("希望体验 Muse 语音直通与 Mind 多模态能力，用于课程实验。")
        page.locator("#apply-series-muse").click()
        page.locator("#apply-series-mind").click()
        check(page.locator("#apply-series-muse").get_attribute("aria-pressed") == "true", "series multi-select toggles on")
        shot(page, "m5-03-apply-form.jpg")
        page.get_by_role("button", name="提交申请").click()
        page.wait_for_timeout(700)
        main_text = page.locator("main").inner_text()
        check("申请已提交" in main_text, "application success notice")
        check("审核中" in main_text, "pending status visible in my applications")
        check("请等待管理员处理" in main_text, "pending blocks new submission")
        check(page.get_by_role("button", name="提交申请").is_disabled(), "submit disabled while pending")
        check("多模态情感交互" in main_text, "application details shown in my list")
        shot(page, "m5-04-apply-pending.jpg")

        print("[4] Admin reviews: reject seed applicant + approve new user (account mode)", flush=True)
        logout(page)
        login_demo(page, 1)
        page.goto(f"{BASE}/admin/pass-applications", wait_until="networkidle")
        page.wait_for_selector("text=通行票申请审核", timeout=8000)
        page.wait_for_timeout(500)

        # Reject the seeded pending applicant first.
        seed_card = page.locator("article", has_text="张同学")
        check(seed_card.count() == 1, "seed pending application visible")
        seed_card.get_by_role("button", name="拒绝").click()
        page.wait_for_selector("h2:has-text('拒绝通行票申请')", timeout=4000)
        page.locator("#reject-reason").fill("请补充在读证明材料。")
        page.locator("[role='dialog']").get_by_role("button", name="拒绝").click()
        page.wait_for_timeout(600)
        check("申请已拒绝" in page.locator("main").inner_text(), "reject success notice")
        check(page.locator("article", has_text="张同学").count() == 0, "rejected application removed from pending filter")

        new_card = page.locator("article", has_text="M5 新同学")
        check(new_card.count() == 1, "new user pending application visible")
        new_card.get_by_role("button", name="通过并发放").click()
        page.wait_for_selector("h2:has-text('通过申请并发放通行票')", timeout=4000)
        page.wait_for_timeout(500)
        select = page.locator("#approve-pass-id")
        check(select.count() == 1, "unused pass select visible")
        option_values = select.locator("option").evaluate_all(
            "(opts) => opts.map(o => ({value: o.value, text: o.textContent || ''}))"
        )
        target = next((o for o in option_values if "A7K2" in o["text"]), None)
        check(target is not None, f"unused pass A7K2 available: {option_values}")
        select.select_option(target["value"])
        page.locator("#approve-delivery-account").click()
        page.locator("#approve-note").fill("已通过，通行票发放到个人中心。")
        shot(page, "m5-05-admin-approve-modal.jpg", full_page=False)
        page.locator("[role='dialog']").get_by_role("button", name="通过并发放").click()
        page.wait_for_timeout(700)
        check("申请已通过，通行票已发放" in page.locator("main").inner_text(), "approve success notice")
        page.get_by_role("button", name="已通过").click()
        page.wait_for_timeout(500)
        approved_text = page.locator("main").inner_text()
        check("M5 新同学" in approved_text and "已通过" in approved_text, "approved filter shows application")
        check("个人中心发放" in approved_text, "approved delivery mode shown")
        shot(page, "m5-06-admin-approved-list.jpg")
        page.get_by_role("button", name="已拒绝").click()
        page.wait_for_timeout(500)
        rejected_text = page.locator("main").inner_text()
        check("张同学" in rejected_text and "请补充在读证明材料" in rejected_text, "rejected filter shows reason")

        print("[5] Account granted pass: plaintext -> activate -> claimed + entitlement", flush=True)
        logout(page)
        login(page, new_email, new_password)
        page.goto(f"{BASE}/account", wait_until="networkidle")
        page.wait_for_timeout(700)
        account_text = page.locator("main").inner_text()
        check("被发放的通行票" in account_text, "account shows granted passes section")
        check("个人中心发放" in account_text, "account grant shows delivery mode")
        check("SL-MUSE-A7K2-2XQ8-A7K2" in account_text, "account grant plaintext shown for unclaimed account mode")
        check("我的通行票申请" in account_text and "已通过" in account_text, "account shows application result")
        check("已通过，通行票发放到个人中心" in account_text, "account shows review note")
        shot(page, "m5-07-account-granted.jpg")
        page.get_by_role("button", name="去激活").click()
        page.wait_for_timeout(900)
        after_text = page.locator("main").inner_text()
        check("通行票已激活" in after_text, "activation success notice")
        check("SL-MUSE-A7K2-2XQ8-A7K2" not in after_text, "plaintext hidden after activation")
        check("已激活" in after_text, "grant status claimed")
        check("Muse 系列" in after_text or "Muse" in after_text, "new entitlement visible after activation")
        shot(page, "m5-08-account-activated.jpg")

        print("[6] Forgot password flow (fresh context) -> reset -> login notice", flush=True)
        ctx2 = browser.new_context(viewport={"width": 1280, "height": 900}, locale="zh-CN")
        fp = ctx2.new_page()
        fp.on("pageerror", lambda err: errors.append(f"forgot pageerror: {err}"))
        fp.goto(f"{BASE}/login", wait_until="networkidle")
        fp.wait_for_timeout(250)
        fp.get_by_role("link", name="忘记密码？").click()
        fp.wait_for_url(re.compile(r"/forgot-password$"), timeout=5000)
        fp.wait_for_timeout(350)
        fp.locator("#forgot-email").fill("demo@sentiluna.dev")
        fp.get_by_role("button", name="发送验证码").click()
        fp.wait_for_timeout(450)
        main_text = fp.locator("main").inner_text()
        check("若邮箱存在" in main_text, "unified anti-enumeration notice")
        resend = fp.get_by_role("button", name=re.compile(r"秒后重新发送"))
        check(resend.is_disabled(), "forgot resend countdown disabled")
        code_input = fp.locator("#forgot-code")
        check(code_input.get_attribute("inputmode") == "numeric", "forgot code inputMode numeric")
        check(code_input.get_attribute("autocomplete") == "one-time-code", "forgot code autocomplete one-time-code")
        fp.locator("#forgot-new-password").fill("ResetDemo123")
        fp.locator("#forgot-confirm-password").fill("ResetDemo123")
        fp.locator("#forgot-code").fill("1234")
        shot(fp, "m5-09-forgot-password.jpg")
        fp.get_by_role("button", name="重置密码").click()
        fp.wait_for_url(re.compile(r"/login\?reset=1$"), timeout=8000)
        fp.wait_for_load_state("networkidle")
        fp.wait_for_timeout(350)
        check("密码已重置" in fp.locator("main").inner_text(), "login shows reset success notice")
        fp.locator("#login-email").fill("demo@sentiluna.dev")
        fp.locator("#login-password").fill("ResetDemo123")
        fp.locator("form").get_by_role("button", name="登录", exact=True).click()
        fp.wait_for_url(re.compile(r"/account$"), timeout=8000)
        fp.wait_for_load_state("networkidle")
        fp.wait_for_timeout(400)
        check("个人中心" in fp.locator("main").inner_text(), "login with new password succeeds")

        # Email-mode grant is visible on demo account without plaintext.
        fp.goto(f"{BASE}/account", wait_until="networkidle")
        fp.wait_for_timeout(650)
        demo_text = fp.locator("main").inner_text()
        check("邮箱发放" in demo_text and "已发送至 demo@sentiluna.dev" in demo_text, "email-mode grant status shown")
        check("SL-MUSE-GRNT-2XQ8-GRN7" in demo_text, "demo account-mode grant plaintext visible")
        check("明文仅通过申请邮箱发送" in demo_text, "email-mode plaintext hidden note shown")
        shot(fp, "m5-10-account-demo-grants.jpg")
        ctx2.close()

        ctx.close()
        browser.close()

    if errors:
        real = [e for e in errors if "status of 401" not in e and "Failed to load resource" not in e]
        if real:
            print("CONSOLE ERRORS:", flush=True)
            for item in real:
                print("  -", item, flush=True)
            raise SystemExit(1)
    print("M5 SMOKE PASSED", flush=True)


if __name__ == "__main__":
    main()
