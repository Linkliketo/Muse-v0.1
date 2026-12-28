# MUSE-M6-03 交付报告：Hover 简化——仅整体平滑变亮（§11 覆盖 §10）

- 任务：`MUSE-M6-03`（P0 UX，用户第四轮反馈：取消水流/漂移光斑，hover 仅整体平滑变亮）
- 负责角色：Muse-front
- 修改范围：仅 `frontend/`（`src/index.css`、`scripts/soft_emboss_screens.py`、`README.md`、本报告）
- 设计基线：`docs/design/soft-emboss-design.md` §11（覆盖 §10；§9 两态保留）

## 1. 变更内容

- `src/index.css`：
  - 删除 §10 全部实现：`--emboss-hover-sheen`、`--emboss-water-1/2/3` 深浅色变量、控件 `::before` 三径向光斑、`::after` sheen 遮罩、`@keyframes emboss-water-drift` 及 hover 伪元素 opacity/animation 规则、`position/isolation/overflow` 悬浮层包裹规则，以及 `prefers-reduced-motion` 中对应伪元素规则。
  - 保留 §9 两态：凸起（默认/未选中/松开）与凹陷（`:active`/选中/已切换），无位移、无形态阴影增强，按钮按下/选中为 inset。
  - §11 hover 简化：仅保留 `@media (hover: hover) and (pointer: fine)` 下对未按下/未选中可点击控件应用 `filter: brightness(var(--emboss-hover-brightness))`（浅色 `1.03`、深色 `1.04`，约 +3–4%）；`.btn`/`.soft-tab`/`.soft-choice`/`.soft-raised`/`button.chip`/`a.chip` 使用 `transition: filter 160ms ease` 平滑变亮（120–180ms 区间）。
  - 不位移、不改凸起/凹陷形态、不增强形态阴影；触屏不触发 hover；`prefers-reduced-motion` 仅保留亮度变化（全局过渡降至近瞬时）。
- `scripts/soft_emboss_screens.py`：
  - 静态断言改为：存在 `@media (hover: hover) and (pointer: fine)` 与 `--emboss-hover-brightness: 1.03`/`1.04`；不存在 `emboss-water-drift`、`--emboss-water-`、`emboss-hover-sheen`、`radial-gradient(circle at 20% 26%`、`translateY(-1px)`、`emboss-raised-hover-shadow)`；不存在裸 `@media (hover: hover) {`。
  - 桌面 hover / reduced-motion hover / 触屏 active 断言改为：`filter` 为 `brightness(1.03)` 或 `brightness(1.04)`；`::before` 与 `::after` 的 `content` 均为 `none` 且无漂移动画；元素 `transform: none`、`box-shadow` 与默认凸起完全一致（不改形态）；触屏 active 保持凸起→凹陷→凸起、无 hover 伪元素/亮度。
  - 继续生成 `m6-emboss-desktop-hover.jpg`（仅整体变亮效果）及既有 390×844 浅/深色全套截图。

## 2. 验证结果

- `npx tsc --noEmit`：零报错。
- `npm test`：12 文件 / 45 条通过（与 M6-01 相同）。
- `npm run build`：通过；clean build（无 `.env.local`）通过：无 mock、无硬编码、无旧品牌、title `Sentiluna`、CSS 含 1.03/1.04 亮度且不含 water-drift/water/shen 变量与 translateY。
- `scripts/soft_emboss_screens.py`（`npm run dev:mock`）：`SOFT EMBOSS QA PASSED`（静态 + 桌面 hover + reduced-motion + 触屏 active 断言全部通过）。
- 回归：`m0_smoke.py`、`m4_smoke.py`、`m5_smoke.py`、`m2_turn_smoke.py` 均保持通过（本次仅 hover 样式简化，未改动布局/交互逻辑）。

## 3. 说明

- §11 已覆盖 §10：全站 hover 为控件整体轻微平滑变亮，无 sheen/流动光斑/径向光斑/漂移动画/伪元素层/位移；静止与移动端仍只有凸起/凹陷两态。
- 截图 `m6-emboss-desktop-hover.jpg` 及既有 `m4-emboss-*`/`m5-emboss-*`/`m6-emboss-mobile-*` 位于本地 `reports/screenshots/`（根 `.gitignore` 忽略 `*.jpg`，可由脚本复现）。
