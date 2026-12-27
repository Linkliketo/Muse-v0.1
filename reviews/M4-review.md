# M4 里程碑质量门禁审查报告（MUSE-M4-03）

- 结论：**APPROVE（rev.3 / M4-07 §8 复验通过：容器全平面、首页系列条去除浮雕槽、移动端平→凸无凹陷、桌面保留按下凹陷；连同 rev.2 的 M4-06 §6/§7 与 P1/P2 修复均通过，可部署上线）**
- 审查人：Muse-PR
- 日期：2026-12-27
- 审查范围：
  - Muse-back：`c7bcc63` + `752066f` → **APPROVE**（详见 `reviews/M4-01-review.md`，106 unit + 11 真实隧道 e2e passed）
  - Muse-front：`f849ece` → `71f982d`（P1 修复 + M4-06 §6/§7）→ `5f2a496`（M4-07 §8）→ **APPROVE（rev.3）**
- 独立验证（rev.2）：`npx tsc --noEmit` 0 错；`npx vitest run` → 8 文件 **35 passed**；`npm run build` exit 0；临时移走 `.env.local` clean build exit 0（dist 无 Mock 演示数据/演示票号，含 `/api/v1`，无 `127.0.0.1/18090/18091`）；独立运行 `scripts/soft_emboss_screens.py`（经 `with_server.py` + `dev:mock`）→ **SOFT EMBOSS QA PASSED**（22 张 390×844 浅/深截图断言）；真实 8000 实测前端请求形状涌浪票 201、潮汐票 201、列表 `status=unused`、`GET /admin/passes?status=unused` 200；提交 `71f982d` 仅 `frontend/` 33 文件，无密钥/构建产物入库。

## 0. rev.3 复核（commit `5f2a496`，M4-07 / §8 浮雕作用范围与移动端按压）

- 独立验证：`npx tsc --noEmit` 0 错；`npx vitest run` → 8 文件 **35 passed**；`npm run build` exit 0；临时移走 `.env.local` clean build exit 0（`NO_MOCK`、含 `/api/v1`、无本地主机硬编码）；独立运行 `scripts/soft_emboss_screens.py`（`with_server.py` + `dev:mock`）→ **SOFT EMBOSS QA PASSED**（24 张 390×844 浅/深截图 + 触屏按压态 + 桌面 home）；提交仅 `frontend/` 17 文件。
- **§8.1 浮雕作用范围：PASS**
  - `.soft-flat/.soft-float/.glass-card/.card-hairline/.soft-screen/.soft-ink` 全部 `box-shadow: none`（容器/卡片/弹窗外壳/面板平面）；`.soft-tab-slot` CSS 仅保留 legacy 平定义且 markup 已无引用（`grep src` 无 TSX 使用）；TSX 中容器/头像/步骤/代码块不再使用 `soft-inset`（`soft-inset` 仅用于 `.field`/输入类材质与脚本探针）。
  - `HomePage.tsx` `role="tablist"` 容器为 `tab-scroll no-scrollbar` 平面（无 `soft-tab-slot`/无阴影），未选中 `.soft-tab` 平面透明纯文字 + 系列色点（`aria-selected=false` 无阴影），选中态 `.soft-tab[aria-selected=true]` 轻凸（`--emboss-chip-shadow`）。
  - 脚本断言：所有页面 `flatContainers` 计数 >0、容器 0 边框/0 毛玻璃/无阴影；tablist 无槽阴影；未选中 Tab flat、选中 raised。
- **§8.2 按压规则：PASS**
  - 触屏/窄屏（base 规则，命中 hover:none / pointer:coarse / ≤767px）：`.soft-raised` / `.soft-tab` / `.soft-choice` / `.btn` / 可点击 `button.chip,a.chip` 默认 `background: --emboss-flat-bg; box-shadow: none`（平面）；`:active`/选中直接 `--emboss-raised-bg` + `--emboss-raised-shadow`，`transition-duration: 140ms`，`transform: none`，**无 inset**；输入 `.field` 保持 `--emboss-inset-shadow`。
  - 桌面（唯一 `@media (hover: hover) and (pointer: fine) and (min-width: 768px)`，全站无裸 hover 规则）：`.btn`/`.soft-raised`/`.soft-choice`/可点击 chip 恢复默认凸起 → hover 轻抬 → `:active` 转 `--emboss-inset-shadow`（80ms）→ 松开回凸起；`.soft-tab` 未选中平面 → hover 凸起 → 按下 inset → 松开回平面/选中凸起；`.soft-switch-thumb` 桌面按压转 inset、触屏保持 raised。
  - 脚本实测：`touch press ok [mobile-btn/tab]: default flat -> active outer=2 transform=none dur=0.14s -> release flat`；桌面 press 断言 outer=0 + inset；`field focus` 柔光环 + 无 border/outline；`.soft-checkbox`/`.soft-switch-track` 凹陷材质保留。
