# M6 里程碑质量门禁审查报告（MUSE-M6-02 + MUSE-M6-01）

- 结论：**APPROVE（M6 后端 + 前端全量审查通过；可交 Muse-captain 做最终上线验收与部署）**
- 审查人：Muse-PR
- 日期：2026-12-28
- 审查范围：
  - 契约 v0.4.0：`337cbdf`（draft）→ `42d6f29`（冻结，captain 批准 `docs/decisions/M6-01-contract-freeze-v040.md`；预审 `reviews/M6-01-contract-preview.md`）
  - Muse-back：`156c41e`（`backend/`，报告 `backend/reports/M6-back.md`）→ 详见 `reviews/M6-back-review.md`
  - Muse-front：`b52f3ae`（`frontend/`，报告 `frontend/reports/M6-front.md`）
  - 设计要求：`docs/design/soft-emboss-design.md` §9（按钮两态）+ §10（hover 光感）+ §6/§7/§8 回归；主域 `https://sentiluna.linkling.cn`（`d7aa6c2`）

## 1. 独立验证汇总

```text
backend:  backend/.venv/Scripts/python.exe -m pytest -o addopts="" -q -> 146 passed
          alembic current (tunnel MySQL 5.7.44) -> 20261227_0004 (head)（无新迁移）
          backend/tests/test_contracts.py -> 7 passed
frontend: npx tsc --noEmit -> 0 错；npx vitest run -> 12 files / 45 passed；npm run build -> exit 0
clean:    临时移走 .env.local build -> NO_MOCK（无 demo 数据/演示票号）、含 /api/v1、无 127.0.0.1/18090/18091/muse.linkling.cn
QA:       独立运行 soft_emboss_screens.py（with_server.py + dev:mock）-> SOFT EMBOSS QA PASSED
          （M4/M5/M6 浅/深 390x844 截图 + §9 active 两态 / §10 hover 亮度+3-4% + 3 径向光斑 4.2s 漂移 /
           reduced-motion / 触屏不触发 / /studio/:series 路由 / 非 Muse 占位 / 品牌/footer/联系方式）
```

## 2. M6 后端（156c41e + 契约 42d6f29）核对

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 契约 v0.4.0 冻结与字段 | PASS | `42d6f29` 升 `0.4.0`、CHANGELOG 记录 canary 统一策略与校验顺序；`SessionCreateRequest.model_version_id` 可选可空 UUID；`SessionCreated.model_version_id` 必填回显 UUID；未知模型 404 `MODEL_NOT_FOUND`、非上线 403 `MODEL_NOT_AVAILABLE`、mock 503 `MODEL_UNAVAILABLE` 一致 |
| 默认兼容 / 路由 | PASS | 缺省/null/显式 Muse 三种方式均路由 `muse-rivus` 并回显；单测 6 个新用例（`test_m6_platform.py`）覆盖；`/models` 5 系列 `series_slug`/`model_key` 准确 |
| 校验顺序 | PASS | 归属 → cascade → 底档授权（`CONSENT_NOT_VERIFIED` 先于模型）→ 404 → 403 → mock 503 → 资格/配额 → delivery → bridge；mock 503 不落库、不调 bridge、不扣配额（单测断言） |
| canary 统一 | PASS | 非 admin `/sessions` 403 `MODEL_NOT_AVAILABLE` + `/models` `can_use_now=false`/`required_action=coming_soon`；admin 可预览（draft/internal/canary/maintenance，archived 403）；`evaluate_model_access` 与 `resolve_session_model` 同步；单测覆盖 |
| mock 系列清晰提示 | PASS | mirror/mind/sense/world mock（admin 亦）→ 503 `MODEL_UNAVAILABLE`，message 含 mock placeholder 与请使用 Muse voice_direct；前端按此显示「{series} 系列模型待接入」 |
| 主域名 invite_url | PASS | `public_web_base_url` 默认 `https://sentiluna.linkling.cn`；单测 `invite_url == https://sentiluna.linkling.cn/redeem?pass=...`；`.env.example`/deploy 脚本主域已由 captain 更新 |
| 目录/安全/回归 | PASS | `156c41e` 仅 backend、`42d6f29` 仅 contracts；无密钥/大文件；M1–M5 全部 146 tests 通过 |

