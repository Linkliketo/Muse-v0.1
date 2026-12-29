"""M4-06/M4-07 design QA: mobile 390x844 screenshots + soft-emboss / §7 pastel / §8 scope & touch-press assertions.

Checks (docs/design/soft-emboss-design.md):
- §1-6: controls/cards/inputs/chips/tabs have 0px border outline, no backdrop-filter; emboss uses multi-layer
  shadows; inputs stay recessed with a focus ring; 390x844 no overflow; touch targets >=44px;
- §7: status/access/series chips are low-saturation pastel (no black capsules except reject); contrast >=4.5:1;
  footer attribution `CUG刘袁缘课题组`; light + dark themes;
- §8: emboss only on important info hints + clickable controls; outer containers (cards, modal/panel shells,
  segmented/tablist wrappers, list containers) are flat (box-shadow: none); HomePage tablist has no
  `soft-tab-slot`; unselected tabs are flat, selected tab raised;
  desktop (hover:hover + pointer:fine + >=768px): raised default -> hover lift -> press inset -> release raised;
  touch/narrow (390x844, hover:none/pointer:coarse): clickable controls default flat, press/selected directly
  raised (transition <=160ms) with NO inset press; inputs/textarea remain recessed; focus ring visible on both.

Run in Mock mode:
  python <webapp-testing>/scripts/with_server.py --server "npm run dev:mock" --port 5173 -- python scripts/soft_emboss_screens.py
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import Locator, Page, sync_playwright

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:5173")
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reports" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)

PERSONA_ID = "00000000-0000-4000-8000-000000000101"

STYLE_PROBE = """() => {
  const splitLayers = (s) => {
    if (!s || s === 'none') return [];
    const out = []; let depth = 0, cur = '';
    for (const ch of s) {
      if (ch === '(') depth++;
      if (ch === ')') depth--;
      if (ch === ',' && depth === 0) { out.push(cur.trim()); cur = ''; } else cur += ch;
    }
    if (cur.trim()) out.push(cur.trim());
    return out;
  };
  const outerCount = (s) => splitLayers(s).filter((l) => !/\\binset\\b/.test(l)).length;
  const describe = (el) => {
    if (!el) return null;
    const cs = getComputedStyle(el);
    const shadow = cs.boxShadow;
    return {
      cls: String(el.className),
      border: cs.borderTopWidth,
      outline: cs.outlineStyle,
      shadow,
      outer: outerCount(shadow),
      inset: /\\binset\\b/.test(shadow),
      transform: cs.transform,
      transitionDuration: cs.transitionDuration,
      bgImage: cs.backgroundImage,
      color: cs.color,
    };
  };
  const controls = Array.from(document.querySelectorAll(
    '.btn, .field, .chip, .card-hairline, .glass-card, .soft-flat, .soft-raised, .soft-chip, .soft-inset, .soft-choice, .soft-tab, .soft-tab-slot, .soft-float, .soft-switch-track, .soft-switch-thumb, .soft-checkbox'
  ));
  const badBorders = [];
  const badBackdrop = [];
  for (const el of controls) {
    const cs = getComputedStyle(el);
    const bw = [cs.borderTopWidth, cs.borderRightWidth, cs.borderBottomWidth, cs.borderLeftWidth];
    if (bw.some((w) => parseFloat(w) > 0.01)) badBorders.push({ tag: el.tagName, cls: String(el.className).slice(0, 60), bw });
    const bf = cs.backdropFilter || cs.webkitBackdropFilter || 'none';
    if (bf && bf !== 'none') badBackdrop.push({ tag: el.tagName, cls: String(el.className).slice(0, 60), bf });
  }
  const allBackdrop = Array.from(document.querySelectorAll('*')).filter((el) => {
    const cs = getComputedStyle(el);
    const bf = cs.backdropFilter || cs.webkitBackdropFilter || 'none';
    return bf && bf !== 'none';
  }).map((el) => ({ tag: el.tagName, cls: String(el.className).slice(0, 50), bf: getComputedStyle(el).backdropFilter }));
  const containers = Array.from(document.querySelectorAll(
    '.soft-flat, .soft-float, .glass-card, .card-hairline, .soft-screen, .soft-ink, .soft-inset, .soft-tab-slot'
  ));
  const badContainers = containers.filter((el) => getComputedStyle(el).boxShadow !== 'none').map((el) => ({
    cls: String(el.className).slice(0, 70),
    shadow: getComputedStyle(el).boxShadow.slice(0, 100),
  }));
  const tablist = document.querySelector('[role="tablist"]');
  const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
  const selectedTab = tabs.find((t) => t.getAttribute('aria-selected') === 'true');
  const unselectedTab = tabs.find((t) => t.getAttribute('aria-selected') !== 'true');
  const selectedChoice = document.querySelector('.soft-choice[aria-pressed="true"], .soft-choice[aria-checked="true"], .soft-choice[aria-selected="true"]');
  const unselectedChoice = document.querySelector('.soft-choice[aria-pressed="false"]');
  return {
    isDesktop: window.matchMedia('(hover: hover) and (pointer: fine) and (min-width: 768px)').matches,
    hoverNone: window.matchMedia('(hover: none)').matches,
    coarse: window.matchMedia('(pointer: coarse)').matches,
    controlCount: controls.length,
    containerCount: containers.length,
    badBorders: badBorders.slice(0, 5),
    badBackdrop: badBackdrop.slice(0, 5),
    allBackdrop: allBackdrop.slice(0, 5),
    badContainers: badContainers.slice(0, 8),
    tabSlotCount: document.querySelectorAll('.soft-tab-slot').length,
    tablist: tablist ? { cls: String(tablist.className), shadow: getComputedStyle(tablist).boxShadow } : null,
    selectedTab: describe(selectedTab),
    unselectedTab: describe(unselectedTab),
    selectedChoice: describe(selectedChoice),
    unselectedChoice: describe(unselectedChoice),
    btn: describe(document.querySelector('.btn')),
    chip: describe(document.querySelector('.chip')),
    field: describe(document.querySelector('.field')),
  };
}"""

READ_STYLE_JS = """(el) => {
  const cs = getComputedStyle(el);
  const shadow = cs.boxShadow;
  const layers = [];
  let depth = 0, cur = '';
  for (const ch of shadow) {
    if (ch === '(') depth++;
    if (ch === ')') depth--;
    if (ch === ',' && depth === 0) { layers.push(cur.trim()); cur = ''; } else cur += ch;
  }
  if (cur.trim()) layers.push(cur.trim());
  const outer = shadow === 'none' ? 0 : layers.filter((l) => !/\\binset\\b/.test(l)).length;
  return {
    shadow,
    outer,
    inset: /\\binset\\b/.test(shadow),
    transform: cs.transform,
    transitionDuration: cs.transitionDuration,
    active: el.matches(':active'),
    bg: cs.backgroundColor,
    bgImage: cs.backgroundImage,
    filter: cs.filter,
    transitionProperty: cs.transitionProperty,
    cls: String(el.className),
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
  const whiteText = colorRows.filter((el) => getComputedStyle(el).color === 'rgb(255, 255, 255)').map((el) => ({ text: (el.textContent || '').trim().slice(0, 24), cls: String(el.className).slice(0, 50) }));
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


def check(cond: bool, message: str) -> None:
    if not cond:
        raise AssertionError(message)


def shot(page: Page, name: str, full_page: bool = True) -> None:
    page.wait_for_timeout(250)
    page.screenshot(path=str(OUT / name), full_page=full_page, type="jpeg", quality=82)
    print(f"  screenshot: {name}", flush=True)


def max_seconds(duration: str) -> float:
    values = []
    for part in duration.split(","):
        part = part.strip()
        if part.endswith("ms"):
            values.append(float(part[:-2]) / 1000.0)
        elif part.endswith("s"):
            values.append(float(part[:-1]))
    return max(values) if values else 0.0


def split_shadow_layers(shadow: str) -> list[str]:
    if not shadow or shadow == "none":
        return []
    layers: list[str] = []
    depth = 0
    cur = ""
    for ch in shadow:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            layers.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        layers.append(cur.strip())
    return layers


def shadow_metrics(shadow: str) -> list[dict]:
    out = []
    for layer in split_shadow_layers(shadow):
        inset = bool(re.search(r"\binset\b", layer))
        nums = [float(v) for v in re.findall(r"(-?\d+(?:\.\d+)?)px", layer)]
        while len(nums) < 4:
            nums.append(0.0)
        out.append({"inset": inset, "x": nums[0], "y": nums[1], "blur": nums[2], "spread": nums[3], "raw": layer})
    return out


def assert_outer_shadow_symmetric(shadow: str, label: str) -> None:
    """§12: raised outer shadow must be centered/symmetric, covering all four sides (no one-sided offset)."""
    layers = [m for m in shadow_metrics(shadow) if not m["inset"]]
    check(len(layers) >= 2, f"[{label}] needs >=2 outer ambient shadow layers covering all sides (§12): {shadow[:140]}")
    ambient = 0
    for m in layers:
        check(abs(m["x"]) < 0.01, f"[{label}] outer shadow must not be horizontally offset (§12): {m}")
        check(abs(m["y"]) <= 2.01, f"[{label}] outer shadow vertical offset must be <=2px (§12): {m}")
        check(m["blur"] > 0, f"[{label}] outer shadow needs soft blur covering four sides (§12): {m}")
        if abs(m["x"]) < 0.01 and abs(m["y"]) < 0.01:
            ambient += 1
    check(ambient >= 2, f"[{label}] needs at least two centered all-side ambient shadows (§12): {shadow[:160]}")
    # Verify both horizontal sides and both vertical sides are represented by a centered blurred layer.
    widest = max(layers, key=lambda m: m["blur"])
    check(widest["blur"] >= 4, f"[{label}] outer ambient blur too small for full coverage (§12): {widest}")


def assert_inset_shadow_complete(shadow: str, label: str) -> None:
    """§12: inset controls must have complete four-side inner shading (centered inset + opposing directional insets)."""
    metrics = shadow_metrics(shadow)
    outer = [m for m in metrics if not m["inset"]]
    for m in outer:
        check(abs(m["x"]) < 0.01 and abs(m["y"]) <= 2.01, f"[{label}] inset control outer shadow must be symmetric/none (§12): {m}")
    inner = [m for m in metrics if m["inset"]]
    check(len(inner) >= 2, f"[{label}] inset control needs multi-layer inner shading (§12): {shadow[:140]}")
    has_center = any(abs(m["x"]) < 0.01 and abs(m["y"]) < 0.01 and m["blur"] > 0 for m in inner)
    has_pos = any(m["x"] > 0 and m["y"] > 0 for m in inner)
    has_neg = any(m["x"] < 0 and m["y"] < 0 for m in inner)
    check(has_center and has_pos and has_neg, f"[{label}] inset shading must wrap all four sides (centered + opposing inner layers, §12): {shadow[:180]}")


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
        assert_outer_shadow_symmetric(val["shadow"], f"{label} {key} chip")
    assert_outer_shadow_symmetric(info["neutral"]["shadow"], f"{label} neutral chip")
    assert_outer_shadow_symmetric(info["cyan"]["shadow"], f"{label} cyan chip")
    assert_outer_shadow_symmetric(info["reject"]["shadow"], f"{label} reject chip")
    print(f"  pastel ok [{label}] open={info['open']['minContrast'] if info['open'] else '-'} free={info['free']['minContrast'] if info['free'] else '-'} series={info['series']['minContrast'] if info['series'] else '-'} reject={info['rejectContrast']}", flush=True)


def assert_emboss(page: Page, label: str) -> None:
    info = page.evaluate(STYLE_PROBE)
    check(not info["badBorders"], f"[{label}] controls/cards must have no border outline: {info['badBorders']}")
    check(not info["badBackdrop"], f"[{label}] controls must not use backdrop-filter: {info['badBackdrop']}")
    check(not info["allBackdrop"], f"[{label}] no element should use glass backdrop-filter: {info['allBackdrop']}")
    check(not info["badContainers"], f"[{label}] outer containers must be flat (§8, box-shadow:none): {info['badContainers']}")
    check(info["tabSlotCount"] == 0, f"[{label}] no soft-tab-slot recessed outer trough allowed (§8): {info['tabSlotCount']}")
    if info["tablist"]:
        check("soft-tab-slot" not in info["tablist"]["cls"], f"[{label}] tablist must not use soft-tab-slot: {info['tablist']['cls']}")
        check(info["tablist"]["shadow"] == "none", f"[{label}] tablist outer wrapper must be flat (§8): {info['tablist']['shadow']}")
    if info["selectedTab"]:
        check(info["selectedTab"]["outer"] == 0 and info["selectedTab"]["inset"], f"[{label}] selected tab must be inset (§9): {info['selectedTab']['shadow'][:100]}")
        assert_inset_shadow_complete(info["selectedTab"]["shadow"], f"{label} selected tab")
    if info["unselectedTab"]:
        check(info["unselectedTab"]["outer"] >= 2, f"[{label}] unselected tab must be raised (§9): {info['unselectedTab']['shadow'][:100]}")
        assert_outer_shadow_symmetric(info["unselectedTab"]["shadow"], f"{label} unselected tab")
    if info["selectedChoice"]:
        check(info["selectedChoice"]["outer"] == 0 and info["selectedChoice"]["inset"], f"[{label}] selected choice must be inset (§9): {info['selectedChoice']['shadow'][:120]}")
        assert_inset_shadow_complete(info["selectedChoice"]["shadow"], f"{label} selected choice")
    if info["unselectedChoice"]:
        check(info["unselectedChoice"]["outer"] >= 2, f"[{label}] unselected choice must be raised (§9): {info['unselectedChoice']['shadow'][:120]}")
        assert_outer_shadow_symmetric(info["unselectedChoice"]["shadow"], f"{label} unselected choice")
    if info["btn"]:
        check(info["btn"]["border"] == "0px", f"[{label}] .btn border must be 0: {info['btn']}")
        check(info["btn"]["outer"] >= 2, f"[{label}] .btn default must be raised on both desktop and touch (§9): {info['btn']['shadow'][:120]}")
        check(info["btn"]["transform"] in ("none", "matrix(1, 0, 0, 1, 0, 0)"), f"[{label}] .btn must not translate (§9): {info['btn']['transform']}")
        assert_outer_shadow_symmetric(info["btn"]["shadow"], f"{label} .btn")
    if info["chip"]:
        check(info["chip"]["outer"] >= 2 and "inset" in info["chip"]["shadow"], f"[{label}] .chip info hint needs multi-layer emboss shadow: {info['chip']['shadow'][:120]}")
        assert_outer_shadow_symmetric(info["chip"]["shadow"], f"{label} .chip")
    if info["field"]:
        check(info["field"]["outer"] == 0 and info["field"]["inset"], f"[{label}] .field must stay recessed (§8): {info['field']['shadow'][:120]}")
        assert_inset_shadow_complete(info["field"]["shadow"], f"{label} .field")
    print(
        f"  emboss ok [{label}]: desktop={info['isDesktop']} hoverNone={info['hoverNone']} coarse={info['coarse']} "
        f"controls={info['controlCount']} flatContainers={info['containerCount']}",
        flush=True,
    )


def assert_mobile_context(page: Page, label: str) -> None:
    flags = page.evaluate("() => ({ hoverNone: matchMedia('(hover: none)').matches, coarse: matchMedia('(pointer: coarse)').matches, desktop: matchMedia('(hover: hover) and (pointer: fine) and (min-width: 768px)').matches, w: innerWidth })")
    check(not flags["desktop"], f"[{label}] 390x844 mobile must not match desktop hover/pointer media query: {flags}")
    check(flags["hoverNone"] or flags["coarse"], f"[{label}] mobile context should emulate touch (hover:none/pointer:coarse): {flags}")
    check(flags["w"] <= 767, f"[{label}] mobile width <=767: {flags}")


def assert_footer_contacts(page: Page, label: str) -> None:
    footer = page.locator("footer")
    text = footer.inner_text()
    check("联系方式" in text, f"[{label}] footer contact heading missing")
    for href, visible in [
        ("mailto:link@cug.edu.cn", "link@cug.edu.cn"),
        ("tel:17857509001", "17857509001"),
        ("https://github.com/Linkliketo/Muse-v0.1", "https://github.com/Linkliketo/Muse-v0.1"),
    ]:
        link = footer.locator(f'a[href="{href}"]')
        check(link.count() == 1, f"[{label}] footer contact link {href} missing")
        check(visible in link.first.inner_text(), f"[{label}] footer contact text {visible} missing")
        fits = link.first.evaluate("el => el.getBoundingClientRect().width <= window.innerWidth - 32")
        check(fits, f"[{label}] footer contact link overflows narrow viewport: {href}")
    github = footer.locator('a[href="https://github.com/Linkliketo/Muse-v0.1"]').first
    check(github.get_attribute("target") == "_blank", f"[{label}] github footer link should open a new tab")
    check("noopener" in (github.get_attribute("rel") or ""), f"[{label}] github footer link rel noopener")


def assert_brand(page: Page, label: str) -> None:
    check(page.title() == 'Sentiluna', f"[{label}] document title must be Sentiluna: {page.title()!r}")
    footer = page.locator("footer")
    if footer.count():
        ftext = footer.inner_text()
        check("Sentiluna · Muse-v0.1" not in ftext, f"[{label}] footer brand must not say Sentiluna · Muse-v0.1")
        check("/muse" not in " ".join((footer.locator("a").evaluate_all("els => els.map(e => e.getAttribute('href') || '')") or [])) or footer.locator('a[href="/studio/muse"]').count() >= 1, f"[{label}] footer Studio link must target /studio/muse")
        check(footer.locator('a[href="/studio/muse"]').count() >= 1, f"[{label}] footer should link to /studio/muse")
    header = page.locator("header")
    if header.count():
        check(header.locator('a[href="/studio/muse"]').count() >= 1, f"[{label}] header Studio link should target /studio/muse")


def assert_no_overflow(page: Page, label: str) -> None:
    width = page.evaluate("document.documentElement.scrollWidth")
    inner = page.evaluate("window.innerWidth")
    check(width <= inner + 1, f"[{label}] horizontal overflow: {width} > {inner}")


LAYOUT_PROBE_JS = """(sel) => {
  const el = document.querySelector(sel);
  if (!el) return null;
  const cs = getComputedStyle(el);
  const kids = Array.from(el.children).filter((k) => {
    const s = getComputedStyle(k);
    const r = k.getBoundingClientRect();
    return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 0 && r.height > 0;
  });
  const rects = kids.map((k) => {
    const r = k.getBoundingClientRect();
    return {
      tag: k.tagName,
      testid: k.getAttribute('data-testid'),
      cls: String(k.className || '').slice(0, 80),
      x: r.x, y: r.y, w: r.width, h: r.height, right: r.right, bottom: r.bottom,
    };
  });
  const ancestors = [];
  let p = el.parentElement;
  while (p && p !== document.documentElement) {
    const s = getComputedStyle(p);
    ancestors.push({
      tag: p.tagName,
      testid: p.getAttribute('data-testid'),
      cls: String(p.className || '').slice(0, 80),
      overflowX: s.overflowX,
      overflowY: s.overflowY,
      fixed: s.position === 'fixed',
      pt: parseFloat(s.paddingTop) || 0,
      pb: parseFloat(s.paddingBottom) || 0,
      pl: parseFloat(s.paddingLeft) || 0,
      pr: parseFloat(s.paddingRight) || 0,
    });
    p = p.parentElement;
  }
  const r = el.getBoundingClientRect();
  return {
    tag: el.tagName,
    testid: el.getAttribute('data-testid'),
    cls: String(el.className || '').slice(0, 120),
    overflowX: cs.overflowX,
    overflowY: cs.overflowY,
    pt: parseFloat(cs.paddingTop) || 0,
    pb: parseFloat(cs.paddingBottom) || 0,
    pl: parseFloat(cs.paddingLeft) || 0,
    pr: parseFloat(cs.paddingRight) || 0,
    rect: { x: r.x, y: r.y, right: r.right, bottom: r.bottom, w: r.width, h: r.height },
    rects,
    ancestors,
  };
}"""


def assert_group_spacing(
    page: Page,
    selector: str,
    label: str,
    *,
    axis: str = "x",
    min_gap: float = 12.0,
    allow_scroll: bool = False,
) -> None:
    """§13: sibling emboss controls must have >=12px gap and never be clipped by a parent overflow.

    For horizontal/vertical scroll containers, padding on the clipped axis must be >=12px so shadows
    reach into padding rather than being cut by the scrollport; ancestors may not use overflow hidden/clip.
    """
    info = page.evaluate(LAYOUT_PROBE_JS, selector)
    check(info is not None, f"[{label}] layout target not found: {selector}")
    rects = info["rects"]
    check(len(rects) >= 2, f"[{label}] expected >=2 visible children in {selector}, got {len(rects)}")
    ordered = sorted(rects, key=(lambda r: r["x"]) if axis == "x" else (lambda r: r["y"]))
    gaps = []
    for a, b in zip(ordered, ordered[1:]):
        if axis == "x":
            gaps.append(round(b["x"] - a["right"], 2))
        else:
            gaps.append(round(b["y"] - a["bottom"], 2))
    min_seen = min(gaps)
    check(min_seen >= min_gap - 0.5, f"[{label}] {axis} gap must be >= {min_gap}px (§13), got {min_seen}px ({gaps}) children={[(r['tag'], r['cls'][:30]) for r in ordered]}")
    own_overflow = {info["overflowX"], info["overflowY"]}
    check(not (own_overflow & {"hidden", "clip"}), f"[{label}] scroll group itself must not hide/clip shadows via overflow hidden (§13): {info['overflowX']}/{info['overflowY']}")
    if info["overflowX"] in ("auto", "scroll") or info["overflowY"] in ("auto", "scroll"):
        check(allow_scroll, f"[{label}] unexpected scroll container around group (§13): {info['overflowX']}/{info['overflowY']}")
        check(
            info["pt"] >= 11.5 and info["pb"] >= 11.5 and info["pl"] >= 11.5 and info["pr"] >= 11.5,
            f"[{label}] scroll container needs >=12px padding on all sides to avoid clipping shadows (§13): p={info['pt']}/{info['pb']}/{info['pl']}/{info['pr']}",
        )
    for anc in info["ancestors"]:
        if anc.get("fixed") or anc.get("tag") in ("BODY", "HTML"):
            continue
        ov = {anc["overflowX"], anc["overflowY"]}
        check(not (ov & {"hidden", "clip"}), f"[{label}] ancestor clips control shadows via overflow hidden/clip (§13): {anc}")
        if ov & {"auto", "scroll"}:
            check(
                anc["pt"] >= 11.5 and anc["pb"] >= 11.5 and anc["pl"] >= 11.5 and anc["pr"] >= 11.5,
                f"[{label}] scrolling ancestor needs >=12px padding so shadows are not clipped (§13): {anc}",
            )
    print(f"  §13 spacing ok [{label}]: gap>={min_seen}px, no clipping overflow", flush=True)


def assert_unclipped_container(page: Page, selector: str, label: str, *, min_padding: float = 16.0) -> None:
    """§13: dropdown/popup containers must not clip child shadows and need >=16px padding."""
    info = page.evaluate(LAYOUT_PROBE_JS, selector)
    check(info is not None, f"[{label}] container not found: {selector}")
    check(info["overflowX"] == "visible" and info["overflowY"] == "visible", f"[{label}] container must be overflow:visible so child shadows are not clipped (§13): {info['overflowX']}/{info['overflowY']}")
    pads = (info["pt"], info["pb"], info["pl"], info["pr"])
    check(min(pads) >= min_padding - 0.5, f"[{label}] container padding must be >= {min_padding}px for shadows (§13), got {pads}")
    for anc in info["ancestors"]:
        if anc.get("fixed") or anc.get("tag") in ("BODY", "HTML"):
            continue
        ov = {anc["overflowX"], anc["overflowY"]}
        check(not (ov & {"hidden", "clip"}), f"[{label}] ancestor clips container shadows (§13): {anc}")
        if ov & {"auto", "scroll"}:
            check(anc["pt"] >= 11.5 and anc["pb"] >= 11.5 and anc["pl"] >= 11.5 and anc["pr"] >= 11.5, f"[{label}] scrolling ancestor lacks shadow padding (§13): {anc}")
    print(f"  §13 container ok [{label}]: overflow visible, padding>={min(pads)}px", flush=True)


def assert_container_shadow_room(page: Page, selector: str, label: str, *, min_room: float = 12.0) -> None:
    """§13: children with 16px emboss shadow must sit inside their container with enough box room."""
    info = page.evaluate(LAYOUT_PROBE_JS, selector)
    check(info is not None, f"[{label}] container not found: {selector}")
    r = info["rect"]
    margins = []
    for child in info["rects"]:
        margins.extend([child["x"] - r["x"], r["right"] - child["right"], child["y"] - r["y"], r["bottom"] - child["bottom"]])
    check(min(margins) >= min_room - 0.5, f"[{label}] child shadows would extend past container edge (§13): min room {min(margins):.1f}px < {min_room}px")


def read_style(locator: Locator) -> dict:
    return locator.evaluate(READ_STYLE_JS)


PSEUDO_JS = """(el) => {
  const before = getComputedStyle(el, '::before');
  const after = getComputedStyle(el, '::after');
  return {
    beforeContent: before.content,
    afterContent: after.content,
    beforeOpacity: before.opacity,
    afterOpacity: after.opacity,
    beforeAnimation: before.animationName,
    beforeTransform: before.transform,
  };
}"""


def read_pseudo(locator: Locator) -> dict:
    return locator.evaluate(PSEUDO_JS)


def press_mobile_and_check(page: Page, locator: Locator, label: str, active_shot: str | None = None, full_page: bool = False) -> None:
    """§9 mobile/touch: raised default -> inset while :active -> raised after release; instant switch, no hover light.

    Uses CDP CSS.forcePseudoState('active') in the touch context (hover:none/pointer:coarse) to emulate a pressed
    control without triggering any mouse-hover media query or synthesizing a hover state.
    """
    locator.scroll_into_view_if_needed()
    before = read_style(locator)
    check(before["outer"] >= 2, f"[{label}] touch default should be raised (§9): {before['shadow'][:120]}")
    pseudo = read_pseudo(locator)
    check(pseudo["beforeContent"] == "none" and pseudo["afterContent"] == "none" and pseudo["beforeAnimation"] == "none", f"[{label}] touch controls must have no hover pseudo layers (§11): {pseudo}")
    locator.evaluate("el => el.setAttribute('data-qa-active-target', '1')")
    cdp = page.context.new_cdp_session(page)
    cdp.send("DOM.enable")
    cdp.send("CSS.enable")
    doc = cdp.send("DOM.getDocument", {"depth": 0})
    node = cdp.send("DOM.querySelector", {"nodeId": doc["root"]["nodeId"], "selector": '[data-qa-active-target="1"]'})
    check(bool(node.get("nodeId")), f"[{label}] could not locate control node for active simulation")
    cdp.send("CSS.forcePseudoState", {"nodeId": node["nodeId"], "forcedPseudoClasses": ["active"]})
    page.wait_for_timeout(90)
    during = read_style(locator)
    check(during["active"], f"[{label}] :active should match while pressed")
    check(during["outer"] == 0 and during["inset"], f"[{label}] touch press must switch raised -> inset (§9): {during['shadow'][:140]}")
    assert_inset_shadow_complete(during["shadow"], f"{label} active")
    check(during["transform"] in ("none", "matrix(1, 0, 0, 1, 0, 0)"), f"[{label}] touch press must not translate (§9): {during['transform']}")
    prop = during.get("transitionProperty", "")
    check("box-shadow" not in prop and "transform" not in prop, f"[{label}] shape switch must not animate shadow/transform on touch (§9): {prop}")
    pseudo_during = read_pseudo(locator)
    check(pseudo_during["beforeContent"] == "none" and pseudo_during["afterContent"] == "none" and pseudo_during["beforeAnimation"] == "none", f"[{label}] touch press must have no hover pseudo layers (§11): {pseudo_during}")
    if active_shot:
        shot(page, active_shot, full_page=full_page)
    cdp.send("CSS.forcePseudoState", {"nodeId": node["nodeId"], "forcedPseudoClasses": []})
    locator.evaluate("el => el.removeAttribute('data-qa-active-target')")
    page.wait_for_timeout(120)
    after = read_style(locator)
    check(after["outer"] >= 2 and not after["active"], f"[{label}] touch release must return to raised (§9): {after['shadow'][:120]}")
    print(f"  touch press ok [{label}]: raised -> inset(outer=0) -> raised; instant shape, no hover light", flush=True)


def press_desktop_and_check(page: Page, locator: Locator, label: str, expect_flat_release: bool = False) -> None:
    """§9/§10 desktop: raised -> hover (same shape, brightness + drifting water light) -> press inset -> release raised."""
    locator.scroll_into_view_if_needed()
    before = read_style(locator)
    check(before["outer"] >= 2, f"[{label}] desktop default should be raised (§9): {before['shadow'][:120]}")
    box = locator.bounding_box()
    check(box is not None, f"[{label}] control has bounding box")
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.wait_for_timeout(260)
    hover = read_style(locator)
    hover_pseudo = read_pseudo(locator)
    check(hover_pseudo["beforeContent"] == "none" and hover_pseudo["afterContent"] == "none", f"[{label}] hover must have no pseudo light/sheen layers (§11): {hover_pseudo}")
    check(hover_pseudo["beforeAnimation"] == "none", f"[{label}] hover must have no drift animation (§11): {hover_pseudo}")
    check("brightness(" in hover.get("filter", ""), f"[{label}] hover should brighten surface (§11): {hover.get('filter')}")
    check("brightness(1.03)" in hover.get("filter", "") or "brightness(1.04)" in hover.get("filter", ""), f"[{label}] hover brightness should be 1.03/1.04 (§11): {hover.get('filter')}")
    check(hover["outer"] >= 2 and hover["shadow"] == before["shadow"], f"[{label}] hover must not change raised shape/shadow (§9/§11): {hover['shadow'][:120]}")
    check(hover["transform"] in ("none", "matrix(1, 0, 0, 1, 0, 0)"), f"[{label}] hover must not translate (§9/§11): {hover['transform']}")
    page.mouse.down()
    page.wait_for_timeout(90)
    during = read_style(locator)
    check(during["active"], f"[{label}] :active should match while pressed")
    check(during["outer"] == 0 and during["inset"], f"[{label}] desktop press must switch raised -> inset (§9): {during['shadow'][:140]}")
    assert_inset_shadow_complete(during["shadow"], f"{label} active")
    page.mouse.up()
    page.wait_for_timeout(220)
    after = read_style(locator)
    check(after["outer"] >= 2, f"[{label}] release should return raised (§9): {after['shadow'][:120]}")
    print(f"  desktop press ok [{label}]: raised -> hover(brightness only) -> press inset(outer=0) -> release raised", flush=True)


def block_clicks(page: Page) -> None:
    page.evaluate("window.__qaBlock = (e) => { if (e.target.closest('.btn, .soft-tab, .soft-choice')) { e.preventDefault(); e.stopPropagation(); } }; window.addEventListener('click', window.__qaBlock, true)")


def unblock_clicks(page: Page) -> None:
    page.evaluate("if (window.__qaBlock) { window.removeEventListener('click', window.__qaBlock, true); window.__qaBlock = null; }")


def login_demo(page: Page, which: int = 0) -> None:
    page.goto(f"{BASE}/login", wait_until="networkidle")
    page.wait_for_timeout(250)
    page.get_by_role("button", name="一键填入").nth(which).click()
    page.locator("form").get_by_role("button", name="登录", exact=True).click()
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)


def main() -> None:
    # Static CSS/JSX guards for §8 scope and media-query gating.
    css = (ROOT / "src" / "index.css").read_text(encoding="utf-8")
    check("@media (hover: hover) and (pointer: fine)" in css, "hover media query missing (§11: hover:hover + pointer:fine)")
    check("@media (hover: hover) {" not in css, "bare @media (hover: hover) must be gated by pointer:fine (§11)")
    check("--emboss-hover-brightness: 1.03" in css and "--emboss-hover-brightness: 1.04" in css, "hover brightness tokens 1.03/1.04 missing (§11)")
    check("emboss-water-drift" not in css, "water drift keyframes must be removed (§11)")
    check("--emboss-water-" not in css, "water-light variables must be removed (§11)")
    check("emboss-hover-sheen" not in css, "hover sheen variable must be removed (§11)")
    check("radial-gradient(circle at 20% 26%" not in css, "hover radial light spots must be removed (§11)")
    check("translateY(-1px)" not in css, "hover translate lift must be removed (§9)")
    check("emboss-raised-hover-shadow)" not in css, "hover enhanced shape shadow must be removed (§9)")
    check("--emboss-ambient-1" in css and "--emboss-ambient-2" in css and "--emboss-ambient-3" in css, "symmetric ambient shadow tokens missing (§12)")
    check("0 0 6px var(--emboss-ambient-1)" in css and "0 0 16px var(--emboss-ambient-2)" in css, "raised centered outer shadows missing (§12)")
    for old in ["6px 6px 14px", "3px 3px 8px", "2px 2px 7px", "2px 2px 6px", "3px 4px 10px", "8px 10px 26px", "5px 7px 18px"]:
        check(old not in css, f"one-sided offset outer shadow must be removed (§12): {old}")
    homepage_tsx = (ROOT / "src" / "pages" / "HomePage.tsx").read_text(encoding="utf-8")
    check("soft-tab-slot" not in homepage_tsx, "HomePage tablist must not use soft-tab-slot (§8.1)")
    for tsx in (ROOT / "src").rglob("*.tsx"):
        check("soft-tab-slot" not in tsx.read_text(encoding="utf-8"), f"{tsx.name} still carries soft-tab-slot (§8.1)")

    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # Desktop home shot + desktop mouse press/inset regression
        desktop = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
        dp = desktop.new_page()
        dp.on("pageerror", lambda err: errors.append(f"desktop pageerror: {err}"))
        dp.on("console", lambda msg: errors.append(f"desktop console.{msg.type}: {msg.text}") if msg.type == "error" else None)
        dp.goto(f"{BASE}/", wait_until="networkidle")
        dp.wait_for_selector("#series-panel-muse", timeout=8000)
        dp.wait_for_timeout(450)
        assert_emboss(dp, "desktop-home")
        check(dp.evaluate("matchMedia('(hover: hover) and (pointer: fine) and (min-width: 768px)').matches"), "desktop context should match desktop media query")
        assert_group_spacing(dp, '[data-testid="header-actions"]', "desktop-header-actions", axis="x", min_gap=12)
        shot(dp, "m4-emboss-desktop-home.jpg", full_page=False)
        # §10 hover evidence: brightness + drifting water light, same raised shape (no translate).
        hover_btn = dp.locator("main .btn.btn-secondary").first
        hover_btn.scroll_into_view_if_needed()
        hbox = hover_btn.bounding_box()
        dp.mouse.move(hbox["x"] + hbox["width"] / 2, hbox["y"] + hbox["height"] / 2)
        dp.wait_for_timeout(280)
        hover_state = read_style(hover_btn)
        hover_pseudo = read_pseudo(hover_btn)
        check("brightness(1.03)" in hover_state.get("filter", "") or "brightness(1.04)" in hover_state.get("filter", ""), f"desktop hover should brighten surface ~3-5%: {hover_state.get('filter')}")
        check(hover_pseudo["beforeContent"] == "none" and hover_pseudo["afterContent"] == "none", f"desktop hover must have no pseudo light/sheen layers (§11): {hover_pseudo}")
        check(hover_pseudo["beforeAnimation"] == "none", f"desktop hover must have no drift animation (§11): {hover_pseudo}")
        check(hover_state["transform"] in ("none", "matrix(1, 0, 0, 1, 0, 0)"), f"desktop hover must not translate: {hover_state['transform']}")
        shot(dp, "m6-emboss-desktop-hover.jpg", full_page=False)
        dp.mouse.move(0, 0)
        dp.wait_for_timeout(200)
        block_clicks(dp)
        press_desktop_and_check(dp, dp.locator("main .btn.btn-secondary").first, "desktop-btn")
        press_desktop_and_check(dp, dp.locator("#series-tab-mirror"), "desktop-unselected-tab")
        unblock_clicks(dp)

        # HelpTip: hover shows tooltip, mouse leave hides, keyboard focus shows, Escape closes.
        footer_help = dp.get_by_role("button", name="免责声明")
        check(footer_help.count() == 1, "footer exposes a single '?' help trigger")
        footer_help.scroll_into_view_if_needed()
        footer_help.hover()
        dp.wait_for_selector('[role="tooltip"]', timeout=2500)
        check("本平台输出由人工智能生成" in dp.locator('[role="tooltip"]').inner_text(), "hover tooltip shows footer disclaimer")
        d_tip_box = dp.locator('[role="tooltip"]').bounding_box()
        check(d_tip_box is not None and d_tip_box["y"] >= 0 and d_tip_box["y"] + d_tip_box["height"] <= 901, f"desktop tooltip clamped inside viewport: {d_tip_box}")
        shot(dp, "m7-emboss-desktop-helptip.jpg", full_page=False)
        dp.mouse.move(0, 0)
        dp.wait_for_timeout(180)
        check(dp.locator('[role="tooltip"]').count() == 0, "tooltip hides after mouse leaves")
        footer_help.focus()
        dp.wait_for_selector('[role="tooltip"]', timeout=2500)
        check("本平台输出由人工智能生成" in dp.locator('[role="tooltip"]').inner_text(), "keyboard focus shows tooltip")
        dp.keyboard.press("Escape")
        dp.wait_for_timeout(150)
        check(dp.locator('[role="tooltip"]').count() == 0, "Escape closes tooltip")
        check(footer_help.evaluate("el => el.getAttribute('aria-label')") == "免责声明", "help trigger has accessible label")

        # §13: logged-in user dropdown must not clip item shadows; padding >=16, item gap >=8-12.
        login_demo(dp, 0)
        dp.goto(f"{BASE}/", wait_until="networkidle")
        dp.wait_for_selector("#series-panel-muse", timeout=8000)
        dp.wait_for_timeout(350)
        dp.locator('button[aria-haspopup="menu"]:visible').first.click()
        dp.wait_for_selector('[data-testid="user-menu"]', timeout=3000)
        dp.wait_for_timeout(250)
        assert_unclipped_container(dp, '[data-testid="user-menu"]', "desktop-user-menu", min_padding=16)
        assert_group_spacing(dp, '[data-testid="user-menu-items"]', "desktop-user-menu-items", axis="y", min_gap=8)
        assert_container_shadow_room(dp, '[data-testid="user-menu"]', "desktop-user-menu-room", min_room=12)
        shot(dp, "m6-emboss-desktop-user-menu.jpg", full_page=False)
        desktop.close()

        # §10 reduced-motion: hover keeps brightness/sheen but disables water drift.
        reduce_ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="zh-CN", reduced_motion="reduce")
        rp = reduce_ctx.new_page()
        rp.on("pageerror", lambda err: errors.append(f"reduced-motion pageerror: {err}"))
        rp.goto(f"{BASE}/", wait_until="networkidle")
        rp.wait_for_selector("#series-panel-muse", timeout=8000)
        rp.wait_for_timeout(400)
        rbtn = rp.locator("main .btn.btn-secondary").first
        rbtn.scroll_into_view_if_needed()
        rbox = rbtn.bounding_box()
        rp.mouse.move(rbox["x"] + rbox["width"] / 2, rbox["y"] + rbox["height"] / 2)
        rp.wait_for_timeout(240)
        rstyle = read_style(rbtn)
        rpseudo = read_pseudo(rbtn)
        check("brightness(" in rstyle.get("filter", ""), f"reduced-motion hover should keep brightness (§11): {rstyle.get('filter')}")
        check(rpseudo["beforeContent"] == "none" and rpseudo["afterContent"] == "none" and rpseudo["beforeAnimation"] == "none", f"reduced-motion hover must have no drift/pseudo layers (§11): {rpseudo}")
        check(rstyle["transform"] in ("none", "matrix(1, 0, 0, 1, 0, 0)"), "reduced-motion hover must not translate")
        reduce_ctx.close()

        # Mobile 390x844 public pages
        mobile = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="zh-CN")
        mp = mobile.new_page()
        mp.on("pageerror", lambda err: errors.append(f"mobile pageerror: {err}"))
        mp.on("console", lambda msg: errors.append(f"mobile console.{msg.type}: {msg.text}") if msg.type == "error" else None)

        print("[1] Mobile public pages", flush=True)
        mp.goto(f"{BASE}/", wait_until="networkidle")
        mp.wait_for_selector("#series-panel-muse", timeout=8000)
        mp.wait_for_timeout(450)
        assert_mobile_context(mp, "mobile-home")
        assert_no_overflow(mp, "mobile-home")
        assert_emboss(mp, "mobile-home")
        assert_pastel(mp, "mobile-home-light")
        assert_brand(mp, "mobile-home-light")
        assert_group_spacing(mp, '[data-testid="header-actions"]', "mobile-header-actions", axis="x", min_gap=12)
        assert_group_spacing(mp, '[data-testid="home-series-tabs"]', "mobile-home-series-tabs", axis="x", min_gap=12, allow_scroll=True)
        assert_group_spacing(mp, '[data-testid="footer-appearance"]', "mobile-footer-appearance", axis="x", min_gap=12)
        assert_group_spacing(mp, '[data-testid="footer-theme-group"]', "mobile-footer-theme-group", axis="x", min_gap=12)
        # Mobile header menu panel: flat container, no overflow hidden, generous padding + item gaps.
        mp.locator('header button[aria-expanded]:visible').first.click()
        mp.wait_for_selector('[data-testid="mobile-menu"]', timeout=3000)
        mp.wait_for_timeout(250)
        assert_unclipped_container(mp, '[data-testid="mobile-menu"]', "mobile-menu", min_padding=12)
        assert_group_spacing(mp, '[data-testid="mobile-menu"] nav', "mobile-menu-links", axis="y", min_gap=12)
        assert_container_shadow_room(mp, '[data-testid="mobile-menu"]', "mobile-menu-room", min_room=12)
        shot(mp, "m6-emboss-mobile-menu.jpg", full_page=False)
        mp.keyboard.press("Escape")
        mp.wait_for_timeout(250)
        footer_text = mp.locator("footer").inner_text()
        check("CUG刘袁缘课题组" in footer_text, "zh footer must contain exact attribution CUG刘袁缘课题组")
        attribution = mp.locator("footer .chip-tint-pink", has_text="CUG刘袁缘课题组")
        check(attribution.count() >= 1, "footer attribution chip should use pastel pink emboss chip")
        check(attribution.first.evaluate("el => el.getBoundingClientRect().width <= window.innerWidth - 32") if attribution.count() else False, "footer attribution should fit 390px viewport")
        assert_footer_contacts(mp, "mobile-home-light")
        # HelpTip mobile tap: tap toggles tooltip, tap again closes; tooltip is portaled (not clipped).
        m_help = mp.get_by_role("button", name="免责声明")
        check(m_help.count() == 1, "mobile footer exposes a '?' help trigger")
        m_help.scroll_into_view_if_needed()
        m_help.click()
        mp.wait_for_selector('[role="tooltip"]', timeout=2500)
        m_tip = mp.locator('[role="tooltip"]').inner_text()
        check("本平台输出由人工智能生成" in m_tip, f"mobile tap shows footer tooltip: {m_tip[:100]}")
        shot(mp, "m7-emboss-mobile-helptip.jpg", full_page=False)
        tip_box = mp.locator('[role="tooltip"]').bounding_box()
        check(tip_box is not None and tip_box["x"] >= 0 and tip_box["x"] + tip_box["width"] <= 391, f"tooltip fits 390px viewport: {tip_box}")
        check(tip_box["y"] >= 0 and tip_box["y"] + tip_box["height"] <= 845, f"mobile tooltip clamped inside 844px height: {tip_box}")
        m_help.click()
        mp.wait_for_timeout(150)
        check(mp.locator('[role="tooltip"]').count() == 0, "second tap closes mobile tooltip")
        shot(mp, "m4-emboss-mobile-01-home.jpg")

        # §9: unselected tabs raised; selected tab is inset.
        muse_tab = read_style(mp.locator("#series-tab-muse"))
        mind_tab = read_style(mp.locator("#series-tab-mind"))
        check(muse_tab["outer"] == 0 and muse_tab["inset"], "selected Muse tab should be inset on mobile (§9)")
        check(mind_tab["outer"] >= 2, "unselected Mind tab should be raised on mobile (§9)")

        mp.get_by_role("tab", name="Mind").click()
        mp.wait_for_timeout(300)
        check(mp.locator("#series-panel-mind").count() == 1, "Mind tab panel visible")
        selected_mind = read_style(mp.locator("#series-tab-mind"))
        unselected_muse = read_style(mp.locator("#series-tab-muse"))
        check(selected_mind["outer"] == 0 and selected_mind["inset"], "clicked Mind tab should be inset (§9)")
        check(unselected_muse["outer"] >= 2, "previous Muse tab should return raised (§9)")
        shot(mp, "m4-emboss-mobile-02-home-tab-mind.jpg", full_page=False)

        # §8.2 touch press: button flat -> active raised (no inset), transition <=160ms; tab same.
        block_clicks(mp)
        press_mobile_and_check(mp, mp.locator("main .btn.btn-secondary").first, "mobile-btn", active_shot="m4-emboss-mobile-23-touch-btn-active.jpg")
        press_mobile_and_check(mp, mp.locator("#series-tab-mirror"), "mobile-unselected-tab", active_shot="m4-emboss-mobile-24-touch-tab-active.jpg")
        check(read_style(mp.locator("#series-tab-mind"))["outer"] == 0, "selected Mind tab stays inset after touch press (§9)")
        unblock_clicks(mp)

        mp.goto(f"{BASE}/models/mind", wait_until="networkidle")
        mp.wait_for_selector("text=Mind · Rivus", timeout=8000)
        mp.wait_for_timeout(400)
        assert_no_overflow(mp, "mobile-series")
        assert_emboss(mp, "mobile-series")
        series_help = mp.get_by_role("button", name="模型技术信息")
        check(series_help.count() >= 1, "series model card exposes a '?' technical info trigger")
        series_help.first.click()
        mp.wait_for_selector('[role="tooltip"]', timeout=2500)
        s_tip = mp.locator('[role="tooltip"]').inner_text()
        check("muse-rivus" in s_tip or "mind-" in s_tip or "输入模态" in s_tip, f"series tooltip carries model details: {s_tip[:140]}")
        series_help.first.click()
        mp.wait_for_timeout(150)
        check(mp.locator('[role="tooltip"]').count() == 0, "tap closes series tooltip")
        shot(mp, "m4-emboss-mobile-04-series-mind.jpg")

        mp.goto(f"{BASE}/login", wait_until="networkidle")
        mp.wait_for_timeout(400)
        assert_no_overflow(mp, "mobile-login")
        assert_emboss(mp, "mobile-login")
        field_default = read_style(mp.locator("#login-email"))
        check(field_default["outer"] == 0 and field_default["inset"], f"input must remain recessed on touch: {field_default['shadow'][:120]}")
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
        mp.locator("#register-email").fill("mobile-code@example.com")
        mp.get_by_role("button", name="发送验证码").click()
        mp.wait_for_timeout(500)
        check("秒后重新发送" in mp.locator("main").inner_text(), "register countdown visible on mobile")
        check("验证码已发送" in mp.locator("main").inner_text(), "register code sent notice on mobile")
        assert_emboss(mp, "mobile-register-code-sent")
        shot(mp, "m5-emboss-mobile-01-register.jpg")

        mp.goto(f"{BASE}/forgot-password", wait_until="networkidle")
        mp.wait_for_timeout(400)
        assert_no_overflow(mp, "mobile-forgot")
        assert_emboss(mp, "mobile-forgot")
        mp.locator("#forgot-email").fill("demo@sentiluna.dev")
        mp.get_by_role("button", name="发送验证码").click()
        mp.wait_for_timeout(500)
        forgot_text = mp.locator("main").inner_text()
        check("若邮箱存在" in forgot_text and "密码" in forgot_text, "forgot unified notice + password fields visible")
        assert_emboss(mp, "mobile-forgot-requested")
        shot(mp, "m5-emboss-mobile-02-forgot.jpg")

        # Mobile logged-in pages (demo user)
        print("[2] Mobile user pages", flush=True)
        login_demo(mp, 0)
        mp.goto(f"{BASE}/muse?from=legacy", wait_until="networkidle")
        mp.wait_for_timeout(650)
        check(mp.url.endswith("/studio/muse?from=legacy"), f"legacy /muse should redirect to /studio/muse: {mp.url}")

        # Non-Muse series studio: pending placeholder only, never Muse UI/results.
        mp.goto(f"{BASE}/studio/mirror", wait_until="networkidle")
        mp.wait_for_timeout(600)
        assert_no_overflow(mp, "mobile-studio-mirror")
        assert_emboss(mp, "mobile-studio-mirror")
        mirror_text = mp.locator("main").inner_text()
        check("Mirror 系列模型待接入" in mirror_text, f"Mirror studio should show pending placeholder: {mirror_text[:120]}")
        check("Muse" not in mirror_text, "Mirror studio must not fall through to Muse content")
        check(mp.locator("#turn-record-button").count() == 0, "Mirror placeholder must not expose Muse controls")
        check(mp.locator("main video").count() == 0, "Mirror placeholder must not render fake video")
        shot(mp, "m6-emboss-mobile-01-studio-mirror.jpg")

        mp.goto(f"{BASE}/studio/muse", wait_until="networkidle")
        mp.wait_for_timeout(700)
        assert_no_overflow(mp, "mobile-studio")
        assert_emboss(mp, "mobile-studio")
        assert_group_spacing(mp, '[data-testid="studio-mode-tabs"]', "mobile-studio-mode-tabs", axis="x", min_gap=12)
        assert_group_spacing(mp, '[data-testid="studio-dock-actions"]', "mobile-studio-dock-actions", axis="x", min_gap=12)
        # Long Studio help content: after re-measure/flip it must stay fully inside the 390x844 viewport.
        studio_help = mp.get_by_role("button", name="工作台说明").first
        studio_help.scroll_into_view_if_needed()
        studio_help.click()
        mp.wait_for_selector('[role="tooltip"]', timeout=2500)
        long_tip = mp.locator('[role="tooltip"]').bounding_box()
        check(long_tip is not None and long_tip["x"] >= 0 and long_tip["x"] + long_tip["width"] <= 391, f"long tooltip fits width: {long_tip}")
        check(long_tip["y"] >= 0 and long_tip["y"] + long_tip["height"] <= 845, f"long tooltip clamped vertically inside viewport: {long_tip}")
        studio_help.click()
        mp.wait_for_timeout(150)
        shot(mp, "m4-emboss-mobile-07-studio.jpg")

        mp.goto(f"{BASE}/muse/personas", wait_until="networkidle")
        mp.wait_for_timeout(500)
        assert_no_overflow(mp, "mobile-personas")
        assert_emboss(mp, "mobile-personas")
        shot(mp, "m4-emboss-mobile-08-personas.jpg")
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
        assert_group_spacing(mp, '[data-testid="modal-footer"]', "mobile-redeem-modal-footer", axis="y", min_gap=12)
        shot(mp, "m4-emboss-mobile-12-redeem-modal.jpg", full_page=False)
        mp.get_by_role("button", name="返回修改").click()
        mp.wait_for_timeout(250)

        mp.goto(f"{BASE}/account", wait_until="networkidle")
        mp.wait_for_timeout(650)
        assert_no_overflow(mp, "mobile-account")
        assert_emboss(mp, "mobile-account")
        account_text = mp.locator("main").inner_text()
        check("被发放的通行票" in account_text, "mobile account shows granted passes")
        check("SL-MUSE-GRNT-2XQ8-GRN7" in account_text, "mobile account shows account-mode plaintext")
        check("邮箱发放" in account_text and "已发送至 demo@sentiluna.dev" in account_text, "mobile account shows email-mode grant")
        check("我的通行票申请" in account_text and "已通过" in account_text and "已拒绝" in account_text, "mobile account shows application statuses")
        shot(mp, "m4-emboss-mobile-13-account.jpg")
        shot(mp, "m5-emboss-mobile-04-account.jpg")

        mp.goto(f"{BASE}/apply-pass", wait_until="networkidle")
        mp.wait_for_timeout(500)
        assert_no_overflow(mp, "mobile-apply-pass")
        assert_emboss(mp, "mobile-apply-pass")
        apply_text = mp.locator("main").inner_text()
        check("申请通行票" in apply_text and "我的申请" in apply_text, "mobile apply page rendered")
        check(mp.locator("#apply-contact-email").input_value() == "demo@sentiluna.dev", "apply contact email prefilled")
        shot(mp, "m5-emboss-mobile-03-apply-pass.jpg")

        mp.goto(f"{BASE}/settings", wait_until="networkidle")
        mp.wait_for_timeout(450)
        assert_no_overflow(mp, "mobile-settings")
        assert_emboss(mp, "mobile-settings")
        assert_group_spacing(mp, '[data-testid="settings-tabs"]', "mobile-settings-tabs", axis="x", min_gap=12, allow_scroll=True)
        shot(mp, "m4-emboss-mobile-14-settings.jpg")
        # §8.2 soft-choice: selected raised; unselected flat -> press raised (no inset).
        selected_choice = mp.locator("button.soft-choice[aria-pressed='true']").first
        selected_style = read_style(selected_choice)
        check(selected_style["outer"] == 0 and selected_style["inset"], "selected option should be inset on mobile (§9)")
        unselected_choice = mp.locator("button.soft-choice[aria-pressed='false']").first
        check(read_style(unselected_choice)["outer"] >= 2, "unselected option should be raised on mobile (§9)")
        block_clicks(mp)
        press_mobile_and_check(mp, unselected_choice, "mobile-choice")
        unblock_clicks(mp)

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
        assert_group_spacing(ap, '[data-testid="admin-nav"]', "mobile-admin-nav", axis="x", min_gap=12, allow_scroll=True)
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
        ap.keyboard.press("Escape")
        ap.wait_for_timeout(250)

        ap.goto(f"{BASE}/admin/pass-applications", wait_until="networkidle")
        ap.wait_for_selector("text=通行票申请审核", timeout=8000)
        ap.wait_for_timeout(600)
        assert_no_overflow(ap, "mobile-admin-applications")
        assert_emboss(ap, "mobile-admin-applications")
        assert_group_spacing(ap, '[data-testid="admin-app-filters"]', "mobile-admin-app-filters", axis="x", min_gap=12, allow_scroll=True)
        check("张同学" in ap.locator("main").inner_text(), "admin applications pending list shows seed applicant")
        shot(ap, "m5-emboss-mobile-05-admin-applications.jpg")
        ap.locator("article", has_text="张同学").get_by_role("button", name="通过并发放").click()
        ap.wait_for_selector("h2:has-text('通过申请并发放通行票')", timeout=4000)
        ap.wait_for_timeout(500)
        assert_emboss(ap, "mobile-admin-approve-modal")
        shot(ap, "m5-emboss-mobile-06-admin-approve-modal.jpg", full_page=False)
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
        assert_brand(dk, "mobile-home-dark")
        dk_footer_text = dk.locator("footer").inner_text()
        check("CUG刘袁缘课题组" in dk_footer_text, "dark zh footer must contain exact attribution CUG刘袁缘课题组")
        assert_footer_contacts(dk, "mobile-home-dark")
        shot(dk, "m4-emboss-mobile-18-home-dark.jpg")

        # Dark touch press stays flat -> raised (no inset).
        block_clicks(dk)
        press_mobile_and_check(dk, dk.locator("main .btn.btn-secondary").first, "dark-mobile-btn")
        unblock_clicks(dk)

        dk.goto(f"{BASE}/register", wait_until="networkidle")
        dk.wait_for_timeout(400)
        assert_no_overflow(dk, "dark-register")
        assert_emboss(dk, "dark-register")
        shot(dk, "m5-emboss-mobile-11-register-dark.jpg")

        dk.goto(f"{BASE}/forgot-password", wait_until="networkidle")
        dk.wait_for_timeout(400)
        assert_no_overflow(dk, "dark-forgot")
        assert_emboss(dk, "dark-forgot")
        dk.locator("#forgot-email").fill("demo@sentiluna.dev")
        dk.get_by_role("button", name="发送验证码").click()
        dk.wait_for_timeout(500)
        assert_emboss(dk, "dark-forgot-requested")
        shot(dk, "m5-emboss-mobile-12-forgot-dark.jpg")

        login_demo(dk, 0)
        dk.goto(f"{BASE}/studio/world", wait_until="networkidle")
        dk.wait_for_timeout(600)
        assert_no_overflow(dk, "dark-studio-world")
        assert_emboss(dk, "dark-studio-world")
        world_text = dk.locator("main").inner_text()
        check("World 系列模型待接入" in world_text, "World studio should show pending placeholder in dark theme")
        check("Muse" not in world_text, "World placeholder must not show Muse content")
        shot(dk, "m6-emboss-mobile-02-studio-world-dark.jpg")

        dk.goto(f"{BASE}/account", wait_until="networkidle")
        dk.wait_for_timeout(650)
        assert_no_overflow(dk, "dark-account")
        assert_emboss(dk, "dark-account")
        assert_pastel(dk, "dark-account", dark=True)
        check("被发放的通行票" in dk.locator("main").inner_text(), "dark account shows granted passes")
        shot(dk, "m4-emboss-mobile-19-account-dark.jpg")
        shot(dk, "m5-emboss-mobile-13-account-dark.jpg")

        dk.goto(f"{BASE}/apply-pass", wait_until="networkidle")
        dk.wait_for_timeout(500)
        assert_no_overflow(dk, "dark-apply-pass")
        assert_emboss(dk, "dark-apply-pass")
        shot(dk, "m5-emboss-mobile-14-apply-dark.jpg")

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
        da.goto(f"{BASE}/admin/pass-applications", wait_until="networkidle")
        da.wait_for_selector("text=通行票申请审核", timeout=8000)
        da.wait_for_timeout(600)
        assert_no_overflow(da, "dark-admin-applications")
        assert_emboss(da, "dark-admin-applications")
        shot(da, "m5-emboss-mobile-15-admin-applications-dark.jpg")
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