- **回归保持**：§6 多层体积配方/左上光源/无 border/无 backdrop-filter、§7 淡彩色彩与对比度（脚本 pastel open/free/series/reject 浅深全部 ≥4.5）、footer `CUG刘袁缘课题组`、无 emoji/无旧色类/文案无「码」均未回退。
- 结论：**M4-07 §8 通过；`reviews/M4-review.md` 更新为 rev.3 最终 APPROVE（commit 见提交记录）**。

## 0.1 rev.2 复核（commit `71f982d`，2026-12-27）

### 0.1 上轮 P1/P2 复验：全部关闭

| 项 | 结果 | 证据 |
| --- | --- | --- |
| P1-1 `quota_config.max_concurrency` | **已修复** | `AdminPassesPage.tsx:113` `quotaConfig = { daily_turns, daily_video_seconds, max_concurrency: maxConcurrency }`；真实 8000 用同形状请求：涌浪票（有限额度）→ **201**、潮汐票（unlimited）→ **201**；Mock 与测试同步三键校验 |
| P1-2 `PassStatus` 枚举 | **已修复** | `types.ts:203` `PassStatus = 'unused' \| 'partial' \| 'used' \| 'revoked' \| 'expired'`；`translations.ts:683/1438` 新增 `adminPasses.status.unused`（未使用/Unused）；筛选选项/渲染/Mock 同步；真实 8000：新票列表 `['unused']`，`GET /admin/passes?status=unused` → **200**（旧 `active` 筛选为 422） |
| P2-1 Idempotency-Key 回退 | 已修复 | `pass.ts:17-39` `uuidV4FromBytes`（`crypto.getRandomValues` + v4 位修改），无 `randomUUID` 也生成合规 UUID |
| P2-2 CSV 公式注入 | 已修复 | `pass.ts:83-89` 对 `= + - @ \t \r` 开头单元格加 `'` 前缀 + 引号转义 |
| P2-3 restricted model 目标 | 已修复 | `AdminPassesPage.tsx:650` 支持选择 `model:<model_key>` 目标 |
| P2-4 404 文案 | 已修复 | `RedeemPage.tsx:71-73` `RESOURCE_NOT_FOUND`/`HTTP_404`/`PASS_NOT_FOUND` 统一映射 `PASS_NOT_FOUND` 文案 |
| P2-5 1–100 文案 | 已修复 | `translations.ts:717/1472` 中英「每张可激活人数需为 1–100 的整数」 |

### 0.2 M4-06 §6 软质压膜浮雕验收：通过

