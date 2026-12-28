# MUSE-M6-04 交付报告：外阴影全包对称（§12）+ M6-03 移除水流动效（§11）

- 任务：`MUSE-M6-04`（P0 UX，用户第五轮反馈：导航胶囊外阴影单侧偏移）并一并完成 `MUSE-M6-03`（§11 hover 简化）
- 负责角色：Muse-front
- 修改范围：仅 `frontend/`（`src/index.css`、`scripts/soft_emboss_screens.py`、`README.md`、`reports/M6-03-front.md`、本报告）
- 设计基线：`docs/design/soft-emboss-design.md` §12（外阴影全包对称，覆盖 §2/§8 单侧偏移）+ §11（hover 仅整体变亮，覆盖 §10）

## 1. 变更内容

### 1.1 §12 外阴影全包且对称

- `src/index.css` 新增对称环境阴影 token：
  - 浅色 `--emboss-ambient-1/2/3: rgba(20,24,38,0.10/0.08/0.06)`；
  - 深色 `--emboss-ambient-1/2/3: rgba(0,0,0,0.40/0.28/0.22)`。
- 凸起控件阴影改为居中全向多层 + 内侧压膜高光/内阴影，不再使用单侧大偏移：
  - `--emboss-raised-shadow`: `0 0 6px ambient-1, 0 0 16px ambient-2, 0 2px 4px ambient-3, inset 1px 1px 1px light, inset -2px -2px 4px dark`（`.btn` 全变体、`.soft-raised`、`.btn-primary` 等）。
  - `--emboss-chip-shadow`: `0 0 5px ambient-1, 0 0 12px ambient-2, 0 1px 3px ambient-3, inset ...`（`.chip`、`.soft-chip`、`.soft-tab`、`.soft-choice` 未选中/默认、`.chip-muse` 等）。
  - `.chip-tint-*`（蓝/粉/紫/青/黄淡彩）：同色系居中全向阴影 `0 0 5px / 0 0 12px / 0 1px 3px` + 内高光，保持淡彩材质同时四边全包。
  - `.chip-reject`：居中墨色环境阴影 `0 0 5px / 0 0 12px / 0 1px 3px` + 内高光。
  - `.stage-chip`：改为 `0 0 4px` + `0 0 10px` 居中阴影。
  - 卡片/浮层 token 同步改为居中对称（当前容器 `.glass-card/.card-hairline/.soft-flat/.soft-float` 仍为 `box-shadow:none` 平面，无外阴影）。
  - 删除未使用的 `--emboss-raised-hover-shadow`。
- 凹陷控件内阴影四周完整：
  - `--emboss-inset-shadow`: `inset 0 0 5px ambient-1, inset 4px 4px 10px dark, inset -3px -3px 8px light`；
  - `--emboss-inset-deep-shadow`、`--emboss-disabled-shadow`、`--emboss-ink-inset-shadow`（浅/深）均增加居中 `inset 0 0 ...` 环境内阴影，保留双向内阴影；输入框 `.field`、选中 Tab/选项、按下按钮、开关/复选均四周完整包裹。
- 移动端 `@media (max-width: 767px)` 阴影扩散按比例缩小（raised `0 0 5px/12px`，chip `0 0 4px/10px`，tint/reject 同步），仍保持居中对称四边覆盖。
- 阴影范围克制：环境模糊 5–16px、低透明，不形成大面积黑影。

### 1.2 §11 移除水流动效（M6-03）

- 已删除 §10 全部实现：`--emboss-hover-sheen`、`--emboss-water-1/2/3`、控件 `::before` 径向光斑、`::after` sheen、`@keyframes emboss-water-drift`、相关伪元素/动画规则及 reduced-motion 伪元素规则。
- 保留 §11 简化 hover：仅在 `@media (hover: hover) and (pointer: fine)` 下对未按下/未选中的可点击控件应用 `filter: brightness(var(--emboss-hover-brightness))`（浅色 1.03 / 深色 1.04，约 +3–4%），`.btn`/`.soft-tab`/`.soft-choice`/`.soft-raised`/可点击 chip 用 `transition: filter 160ms ease` 平滑变亮；无位移、无凹凸形态变化、无额外层/动画；触屏不触发；`prefers-reduced-motion` 仅保留亮度（全局过渡降为瞬时）。
- §9 两态保留：凸起（默认/未选中/松开）与凹陷（`:active`/选中/已切换）；focus 柔光环保留。

## 2. 验证结果

- `src/index.css` 审计：无 `6px 6px 14px`、`3px 3px 8px`、`2px 2px 7px`、`2px 2px 6px`、`3px 4px 10px`、`8px 10px 26px`、`5px 7px 18px`、`emboss-raised-hover-shadow`；无 `emboss-water-drift`/`--emboss-water-`/`emboss-hover-sheen`/`translateY(-1px)`。
- `npx tsc --noEmit`：零报错；`npm test`：12 文件 / 45 条通过。
- `npm run build` 通过；clean build（无 `.env.local`）通过：标题 `Sentiluna`、含 `/api/v1`、`/studio/`、`model_version_id`、亮度 1.03/1.04，无 water drift/water 变量/sheen 变量/`translateY(-1px)`、无 mock/无硬编码。
- `scripts/soft_emboss_screens.py`（`npm run dev:mock`）：`SOFT EMBOSS QA PASSED`：
  - 新增阴影解析断言 `assert_outer_shadow_symmetric`：每个凸起控件（`.btn`/`.chip`/Tab/选项/淡彩胶囊/拒绝胶囊）至少 2 层居中 `0 0` 外阴影，所有外阴影层水平偏移为 0、纵向偏移 ≤2px、模糊>0，四边完整覆盖；
  - 新增 `assert_inset_shadow_complete`：凹陷控件（输入框、选中 Tab/选项、按下按钮）含居中 `inset 0 0` + 正向/负向内阴影，四周完整；外阴影若有必须对称；
  - 桌面 hover / reduced-motion / 触屏 active 断言保持：hover 仅 `brightness(1.03/1.04)`、无伪元素/漂移动画/位移/形态阴影变化，触屏无 hover；
  - 390×844 浅/深色全套截图重新生成，包括 `m6-emboss-desktop-hover.jpg`、`m6-emboss-mobile-01-studio-mirror.jpg`、`m6-emboss-mobile-02-studio-world-dark.jpg` 与 `m4-emboss-*`/`m5-emboss-*`。
- 回归：`m0_smoke.py`、`m4_smoke.py`、`m5_smoke.py`、`m2_turn_smoke.py` 全部 PASS（阴影/hover 样式变更未影响功能流程）。

## 3. 说明

- 导航胶囊（模型系列 / Studio 工作台 / 输入通行票）与全站按钮/标签/Tab/选项现均为四边全包对称外阴影，右下与左上均有柔和阴影，无单侧偏移。
- 外高光/内高光/右下内阴影仍保留用于压膜质感；外轮廓投影本身已居中全向覆盖。
- 截图位于 `reports/screenshots/`（根 `.gitignore` 忽略 `*.jpg`，可由 `scripts/soft_emboss_screens.py` 复现）。
