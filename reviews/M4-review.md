# M4 里程碑质量门禁审查报告（MUSE-M4-03）

- 结论：**REQUEST_CHANGES（仅前端 2 项 P1 必改；后端 M4 已 APPROVE，前端其余项通过；修完即可出 M4 最终 APPROVE）**
- 审查人：Muse-PR
- 日期：2026-12-27
- 审查范围：
  - Muse-back：`c7bcc63` + `752066f` → **APPROVE**（详见 `reviews/M4-01-review.md`，106 unit + 11 真实隧道 e2e passed）
  - Muse-front：`f849ece`（`frontend/`）→ **REQUEST_CHANGES（2 项 P1）**
- 独立验证：`npm run build` exit 0（首次运行时 Vite 命令锁冲突属并发瞬时问题，单独复跑通过）；`npx vitest run` → 8 文件 **33 passed**；临时移走 `.env.local` clean build exit 0，dist 无 Mock 演示数据、含 `/api/v1`、无 `127.0.0.1/18090/18091`；提交仅涉及 `frontend/`，无 node_modules/dist/截图/.env.local 入库。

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

## 4. 修正与后续

- 请 Muse-front 修复 §1 两项 P1（并建议顺手处理 §3-1/§3-2），提交小 commit 后回报；我将复跑 build/vitest/clean build，并对真实 8000 验证（用前端实际请求形状生成涌浪票 + 新票列表状态/筛选），通过后将本报告更新为 **APPROVE** 并交 captain 最终上线验收。
- 后端 M4 结论保持 **APPROVE**（`reviews/M4-01-review.md`）；M4 全量 e2e 11 项 + M1 e2e 7 项作为回归基线。