- **无 border 轮廓**：`index.css` 控件规则 `.soft-*/.btn/.field/.chip/.soft-switch/.soft-checkbox` 均 `border: 0 !important`；`src/` TSX 无 `border` 轮廓类；`soft_emboss_screens.py` 计算样式断言 home/series/login/register/studio/personas/consent/redeem/account/settings/admin models/admin passes/modal 等页面 `badBorders=[]`。
- **无玻璃拟态**：`src/` 仅出现 `backdrop-filter: none !important`，无其他 `backdrop-filter`；脚本断言 `allBackdrop=[]`。
- **多层体积配方**：`:root`/`.dark` 定义 `--emboss-surface/-hover`、`--emboss-shadow-dark/-darker/-light`、`--emboss-ring/-soft`、`--emboss-raised-bg/--emboss-inset-bg/--emboss-flat-bg/--emboss-ink-bg` 与 `--emboss-raised-shadow`（外阴影右下 + 外高光左上 + 两层 inset）、`--emboss-chip-shadow`、`--emboss-inset-shadow` 等；组件只用变量，不散写；曲率渐变 145deg 低对比；禁止单层弥散阴影（脚本断言 `.btn/.chip` shadow 含 inset ≥2 层、`.field` inset）。
- **左上光源/凹陷**：凸起外高光 `-x -y` + 外阴影右下；凹陷 `inset 4px 4px` 压暗 + `inset -3px -3px` 提亮；`.field`/Tab 槽体/选中项/按下态均转凹陷。
- **状态与焦点**：`:active` 平滑转 inset（160–220ms `cubic-bezier(0.22,1,0.36,1)`）；hover 仅在 `@media (hover: hover)` 下 `translateY(-1px)`；`:focus-visible` 统一 `--emboss-focus-ring` 外围柔光环且 `outline:none`（脚本断言 field focus 添加柔光 box-shadow 且 border 0/outline none）；`prefers-reduced-motion: reduce` 关闭动画/过渡；`forced-colors: active` 保留系统 outline。
- **圆角/层级**：按钮/Tab/胶囊 9999px、卡片/弹窗 24px、输入框/气泡 16px；chip 阴影轻一档；弹窗 `.soft-float` 扁平同层。
- **移动端 390×844**：`@media (max-width:767px)` 缩小外阴影/高光偏移；`.btn/.btn-sm/.btn-icon` ≥44px、`.field` min-height 48px（页面 min-h-11）；`touch-action: manipulation`；脚本 `SOFT EMBOSS QA PASSED`（22 张截图、无横溢、触控 ≥44px、footer 署名适配 390px）。
- **无 emoji / 无旧色类**：emoji 扫描 0；`chip-green/red/amber/rose/lavender` 0 命中；无高饱和红绿 `#22c55e/#ef4444/#3fae87/#d65b52/#d99a3d`。

### 0.3 M4-06 §7 淡彩色彩规则验收：通过

- **胶囊映射**：`ModelBadges.tsx` `STATUS_STYLE`：released → 淡青 `chip-tint-cyan`；trial/canary → 淡蓝 `chip-tint-blue`；draft/internal → 淡紫；maintenance/archived → `chip-reject` 墨色；`AccessChip`：free → 淡黄 `chip-tint-yellow`，pass_required → 淡粉 `chip-tint-pink`（无黑底白字 Free/黑灰已上线）；五系列 `SeriesChip` 按 Mirror 蓝/Muse 粉/Mind 紫/Sense 青/World 黄。
- **§7.1 色板与对比度**：`.chip-tint-*` 按规范色值（粉 `#FCE5EF/#8A4A64`、蓝 `#E4EEFF/#3E5A8A`、紫 `#ECE5FD/#5A4A96`、青 `#E0F8F0/#2F6B5C`、黄 `#FDF0DC/#7A5A2E`；深色 11–16% tint + 浅色字）；独立 WCAG 计算：浅色 5.42/5.92/6.02/5.58/5.61，深色 7.11–8.11，全部 ≥4.5；`chip-reject` 墨底白字 13.8/15.3（脚本实测）。
- **CTA 墨白**：`.btn-primary` 浅色墨底白字、深色月白底墨字；未改彩色渐变按钮。
- **墨色仅用于拒绝/不可用**：`chip-reject` 用于 maintenance/archived/revoked/expired/disabled 等；未用红色表示拒绝。
- **淡彩仍守浮雕**：`chip-tint-*` 带同色系低透明阴影 + 左上高光 + inset，无强饱和渐变/发光（脚本断言 tint shadow 非中性阴影、bg 为柔和 gradient）。
- **footer 署名（ADD）**：`SiteFooter.tsx:55` `chip chip-tint-pink` 显示 `home.footerAttribution`，zh「CUG刘袁缘课题组」/en「CUG Liu Yuanyuan Research Group」，紧邻非商业声明；脚本断言 zh 精确署名存在、淡彩 chip、390px 不溢出。
- **既有整改保持**：文案去 AI 腔（translations.test 通过）、`redeem.*`/`adminPasses.*` 中文无“码”字（静态扫描 0）、无 emoji、无支付入口。

