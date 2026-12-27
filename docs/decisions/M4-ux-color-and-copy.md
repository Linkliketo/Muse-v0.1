# 决策记录：前端状态色与文案风格整改（用户直接反馈，2026-12-27）

- 来源：人类用户直接反馈，优先级高于既有页面实现
- 执行人：Muse-front（M4 中一并完成，作为 M4 验收项）

## 1. 颜色：禁止红/绿等“通行/禁止”语义色

- 现状问题：`frontend/src/index.css` 中的 `.chip-green` / `.chip-red`（以及 `.chip-amber`）被用于状态与“可体验”标识；如 `ModelBadges.tsx` 的 `trial/released -> chip-green`、`AccessChip` 的 `free -> chip-green`，`AccountPage.tsx`/`StudioPage.tsx`/`VoiceConsentPage.tsx`/`PersonasPage.tsx` 多处 `chip-green`/`chip-red`/`chip-amber`。
- 用户要求：
  1. “体验开放”“Free · 免费体验”等区域不要用绿色表示上线/可体验、不要用红色表示不可用；**即使不是表示可用性，也不要使用红、绿这类颜色**。
  2. 状态区分改用**单色墨白体系**（浅色主题墨色/次级文字 + `bg-subtle` 或发丝边框；深色主题月光白/次级文字），通过文案、字重、细线边框、小圆点形状区分，不靠红绿。可保留 5 系列定稿马卡龙色仅用于系列身份/光球，但饱和度要低、文字对比要克制。
  3. 首页 hero 标签「Muse 首发 · 语音直通数字人对话」当前用 `chip-rose`（深玫红文字 `#9a3d62`），用户觉得“颜色太深”。改为浅色柔和底（如 Muse 系列色 `#FCE5EF` 12%–14% 底）+ 墨色/月色文字（`text-primary`/`text-secondary`），深色主题用低饱和浅粉文字或中性底色，禁止深色高饱和。
  4. 全站排查 `chip-green` / `chip-red` / `chip-amber` / `text-red-*` / `text-green-*` / `bg-red-*` / `bg-green-*` 及类似语义色（含 `index.css` 的 `.chip-green/.chip-red/.chip-amber` 定义本身可保留但不得在 UI 使用，或直接改为中性色 token），管理端、账户页、授权核验页、工作室、个人中心统一。

## 2. 文案：禁止“不是……而是/是……”的 AI 腔句式

- 已发现：`frontend/src/lib/i18n/translations.ts:107` `home.demoTitle`: 「不是文字接龙，是声音直达表情」；英文 `:773` `Not a text relay — voice straight to expression`。
- 用户要求：改为直接正面陈述，例如中文「声音直达，表情随声而生」/ 英文 `Voice straight through, expression follows`（Muse-front 可优化措辞，但不得再用“不是…而是/是…”结构）。
- 全站（zh-CN 与 en-US）排查类似对举否定句式，一并清理。`admin.forbiddenDesc` 中“当前账号不是 admin”属功能性说明，可保留或改写为“仅管理员可访问”。

## 验收

Muse-PR 与 captain 在 M4 复审时检查：全站无红/绿语义色状态 chip；hero 标签低饱和；无“不是…是/而是…”文案。