## 3. M6 前端（b52f3ae）核对

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 平台化品牌 | PASS | `index.html` title `Sentiluna`；SiteHeader 品牌 `Sentiluna` 链接 `/`；SiteFooter 底栏 `Sentiluna · 非商业科研预览`；`home.footerDesc` 中英均为 Sentiluna 模型门户（保留 CUG/非商业声明与「CUG刘袁缘课题组」署名）；无旧 muse 主域硬编码（clean build 无 `muse.linkling.cn`） |
| 路由 `/studio/:series` 与 `/muse` 兼容 | PASS | `App.tsx`：`/studio/:series` 由 `ProtectedRoute` 保护；`/muse` 为 `MuseRedirect` → `/studio/muse` 且保留 `location.search`/`location.hash`；`StudioPage` 非法 series 显示 NotFound；`/muse/personas*` 保留；`ModelAction` 按 `model.series_slug` 跳 `studioPath`，`required_action=coming_soon/draft/internal/archived` 禁用按钮（canary 不误跳） |
| Studio 按所选模型创建会话 | PASS | `StudioPage` 从 `/models` 过滤 `series_slug`，优先非 pending 模型；`selectedModel` 为当前系列模型；`api.sessions.create({..., model_version_id: selectedModel.id})`（实时与 turn-mp4 两处）；`types.ts` `SessionResource` 已补必填 `model_version_id` |
| 非 Muse 占位不串系列/不伪造 | PASS | `isStudioSeriesPending(model)`（无模型 / `is_mock` / `adapter_type=mock`）；`seriesPending` 时渲染 `{series} 系列模型待接入` 占位页（系列色 Mood Orb/SeriesChip、模型版本、查看系列/返回首页按钮），不加载 personas、不连接 WS、不调用 `/sessions` 或 turn-mp4；`seriesPending` gate 在 `handleConnect` / `handleGenerate` 均生效；单测 `platform.test.ts` 覆盖 |
| §9 按钮两态 | PASS | `index.css`：`.btn`/`.soft-raised`/`.soft-tab`/`.soft-choice`/`.btn-primary` 等默认凸起（raised shadow/bg），`:active`/选中转凹陷（inset shadow/quote bg，`.btn-primary` 用 `--emboss-ink-inset-shadow`）；全站无 hover `translateY`/悬停增强阴影（grep `translateY` 仅保留 dialog/drawer/orb 等页面动画，不在控件 hover）；无凸→凹→凸形态过渡；选中/按下保持凹陷；字段 `.field` 仍为凹陷材质；focus 柔光环、forced-colors、reduced-motion 保留 |
| §10 hover 光感 | PASS | 仅 `@media (hover: hover) and (pointer: fine)` 的 `:hover` 规则：`filter: brightness(var(--emboss-hover-brightness))`（浅 1.03 / 深 1.04）+ `::after` 低透明 sheen + `::before` 3 个半透明径向高光 `emboss-water-drift 4.2s`（±4–5px 位移、scale 1.02），不改形态/不位移控件；`pointer-events:none`；仅 `hover:hover+pointer:fine`（触屏不触发）；`prefers-reduced-motion` 关闭 `::before` 动画与 opacity 仅保留亮度/sheen；独立 QA 脚本断言通过 |
| 移动端 390×844 | PASS | `@media (max-width:767px)` 阴影缩小、`.btn/.btn-sm/.btn-icon` ≥44px、字段 16px、安全区/100dvh 保留；`soft_emboss_screens.py` 独立运行 SOFT EMBOSS QA PASSED（M6 浅/深色页面、§9/§10 断言、无横溢/触控尺寸） |
| 既有规范回归 | PASS | §6 多层浮雕配方/无 border/无 backdrop-filter、§7 淡彩胶囊（released 青/Free 黄/pass 粉）、CTA 墨白、墨色仅拒绝、对比度、footer「CUG刘袁缘课题组」+ 联系人（mailto/tel/GitHub noopener）；无 emoji/无旧 chip 类/文案去 AI 腔/通行票无「码」 |
| 工程/安全/目录 | PASS | `tsc` 0、`vitest` 12 文件 45 passed、build + clean build 无 Mock/无硬编码；提交仅 `frontend/` 26 文件；无 `.env.local`/截图/构建产物入库；无密钥字面量；同源相对路径，不直连 18090/18091 |

## 4. 非阻塞建议 / 部署注意（P2）

1. **本地/服务器 M2 bridge 配置**：本地 `.env` 的 `MODEL_BRIDGE_BASE_URL` 仍为 `18091`（ASR），Muse 真实会话创建在当前本地环境会 503 `MODEL_UNAVAILABLE`；部署需按 M2 报告将 `MODEL_BRIDGE_BASE_URL` 设为 `18092`、`MODEL_ASR_BASE_URL=18091`，并确认 18092 bridge ready。
2. **mock/bridge 同用 `MODEL_UNAVAILABLE`**：前端已按系列 pending 提前显示「{系列} 模型待接入」；若后端在 Muse 上也返回 503（bridge 未就绪），前端统一展示「模型服务待接入」，不伪造结果（符合契约）。可考虑后续区分 message（非必须）。
3. **`StudioPage` 未知 series 路由**：`/studio/<未知>` 在登录后显示 NotFound；未登录先经 ProtectedRoute 跳登录——可接受；如需更直接可加公开 404。
4. **M6 真机验收**：前端 m6/m0/m4/m5/m2_turn smoke 与后端 146 tests 通过；真实 turn-mp4 生成仍依赖 2×3090 bridge 上线后在 18092 联调验收（不属于本轮前端/后端代码缺陷）。