## 1. 前端首轮 P1 必改项（rev.2 已全部关闭，保留审查轨迹）

## 1. 前端 P1 必改项

### P1-1 `AdminPassesPage` 创建非无限额度通行票时 `quota_config` 缺少必填 `max_concurrency`，真实后端返回 422

- 位置：`frontend/src/pages/AdminPassesPage.tsx:102-113`（`buildRequest`）
  ```ts
  quotaConfig = { daily_turns: turns, daily_video_seconds: seconds };
  ```
- 原因：契约 v0.2.0 冻结时已明确 `QuotaConfig` 三键必填（`daily_turns` / `daily_video_seconds` / `max_concurrency`），后端 `QuotaConfigIn` 也强制三键。前端仅在顶层传 `max_concurrency`，`quota_config` 内缺少该键；真实验证（本机 8000 + 真实 admin 登录）：
  ```
  POST /api/v1/admin/passes  body: {... "is_unlimited_quota": false, "max_concurrency": 1,
    "quota_config": {"daily_turns":50,"daily_video_seconds":300} ...}
  -> HTTP 422 {"code":"VALIDATION_ERROR","message":"body.quota_config.max_concurrency: Field required"}
  ```
  影响面：生成涌浪票（默认 `isUnlimitedQuota=false`，即主流程）以及取消无限额度的潮汐票都会 422 失败；`m4_live_smoke.py` 只生成了默认 unlimited 的潮汐票（`quota_config: null`），未覆盖此路径，故未被联调发现；Mock `createPassBatch` 直接接收缺键 `quota_config`，也掩盖了问题。
- 修改要求：
  1. `buildRequest` 中 `quotaConfig` 加入 `max_concurrency: maxConcurrency`（与顶层一致）；`src/lib/api/types.ts` 中 `PassBatchCreateRequest.quota_config` 若使用 `QuotaConfig` 应确保三键必填。
  2. Mock 的 `createPassBatch` 同步校验 `quota_config` 三键（与后端一致），并在 `src/lib/mock/m4.test.ts` 增加非无限额度涌浪票创建用例。
  3. 在 `frontend/scripts/m4_live_smoke.py` 增加"生成涌浪票（默认有限额度）→ 201"步骤并复跑，报告记录输出。

### P1-2 `PassStatus` 枚举写错为 `'active'`（契约为 `'unused'`）：列表状态显示/筛选与后端不一致

- 位置：
  - `frontend/src/lib/api/types.ts:199`
    ```ts
    export type PassStatus = 'active' | 'used' | 'partial' | 'expired' | 'revoked';
    ```
  - `frontend/src/pages/AdminPassesPage.tsx:135-136`（`statusChipClass` 按 `active` 判断）、`:341-343`（筛选下拉发送 `status=active`）、`:398/:418`（按状态取 i18n key）
  - `frontend/src/lib/i18n/translations.ts:683,1437`（仅有 `adminPasses.status.active`，缺少 `unused`）
  - Mock 数据 `frontend/src/lib/mock/data.ts:249,260,389`、`src/lib/mock/api.ts:355,675,832,839` 使用 `'active'`
- 原因：契约 v0.2.0 `PassStatus` 枚举为 `[unused, partial, used, revoked, expired]`；后端 `GET /admin/passes` 对未激活新票返回 `status: "unused"`。后果：
  1. 生成通行票后后台列表真实数据 `status="unused"`，前端 `t('adminPasses.status.unused')` 无对应翻译，状态展示异常/显示原始 key；`statusChipClass` 永不命中。
  2. 状态筛选选择「可用」时发送 `?status=active`，后端 `validate_pass_status` 仅接受 `unused/partial/used/revoked/expired`，返回 **400 `VALIDATION_ERROR`**（真实接口无法按未使用状态筛选）。
  3. Mock 与真实后端状态不一致，Mock 测试全部通过却漏掉真实契约差异。
