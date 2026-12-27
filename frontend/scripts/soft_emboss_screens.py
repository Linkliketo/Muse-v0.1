"""M4-06 soft-emboss design QA: mobile 390x844 screenshots for all key pages + computed-style assertions.

Checks (docs/design/soft-emboss-design.md):
- controls/cards/inputs/chips/tabs have 0px border outline, no backdrop-filter;
- box-shadow carries multi-layer emboss recipe (outer dark + outer light + inset layers);
- inputs are inset; focus-visible/focus shows a soft ring via box-shadow without border/outline;
- no horizontal overflow at 390x844; touch targets >= 44px for primary controls;
- captures mobile screenshots: home, series, login, register, studio, personas, consent, redeem,
  redeem modal, account, settings, admin models, admin passes, admin passes modal, dark home + desktop home.

Run in Mock mode: python <webapp-testing>/scripts/with_server.py --server "npm run dev:mock" --port 5173 -- python scripts/soft_emboss_screens.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:5173")
OUT = Path(__file__).resolve().parent.parent / "reports" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)

PERSONA_ID = "00000000-0000-4000-8000-000000000101"

STYLE_PROBE = """() => {
  const controls = Array.from(document.querySelectorAll(
    '.btn, .field, .chip, .card-hairline, .glass-card, .soft-flat, .soft-raised, .soft-chip, .soft-inset, .soft-choice, .soft-tab, .soft-tab-slot, .soft-float, .soft-switch-track, .soft-switch-thumb, .soft-checkbox'
  ));
  const badBorders = [];
  const badBackdrop = [];
  for (const el of controls) {
    const cs = getComputedStyle(el);
    const bw = [cs.borderTopWidth, cs.borderRightWidth, cs.borderBottomWidth, cs.borderLeftWidth];
    if (bw.some((w) => parseFloat(w) > 0.01)) badBorders.push({ tag: el.tagName, cls: el.className, bw });
    const bf = cs.backdropFilter || cs.webkitBackdropFilter || 'none';
    if (bf && bf !== 'none') badBackdrop.push({ tag: el.tagName, cls: el.className, bf });
  }
  const allBackdrop = Array.from(document.querySelectorAll('*')).filter((el) => {
    const cs = getComputedStyle(el);
    const bf = cs.backdropFilter || cs.webkitBackdropFilter || 'none';
    return bf && bf !== 'none';
  }).map((el) => ({ tag: el.tagName, cls: el.className, bf: getComputedStyle(el).backdropFilter }));
  const pick = (sel) => {
    const el = document.querySelector(sel);
    if (!el) return null;
    const cs = getComputedStyle(el);
    return { border: cs.borderTopWidth, shadow: cs.boxShadow, bgImage: cs.backgroundImage, outline: cs.outlineStyle };
  };
  return {
    controlCount: controls.length,
    badBorders: badBorders.slice(0, 5),
    badBackdrop: badBackdrop.slice(0, 5),
    allBackdrop: allBackdrop.slice(0, 5),
    btn: pick('.btn'),
    chip: pick('.chip'),
    card: pick('.card-hairline, .glass-card, .soft-flat'),
    field: pick('.field'),
  };
}"""


PASTEL_PROBE = """({ dark }) => {
  const toRgb = (c) => {
    if (!c) return null;
    let m = c.match(/rgba?\\(([^)]+)\\)/);
    if (m) { const p = m[1].split(',').map((x) => parseFloat(x)); return [p[0], p[1], p[2]]; }
    m = c.match(/color\\(srgb\\s+([\\d.]+)\\s+([\\d.]+)\\s+([\\d.]+)/);
    if (m) { return [parseFloat(m[1]) * 255, parseFloat(m[2]) * 255, parseFloat(m[3]) * 255]; }
    return null;
  };
  const lum = (rgb) => {
    const f = (v) => { const c = v / 255; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(rgb[0]) + 0.7152 * f(rgb[1]) + 0.0722 * f(rgb[2]);
  };
  const contrast = (a, b) => { const la = lum(a), lb = lum(b); return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05); };
  const chips = Array.from(document.querySelectorAll('.chip'));
  const colorRows = chips.filter((el) => !el.classList.contains('chip-reject'));
  const whiteText = colorRows.filter((el) => getComputedStyle(el).color === 'rgb(255, 255, 255)').map((el) => ({ text: (el.textContent || '').trim().slice(0, 24), cls: el.className }));
  const describe = (t) => {
    const el = colorRows.find((item) => (item.textContent || '').includes(t));
    if (!el) return null;
    const cs = getComputedStyle(el);
    const textRgb = toRgb(cs.color);
    const bgRgbs = (cs.backgroundImage.match(/rgba?\\([^)]+\\)|color\\(srgb [^)]+\\)/g) || []).map(toRgb).filter(Boolean);
    const minContrast = bgRgbs.length && textRgb ? Math.min(...bgRgbs.map((bg) => contrast(textRgb, bg))) : null;
    return { cls: el.className, color: cs.color, bgImage: cs.backgroundImage, shadow: cs.boxShadow, minContrast };
  };
  const host = document.createElement('div');
  host.style.position = 'fixed'; host.style.left = '-9999px'; host.style.top = '0';
  document.body.appendChild(host);
  const add = (cls, text) => {
    const el = document.createElement('span');
    el.className = 'chip ' + cls;
    el.textContent = text;
    host.appendChild(el);
    const cs = getComputedStyle(el);
    return { color: cs.color, bgImage: cs.backgroundImage, shadow: cs.boxShadow };
  };
  const neutral = add('chip-neutral', 'neutral');
  const cyan = add('chip-tint-cyan', 'cyan');
  const reject = add('chip-reject', '已下线');
  host.remove();
  const rejectText = toRgb(reject.color);
  const rejectBgs = (reject.bgImage.match(/rgba?\\([^)]+\\)|color\\(srgb [^)]+\\)/g) || []).map(toRgb).filter(Boolean);
  const rejectContrast = rejectBgs.length && rejectText ? Math.min(...rejectBgs.map((bg) => contrast(rejectText, bg))) : null;
  return {
    whiteText,
    open: describe('已上线'),
    free: describe('Free'),
    series: describe('情感交流系列'),
    neutral, cyan, reject,
    rejectContrast,
    neutralVsCyanShadow: neutral.shadow !== cyan.shadow,
    neutralVsCyanBg: neutral.bgImage !== cyan.bgImage,
  };
}"""


def assert_pastel(page: Page, label: str, dark: bool = False) -> None:
    info = page.evaluate(PASTEL_PROBE, {"dark": dark})
    check(not info["whiteText"], f"[{label}] non-reject chips must not be black capsules with white text: {info['whiteText']}")
    check(info["neutralVsCyanShadow"], f"[{label}] tint chip must use tinted shadow recipe, not neutral shadow")
    check(info["neutralVsCyanBg"], f"[{label}] tint chip background must differ from neutral")
    expected_reject = "rgb(238, 241, 248)" if dark else "rgb(255, 255, 255)"
    check(info["reject"]["color"] == expected_reject, f"[{label}] chip-reject ink/white contrast expected {expected_reject}: {info['reject']}")
    check(info["rejectContrast"] is not None and info["rejectContrast"] >= 4.5, f"[{label}] chip-reject contrast < 4.5: {info['rejectContrast']} ({info['reject']['bgImage']})")
    for key, expected_colors, expected_bg in [
        ("open", ("rgb(47, 107, 92)", "rgb(62, 90, 138)") if not dark else ("rgb(166, 227, 212)", "rgb(183, 205, 248)"), ("237, 251, 246", "224, 248, 240") if not dark else None),
        ("free", ("rgb(122, 90, 46)", "rgb(138, 74, 100)") if not dark else ("rgb(243, 207, 162)", "rgb(244, 185, 209)"), ("254, 244, 230", "253, 240, 220") if not dark else None),
        ("series", ("rgb(138, 74, 100)",) if not dark else ("rgb(244, 185, 209)",), ("253, 241, 247", "252, 229, 239") if not dark else None),
    ]:
        val = info[key]
        if val is None:
            continue
        check(val["color"] in expected_colors, f"[{label}] {key} pastel chip text color expected {expected_colors}, got {val['color']} ({val['cls']})")
        check("linear-gradient" in val["bgImage"], f"[{label}] {key} pastel chip needs soft gradient: {val['bgImage']}")
        if expected_bg:
            check(any(rgb in val["bgImage"] for rgb in expected_bg), f"[{label}] {key} pastel bg expected {expected_bg}, got {val['bgImage']}")
        check(val["minContrast"] is not None and val["minContrast"] >= 4.5, f"[{label}] {key} contrast < 4.5: {val['minContrast']} color={val['color']} bg={val['bgImage']}")
        check("inset" in val["shadow"] and val["shadow"].count(",") >= 2, f"[{label}] {key} chip needs emboss layers: {val['shadow'][:120]}")
    print(f"  pastel ok [{label}] open={info['open']['minContrast'] if info['open'] else '-'} free={info['free']['minContrast'] if info['free'] else '-'} series={info['series']['minContrast'] if info['series'] else '-'} reject={info['rejectContrast']}", flush=True)


def shot(page: Page, name: str, full_page: bool = True) -> None:
    page.wait_for_timeout(250)
    page.screenshot(path=str(OUT / name), full_page=full_page, type="jpeg", quality=82)
    print(f"  screenshot: {name}", flush=True)


def check(cond: bool, message: str) -> None:
    if not cond:
        raise AssertionError(message)


def assert_emboss(page: Page, label: str) -> None:
    info = page.evaluate(STYLE_PROBE)
    check(not info["badBorders"], f"[{label}] controls/cards must have no border outline: {info['badBorders']}")
    check(not info["badBackdrop"], f"[{label}] controls must not use backdrop-filter: {info['badBackdrop']}")
    check(not info["allBackdrop"], f"[{label}] no element should use glass backdrop-filter: {info['allBackdrop']}")
    if info["btn"]:
        sh = info["btn"]["shadow"]
        check(info["btn"]["border"] == "0px", f"[{label}] .btn border must be 0: {info['btn']}")
        check("inset" in sh and sh.count(",") >= 2, f"[{label}] .btn needs multi-layer emboss shadow: {sh}")
    if info["chip"]:
        sh = info["chip"]["shadow"]
        check("inset" in sh and sh.count(",") >= 2, f"[{label}] .chip needs multi-layer emboss shadow: {sh}")
    if info["card"]:
        sh = info["card"]["shadow"]
        check(sh and sh != "none" and sh.count(",") >= 1, f"[{label}] card needs soft layered shadow: {sh}")
    if info["field"]:
        sh = info["field"]["shadow"]
        check("inset" in sh, f"[{label}] .field must be inset: {sh}")
    print(f"  emboss ok [{label}]: controls={info['controlCount']}", flush=True)


def assert_no_overflow(page: Page, label: str) -> None:
    width = page.evaluate("document.documentElement.scrollWidth")
    inner = page.evaluate("window.innerWidth")
    check(width <= inner + 1, f"[{label}] horizontal overflow: {width} > {inner}")


def login_demo(page: Page, which: int = 0) -> None:
    page.goto(f"{BASE}/login", wait_until="networkidle")
    page.wait_for_timeout(250)
    page.get_by_role("button", name="一键填入").nth(which).click()
    page.locator("form").get_by_role("button", name="登录", exact=True).click()
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)


def main() -> None:
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # Desktop home shot (soft emboss hero/series/tabs)
        desktop = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
        dp = desktop.new_page()
        dp.on("pageerror", lambda err: errors.append(f"desktop pageerror: {err}"))
        dp.goto(f"{BASE}/", wait_until="networkidle")
        dp.wait_for_selector("#series-panel-muse", timeout=8000)
        dp.wait_for_timeout(400)
        assert_emboss(dp, "desktop-home")
        shot(dp, "m4-emboss-desktop-home.jpg", full_page=False)
        desktop.close()

        # Mobile 390x844 public pages
        mobile = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="zh-CN")
        mp = mobile.new_page()
        mp.on("pageerror", lambda err: errors.append(f"mobile pageerror: {err}"))
        mp.on("console", lambda msg: errors.append(f"mobile console.{msg.type}: {msg.text}") if msg.type == "error" else None)

        print("[1] Mobile public pages", flush=True)
        mp.goto(f"{BASE}/", wait_until="networkidle")
        mp.wait_for_selector("#series-panel-muse", timeout=8000)
        mp.wait_for_timeout(450)
        assert_no_overflow(mp, "mobile-home")
        assert_emboss(mp, "mobile-home")
        assert_pastel(mp, "mobile-home-light")
        footer_text = mp.locator("footer").inner_text()
        check("CUG刘袁缘课题组" in footer_text, "zh footer must contain exact attribution CUG刘袁缘课题组")
        attribution = mp.locator("footer .chip-tint-pink", has_text="CUG刘袁缘课题组")
        check(attribution.count() >= 1, "footer attribution chip should use pastel pink emboss chip")
        check(attribution.first.evaluate("el => el.getBoundingClientRect().width <= window.innerWidth - 32") if attribution.count() else False, "footer attribution should fit 390px viewport")
        shot(mp, "m4-emboss-mobile-01-home.jpg")

        mp.get_by_role("tab", name="Mind").click()
        mp.wait_for_timeout(300)
        shot(mp, "m4-emboss-mobile-02-home-tab-mind.jpg", full_page=False)


        mp.goto(f"{BASE}/models/mind", wait_until="networkidle")
        mp.wait_for_selector("text=Mind · Rivus", timeout=8000)
        mp.wait_for_timeout(400)
        assert_no_overflow(mp, "mobile-series")
        assert_emboss(mp, "mobile-series")
        shot(mp, "m4-emboss-mobile-04-series-mind.jpg")

        mp.goto(f"{BASE}/login", wait_until="networkidle")
        mp.wait_for_timeout(400)
        assert_no_overflow(mp, "mobile-login")
        assert_emboss(mp, "mobile-login")
        # focus ring check on field (soft ring, no border/outline)
        before = mp.locator("#login-email").evaluate("el => getComputedStyle(el).boxShadow")
        mp.locator("#login-email").focus()
        mp.wait_for_timeout(120)
        after = mp.locator("#login-email").evaluate("el => ({ shadow: getComputedStyle(el).boxShadow, border: getComputedStyle(el).borderTopWidth, outline: getComputedStyle(el).outlineStyle })")
        check(after["border"] == "0px" and after["outline"] == "none", f"field focus must not use border/outline: {after}")
        check(after["shadow"] != before and after["shadow"].count(",") >= 3, f"field focus must add a soft outer ring: before={before} after={after['shadow']}")
        shot(mp, "m4-emboss-mobile-05-login-focus.jpg", full_page=False)

        mp.goto(f"{BASE}/register", wait_until="networkidle")
        mp.wait_for_timeout(400)
        assert_no_overflow(mp, "mobile-register")
        assert_emboss(mp, "mobile-register")
        shot(mp, "m4-emboss-mobile-06-register.jpg")

        # Mobile logged-in pages (demo user)
        print("[2] Mobile user pages", flush=True)
        login_demo(mp, 0)
        mp.goto(f"{BASE}/muse", wait_until="networkidle")
        mp.wait_for_timeout(700)
        assert_no_overflow(mp, "mobile-studio")
        assert_emboss(mp, "mobile-studio")
        shot(mp, "m4-emboss-mobile-07-studio.jpg")

        mp.goto(f"{BASE}/muse/personas", wait_until="networkidle")
        mp.wait_for_timeout(500)
        assert_no_overflow(mp, "mobile-personas")
        assert_emboss(mp, "mobile-personas")
        shot(mp, "m4-emboss-mobile-08-personas.jpg")
        # open create form for form-control emboss screenshot
        mp.get_by_role("button", name="新建角色底档").first.click()
        mp.wait_for_timeout(350)
        assert_emboss(mp, "mobile-persona-form")
        shot(mp, "m4-emboss-mobile-09-persona-form.jpg")

        mp.goto(f"{BASE}/muse/personas/{PERSONA_ID}/consent", wait_until="networkidle")
        mp.wait_for_selector("blockquote", timeout=8000)
        mp.wait_for_timeout(450)
        assert_no_overflow(mp, "mobile-consent")
        assert_emboss(mp, "mobile-consent")
        shot(mp, "m4-emboss-mobile-10-consent.jpg")

        mp.goto(f"{BASE}/redeem", wait_until="networkidle")
        mp.wait_for_timeout(450)
        assert_no_overflow(mp, "mobile-redeem")
        assert_emboss(mp, "mobile-redeem")
        shot(mp, "m4-emboss-mobile-11-redeem.jpg")
        mp.locator("button[title='SL-MUSE-7K9P-2XQ8-M4RN']").click()
        mp.get_by_role("button", name="预览通行票").click()
        mp.wait_for_selector("text=确认这张通行票", timeout=5000)
        mp.wait_for_timeout(300)
        assert_emboss(mp, "mobile-redeem-modal")
        assert_pastel(mp, "mobile-redeem-modal-light")
        shot(mp, "m4-emboss-mobile-12-redeem-modal.jpg", full_page=False)
        mp.get_by_role("button", name="返回修改").click()
        mp.wait_for_timeout(250)

        mp.goto(f"{BASE}/account", wait_until="networkidle")
        mp.wait_for_timeout(650)
        assert_no_overflow(mp, "mobile-account")
        assert_emboss(mp, "mobile-account")
        shot(mp, "m4-emboss-mobile-13-account.jpg")

        mp.goto(f"{BASE}/settings", wait_until="networkidle")
        mp.wait_for_timeout(450)
        assert_no_overflow(mp, "mobile-settings")
        assert_emboss(mp, "mobile-settings")
        shot(mp, "m4-emboss-mobile-14-settings.jpg")

        # touch target check: primary controls >= 44px on mobile
        boxes = mp.evaluate(
            """() => Array.from(document.querySelectorAll('.btn:not(.btn-sm), .field, [role="switch"]')).slice(0, 20).map((el) => {
                const r = el.getBoundingClientRect();
                return { tag: el.tagName, cls: String(el.className).slice(0, 40), h: r.height, w: r.width };
            })"""
        )
        too_small = [b for b in boxes if b["w"] > 0 and b["h"] < 43.5]
        check(not too_small, f"mobile touch targets below 44px: {too_small}")

        # Mobile admin pages
        print("[3] Mobile admin pages", flush=True)
        mobile.close()
        admin_ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="zh-CN")
        ap = admin_ctx.new_page()
        ap.on("pageerror", lambda err: errors.append(f"admin mobile pageerror: {err}"))
        ap.on("console", lambda msg: errors.append(f"admin mobile console.{msg.type}: {msg.text}") if msg.type == "error" else None)
        login_demo(ap, 1)
        ap.goto(f"{BASE}/admin/models", wait_until="networkidle")
        ap.wait_for_selector("text=模型管理", timeout=8000)
        ap.wait_for_timeout(550)
        assert_no_overflow(ap, "mobile-admin-models")
        assert_emboss(ap, "mobile-admin-models")
        shot(ap, "m4-emboss-mobile-15-admin-models.jpg")

        ap.goto(f"{BASE}/admin/passes", wait_until="networkidle")
        ap.wait_for_selector("text=通行票列表", timeout=8000)
        ap.wait_for_timeout(550)
        assert_no_overflow(ap, "mobile-admin-passes")
        assert_emboss(ap, "mobile-admin-passes")
        assert_pastel(ap, "mobile-admin-passes-light")
        shot(ap, "m4-emboss-mobile-16-admin-passes.jpg")
        ap.get_by_role("button", name="生成潮汐票（限时免费畅行）").click()
        ap.wait_for_selector("h2:has-text('生成潮汐票批次')", timeout=4000)
        ap.wait_for_timeout(350)
        assert_emboss(ap, "mobile-admin-pass-modal")
        shot(ap, "m4-emboss-mobile-17-admin-pass-modal.jpg", full_page=False)
        admin_ctx.close()

        # Dark theme 390x844 pass (pastel tint chips must adapt; light text on low-saturation dark tints).
        print("[4] Mobile dark theme pages", flush=True)
        dark_ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="zh-CN")
        dark_ctx.add_init_script("try { localStorage.setItem('sentiluna.theme', 'dark'); } catch (e) {}")
        dk = dark_ctx.new_page()
        dk.on("pageerror", lambda err: errors.append(f"dark mobile pageerror: {err}"))
        dk.on("console", lambda msg: errors.append(f"dark mobile console.{msg.type}: {msg.text}") if msg.type == "error" else None)
        dk.goto(f"{BASE}/", wait_until="networkidle")
        dk.wait_for_selector("#series-panel-muse", timeout=8000)
        dk.wait_for_timeout(450)
        assert_no_overflow(dk, "dark-home")
        assert_emboss(dk, "dark-home")
        assert_pastel(dk, "dark-home", dark=True)
        dk_footer_text = dk.locator("footer").inner_text()
        check("CUG刘袁缘课题组" in dk_footer_text, "dark zh footer must contain exact attribution CUG刘袁缘课题组")
        shot(dk, "m4-emboss-mobile-18-home-dark.jpg")

        login_demo(dk, 0)
        dk.goto(f"{BASE}/account", wait_until="networkidle")
        dk.wait_for_timeout(650)
        assert_no_overflow(dk, "dark-account")
        assert_emboss(dk, "dark-account")
        assert_pastel(dk, "dark-account", dark=True)
        shot(dk, "m4-emboss-mobile-19-account-dark.jpg")

        dk.goto(f"{BASE}/redeem", wait_until="networkidle")
        dk.wait_for_timeout(450)
        assert_emboss(dk, "dark-redeem")
        dk.locator("button[title='SL-MUSE-7K9P-2XQ8-M4RN']").click()
        dk.get_by_role("button", name="预览通行票").click()
        dk.wait_for_selector("text=确认这张通行票", timeout=5000)
        dk.wait_for_timeout(300)
        assert_emboss(dk, "dark-redeem-modal")
        assert_pastel(dk, "dark-redeem-modal", dark=True)
        shot(dk, "m4-emboss-mobile-20-redeem-modal-dark.jpg", full_page=False)
        dk.get_by_role("button", name="返回修改").click()
        dk.wait_for_timeout(200)

        dk.goto(f"{BASE}/settings", wait_until="networkidle")
        dk.wait_for_timeout(400)
        assert_emboss(dk, "dark-settings")
        shot(dk, "m4-emboss-mobile-21-settings-dark.jpg")

        dark_ctx.close()

        dark_admin_ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="zh-CN")
        dark_admin_ctx.add_init_script("try { localStorage.setItem('sentiluna.theme', 'dark'); } catch (e) {}")
        da = dark_admin_ctx.new_page()
        da.on("pageerror", lambda err: errors.append(f"dark admin pageerror: {err}"))
        da.on("console", lambda msg: errors.append(f"dark admin console.{msg.type}: {msg.text}") if msg.type == "error" else None)
        login_demo(da, 1)
        da.goto(f"{BASE}/admin/passes", wait_until="networkidle")
        da.wait_for_selector("text=通行票列表", timeout=8000)
        da.wait_for_timeout(550)
        assert_no_overflow(da, "dark-admin-passes")
        assert_emboss(da, "dark-admin-passes")
        assert_pastel(da, "dark-admin-passes", dark=True)
        shot(da, "m4-emboss-mobile-22-admin-passes-dark.jpg")
        dark_admin_ctx.close()

        browser.close()

    if errors:
        print("CONSOLE:", flush=True)
        for item in errors:
            print("  -", item, flush=True)
        raise SystemExit(1)
    print("SOFT EMBOSS QA PASSED", flush=True)


if __name__ == "__main__":
    main()