## 5. 最终结论

**M6（后端 156c41e + 前端 b52f3ae + 契约 v0.4.0）APPROVE**，可交 Muse-captain 完成最终上线验收与部署（建议部署前核对服务器 `PUBLIC_WEB_BASE_URL=https://sentiluna.linkling.cn`、旧 `muse.linkling.cn` 301、`MODEL_*_BASE_URL`、`EMAIL_SENDER=smtp` 等环境配置）。报告归档：`reviews/M6-back-review.md`、`reviews/M6-01-contract-preview.md`、`reviews/M6-pr-checklist.md`、本文件。

## 6. rev.2 追加复核（M6-03 + M6-04，commit `5b37a53`，2026-12-28）

- 结论：**APPROVE（§11 hover 简化 + §12 外阴影全包对称验收通过；M6 最终结论维持 APPROVE）**
- 独立验证：`npx tsc --noEmit` 0 错；`npx vitest run` 12 文件 **45 passed**；`npm run build` exit 0；无 `.env.local` clean build -> `NO_MOCK`、无本地主机/旧域名硬编码；独立运行 `soft_emboss_screens.py`（`with_server.py` + `dev:mock`）→ **SOFT EMBOSS QA PASSED**（含 box-shadow 四边覆盖/居中多层断言、hover 仅亮度、触屏两态）。
- 提交范围：`5b37a53` 仅 `frontend/` 5 文件（`src/index.css` + 脚本/README/报告），无依赖/密钥/构建产物入库。

### 6.1 §11（取消水流，hover 仅整体变亮）核对

| 项 | 结果 | 证据 |
| --- | --- | --- |
| 删除 sheen/光斑/漂移/@keyframes/变量 | PASS | `src/` 无 `emboss-water-*`、`--emboss-water`、`@keyframes emboss-water-drift`、hover `::before/::after` 光斑规则（仅剩两处注释说明，无代码）；hover 选择器仅一条 `@media (hover: hover) and (pointer: fine)` 规则 |
| hover 仅亮度 | PASS | 唯一 hover 规则：`:hover { filter: brightness(var(--emboss-hover-brightness)); }`；`--emboss-hover-brightness` 浅 `1.03` / 深 `1.04`；`.btn/.soft-raised/.soft-tab/.soft-choice/button.chip/a.chip` 均 `transition` 含 filter/brightness 约 160ms；无位移/形态变化/阴影增强 |
| 触屏与 reduced-motion | PASS | hover 仅在 `hover:hover+pointer:fine`；触屏不触发；`prefers-reduced-motion` 下原有全局 `transition-duration: 0.001ms`，亮度保留（无漂移动画）；两态（默认凸起 / `:active`·选中凹陷）与 focus 柔光环不变 |

### 6.2 §12（外阴影全包对称）核对

| 项 | 结果 | 证据 |
| --- | --- | --- |
| 新增居中全向 ambient tokens | PASS | `:root` 新增 `--emboss-ambient-1/2/3`（浅 `rgba(20,24,38,.10/.08/.06)`、深 `rgba(0,0,0,.40/.28/.22)`）；`--emboss-raised-shadow` = `0 0 6px ambient1, 0 0 16px ambient2, 0 2px 4px ambient3, inset 1px 1px light, inset -2px -2px dark`；`--emboss-chip-shadow`、`--emboss-inset-shadow`（`inset 0 0 5px` + 双向 inset 4/3px）、`--emboss-inset-deep-shadow`、`--emboss-card-shadow`、`--emboss-float-shadow`、`--emboss-disabled-shadow`、`--emboss-ink-inset-shadow` 均为居中全向 + 双向 inset |
| 旧单侧偏移清除 | PASS | 全站无 `6px 6px` / `4px 4px 10px` / `-4px -4px 10px` 单侧外阴影（grep/QA 断言）；`.chip-tint-*`（浅/深/移动）、`.chip-reject`（浅/深/移动）、`.stage-chip` 全部改 `0 0 4-6px` + `0 0 9-12px` + 居中 `0 1-2px 2-3px` 多层外阴影 + 双向 inset；移动端 `--emboss-raised/chip/card/float-shadow` 同步缩小保持居中对称；`.soft-screen` 为视频舞台容器（非控件）保留克制外阴影，可接受 |
| 视觉与既有规范回归 | PASS | §9 两态、§7 淡彩/墨色拒绝/CTA、§8 容器平面、§6 无 border/无 backdrop-filter、§7 对比度与 footer 署名、品牌/路由/非 Muse 占位均未回退；QA 脚本独立 PASS |

### 6.3 低优提示

- `frontend/src/index.css:461,771` 注释仍提及旧 "§10 water-light sheen" / "slow water-light sheen"（无实际代码），建议后续清理注释避免误导；不阻塞。