- 修改要求：
  1. `PassStatus` 改为 `'unused' | 'partial' | 'used' | 'revoked' | 'expired'`；`statusChipClass`、筛选选项与渲染统一使用 `unused`。
  2. `translations.ts` zh/en 增加 `adminPasses.status.unused`（如中文「未使用」/英文「Unused」），移除或保留 `active` 作为废弃键时不得再作为筛选项。
  3. Mock 数据/API 状态由 `active` 改为 `unused`（退款/作废/过期等按契约）；`m4.test.ts` 断言列表 status=`unused` 且筛选 `unused` 生效；`m4_live_smoke.py` 增加"新生成票列表状态为未使用 + 按未使用筛选 200"断言并复跑。
  4. `src/lib/i18n/translations.test.ts` 的通行票计数/状态文案断言同步更新。

## 2. 前端已核对通过项

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 构建/测试 | PASS | `tsc --noEmit && vite build` exit 0；`vitest` 8 文件 33 passed（含 pass.test / m4.test / permissions / translations / client / protocol / pcm / errorText） |
| Clean build 无 Mock/无硬编码 | PASS | 临时移走 `frontend/.env.local` → build exit 0；dist 无 `MuseDemo123`/`sentiluna.mock.v2`/`demo@sentiluna.dev`/演示票号；含 `/api/v1`；无 `127.0.0.1/18090/18091`；`USE_MOCK=(VITE_USE_MOCK ?? 'false')==='true'` |
| 契约 v0.2.0 端点与字段（除 P1-1/P1-2） | PASS | `endpoints.ts`：`/passes/preview` `{pass_plain}`、`/passes/redeem`（`Idempotency-Key` 头）、`/account/summary`、`/series/{slug}/subscribe {email,locale}`、`/admin/models` GET/PATCH（含 `reason`）、`/admin/models/{id}` GET、`/admin/passes` GET/POST、`/admin/passes/batches`；`types.ts` 含 `ModelSummary/SessionCreated/TurnMp4Response` 的 `is_ai_generated`/`non_commercial_notice`，`PassPreview`/`EntitlementSummary`/`RedeemResult`/`AccountSummary`/`PassBatchCreateRequest`/`AdminPassGenerationResponse` 字段与契约一致 |
| 通行票流程与防双击/幂等 | PASS | `RedeemPage`：preview → 确认弹窗展示 `applicable_models`，不展示批次/备注/人数；每次确认生成 UUID `Idempotency-Key` 并在网络重试复用（`idempotencyKeyRef`），提交中 `activating` 禁用按钮；错误码本地化映射完整（含 `PASS_LOGIN_REQUIRED/NOT_FOUND/ALREADY_REDEEMED/EXPIRED/EXHAUSTED/REVOKED`）；`?pass=` 回跳保留；成功展示资格有效期 |
| 管理端明文仅一次 | PASS | `AdminPassesPage`：创建响应 `generationResult` 弹窗展示 `pass_plain`/`invite_url`（最多 20 条 + CSV 全量下载，UTF-8 BOM），`closeModal` 同时清空 `generationResult`；列表仅渲染 `masked_pass`（无明文列）；批次/列表字段与契约一致；仅 `series:` 目标可选（P2，见 §3） |
| 管理员权限 | PASS | `AdminNav`/路由/页面非 admin 403；`permissions.test.ts` 覆盖；`App.tsx` `/admin/models`、`/admin/passes` 受保护 |
| AI 标识/非商用/下载控制 | PASS | 页脚/Hero/工作台显示非商业科研预览；消息气泡带「AI 生成」角标；`StudioPage` 读取 `muse.is_download_allowed`，false 时隐藏下载并提示、true 时下载链接经 `withMediaToken`；无支付/充值入口（grep 无） |
| 颜色整改（PRD 单色墨白） | PASS | `src/` 无 `chip-green/red/amber/rose/lavender`，无语义色 hex/`text-green|red|emerald|rose|amber` 工具类；`index.css` 仅保留 `chip-neutral/outline/ink/muse`；Hero Muse 标签 `.chip-muse` 浅柔底，无深玫红；Alert 四 variant 统一墨色/图标；vitest 与静态审计一致 |
| 文案整改 | PASS | `home.demoTitle` 去对举 AI 腔（「声音直达，表情随声而生」/英文）；`translations.test.ts` 防回归正则通过；`redeem.*`/`adminPasses.*` 中文 key 无“码”字（脚本静态扫描 0 命中）；统一通行票/潮汐票/涌浪票与 Pass/Tide Pass/Swell Pass |
| 五系列公开 | PASS | 契约/后端 5 模型 released/free；前端首页/系列页以 `/models` 数据为准显示「已上线 · 体验开放」+「Free · 免费体验」；Mock 同步 5 条 released/free；`/models` 未登录不带 Authorization；`/muse` 仍受登录保护 |
| 移动端 390×844 | PASS（脚本证据） | `m4_smoke.py` 覆盖 390×844：`admin passes` 无横向溢出、弹窗宽度 ≤390、输入字号 ≥16px、热区；首页无溢出；CSS 保留 `100dvh`/`safe-area`/16px 输入规则；本次静态复核 CSS 与样式无违规 |
| 无 emoji/无 XSS 写入 | PASS | `src/` emoji 扫描 0；无 `dangerouslySetInnerHTML`/`innerHTML` 注入；`withMediaToken` 绝对 URL 同源校验保持 |
| 目录/密钥 | PASS | `f849ece` 仅 35 文件全在 `frontend/`；无 `.env.local`/截图/构建产物入库；脚本仅从环境/根 `.env` 读取 admin 凭据，不写入仓库 |

## 3. 非阻塞建议（P2，可随 P1 一并处理或记入 backlog）

1. **`createIdempotencyKey` 回退值不是 UUID**（`frontend/src/lib/pass.ts:20-23`）：无 `crypto.randomUUID`（非安全上下文/旧浏览器）时返回 `idem-...`，而契约要求 `Idempotency-Key` 为 UUID、后端 Header 校验 `UUID`，会 422。建议用 `crypto.getRandomValues` 生成合规 UUID v4 回退（或直接提示需 HTTPS 安全上下文）。
2. **CSV 公式注入防护**（`frontend/src/lib/pass.ts:57-61`）：`csvField` 仅处理逗号/引号/换行；`batch_name`/`note` 等管理员输入若以 `= + - @` 开头在 Excel 打开可能被当作公式。建议对以 `= + - @ \t \r` 开头的单元格加 `'` 前缀（纯管理端导出，风险低）。
3. **管理端 restricted 目标仅支持系列**（`AdminPassesPage.tsx:620`）：契约 `allowed_targets` 支持 `series:<slug>` 与 `model:<model_key>`，当前 UI 只能选 `series:`；后端与契约支持 model 目标，建议后续补 model 复选框（当前不影响主流程）。
4. **`RedeemPage` 404 错误映射文案**：`RESOURCE_NOT_FOUND`/`HTTP_404` 映射到 `redeem.error.pendingContract`，语义与 `PASS_NOT_FOUND` 重复且带有"待契约"旧文案，建议统一为 `PASS_NOT_FOUND` 文案。
5. **`maskPassCode` 前端掩码**（`pass.ts:43-45`）对非 `SL-MUSE-` 前缀字符串可能截断异常；仅 Mock 使用，真实以服务端 `masked_pass` 为准。

## 4. 最终结论与后续

- **M4 门禁最终结论：APPROVE（rev.2，2026-12-27）**。
  - 后端 M4-01/M4-04：APPROVE（`reviews/M4-01-review.md`：106 unit + 11 真实隧道 e2e passed）。
  - 前端 M4-02 + M4-06：APPROVE（P1/P2 修复关闭；§6 软质压膜浮雕 + §7 淡彩色彩 + footer 署名均独立复验通过）。
- 可交 Muse-captain 做 M4 最终上线验收与部署（注意部署前使用最新 `dist/`，`VITE_USE_MOCK=false` 已在 deploy 脚本强制 + 代码缺省 false 双保险）。
- 上线后建议滚动验证：`/` 五系列淡彩胶囊/浮雕、`/redeem` 涌浪票生成与兑换、`/admin/passes` 未使用状态筛选、`/account` 资格卡、390×844 真机浅/深色外观、非商业声明与「CUG刘袁缘课题组」署名。
- 后续里程碑（非本轮阻塞）：M2/M3 GPU 推理与 WS 音画（内部模型契约 §4 细化审批）；M1 遗留报错向低优项（admin+maintenance 边界、`pass_redemptions.entitlement_id` FK、N+1 等）记入 backlog。
