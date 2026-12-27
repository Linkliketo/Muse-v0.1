# MUSE-M4-02 交付报告：门户完整度、状态色与文案整改、五系列公开

- 任务：`MUSE-M4-02`（M4 主线）+ `MUSE-M4-05`（五系列全部上线公开）+ P0 UX 颜色/文案整改
- 负责角色：Muse-front
- 修改范围：仅 `frontend/`（未触碰 `backend/`、`gpu_workers/`、`contracts/`、`article/`、根配置）
- 契约基线：`contracts/openapi.yaml` v0.2.0（captain 冻结，commit `c7bcc63`；`openapi.yaml` 文件头版本随后端提交同步）
- 真实后端：`127.0.0.1:8000`（Muse-back M4 commit `752066f`，健康检查 ok）+ 前端 `5173`（`VITE_USE_MOCK=false`）
- 状态：M4 页面、真实 API 联调、颜色/文案整改、Mock 回归均完成

## 1. 交付物

| 交付物 | 路径 | 说明 |
| --- | --- | --- |
| 前端代码 | `frontend/` | M4 功能 + P0 UX 整改 |
| 交付报告 | `frontend/reports/M4-front.md` | 本文件 |
| README | `frontend/README.md` | M4 路由/接口/颜色文案规范/冒烟命令更新 |
| Mock 冒烟 | `frontend/scripts/m4_smoke.py` | 五系列公开、墨白单色、无 AI 腔、订阅、通行票弹窗、管理端批次/CSV、移动端 |
| 真实联调 | `frontend/scripts/m4_live_smoke.py` | 真实 8000 + 5173 的 M4 全链路（管理员凭据仅从 root `.env` 或环境变量读取，不写入仓库/报告） |
| M1/M0 回归 | `frontend/scripts/m0_smoke.py`、`m1_live_smoke.py` | 已同步 v0.2.0 字段与 5 系列公开数据 |
| 截图 | `frontend/reports/screenshots/m4-*.jpg`、`m4-live-*.jpg` | 本地生成（根 `.gitignore` 忽略 `*.jpg`，不入库，可由脚本复现） |

## 2. M4 功能完成情况

### 2.1 全系列上线公开（MUSE-M4-05）

- 首页五系列 Tab（Mirror / Muse / Mind / Sense / World）均展示系列卡片与模型卡：`已上线 · 体验开放` + `Free · 免费体验`（墨白单色）+「立即体验」；不再出现「即将推出 / coming soon / 正在准备中」占位。
- 模型数据以后端 `GET /api/v1/models` 的 5 条 `model_versions` 为准（当前：`mirror-rivus/muse-rivus/mind-rivus/sense-rivus/world-rivus`，均 `released` + `free` + `can_use_now=true`，Muse 非 mock、其余 mock）。Mock 数据同步为 5 条 released/free 记录。
- `/models` 未登录可公开获取（API client 在无 token 时不带 Authorization）；门户/系列页公开浏览；`/muse` 工作台仍由 `ProtectedRoute` 要求登录（未登录跳 `/login?redirect=...`）；模型未接入时工作台显示「模型服务待接入 / 高算力服务暂未上线」，不伪造结果。
- 系列详情页 `/models/:series` 始终提供上线通知订阅表单（`POST /series/{slug}/subscribe`，body `{ email, locale }`），全部五系列均可订阅。

### 2.2 通行票 `/redeem`（契约 v0.2.0）

- 输入 → `POST /passes/preview`（`PassPlainRequest { pass_plain }`）→ **确认弹窗 Modal** 展示适用模型名（`applicable_models.name_zh/name_en`）、票种、时长、额度、并发，不展示批次/备注/人数。
- 确认激活：每次确认生成 UUID `Idempotency-Key`（网络重试复用），请求中按钮 loading 置灰防双击；成功展示资格有效期；同键重放由后端返回 `is_replayed=true`。
- 错误本地化映射：`PASS_LOGIN_REQUIRED`、`PASS_NOT_FOUND`、`PASS_ALREADY_REDEEMED`、`PASS_EXPIRED`、`PASS_EXHAUSTED`、`PASS_REVOKED`、`AUTH_RATE_LIMITED`、`AUTH_FORBIDDEN` 等。
- `?pass=...` 登录/注册回跳接力保留（`safeRedirect` 校验站内路径），预览前不自动激活。
- 文案规范：通行票相关界面不出现“码”字；统一「通行票 / 输入通行票 / 潮汐票 / 涌浪票」；号码等宽 `JetBrains Mono`；16 位无连字符自动补 `SL-MUSE-XXXX-XXXX-XXXX`。

### 2.3 个人中心 `/account`（契约 v0.2.0）

- 对接 `GET /account/summary`：身份卡（昵称/邮箱/角色/加入时间/编辑资料）、独立资格卡（票种、范围、每日额度、并发、有效期、状态 active/expired/revoked、来源脱敏通行票、剩余天数）、今日用量（`usage_today.usage_date / turns_used / video_seconds_used`）、模型可用状态列表（`models` 的 access/status）。
- 与 `/settings` 完全分离；手机端单列卡片布局。

### 2.4 设置中心 `/settings`

- 语言 zh-CN / en-US、主题 浅色/深色/跟随系统 持久化；新增「登录会话」卡片与「退出登录」按钮（清除本地会话并回到首页）；与 `/account` 独立。

### 2.5 管理后台 `/admin/models` 与 `/admin/passes`

- 新增 `AdminNav` 顶部胶囊导航（模型管理 / 通行票管理），仅 admin 路由可见，非 admin 显示 403 卡片。
- `/admin/models`：列表展示系列、名称、版本、状态、`access_type`、`is_guest_allowed`、`is_download_allowed`；支持上下线状态（二次确认）、`access_type` 切换（二次确认 + 访客免登录勾选）、`is_guest_allowed`、`is_download_allowed` 开关；PATCH 携带 `reason` 写入审计；保存后重新 `GET /admin/models` 刷新列表并显示结果提示；错误码本地化。
- `/admin/passes`（最小完整实现）：
  - 两个入口「生成涌浪票（标准限期限量）」「生成潮汐票（限时免费畅行）」。
  - 表单：批次名称/备注、授权范围（restricted 默认选择系列，至少一个目标；unrestricted 必须清空目标）、生成数量 1–5000、每张可激活人数 1–100、有效时长 1–8760（潮汐票必填、无“永久”选项；涌浪默认 168）、可选兑换截止时间（须晚于当前）、每日额度/并发上限、是否允许灰度；校验规则与 v0.2.0 `PassBatchCreateRequest` 对齐，错误本地化。
  - 生成后弹窗：展示 `AdminPassGenerationResponse.batch` 摘要与 `passes` 一次性 `pass_plain` / `masked_pass` / `invite_url`；支持复制邀请链接、CSV 下载（UTF-8 BOM，含完整明文与邀请链接）；关闭后列表仅展示 `masked_pass`（从不回显明文）。
  - 列表：脱敏通行票、批次名（关联 `/admin/passes/batches`）、票种、范围、时长/额度、激活/上限、状态、创建时间；支持票种/状态筛选；移动端改为卡片；桌面/移动端均不出现“码”字（脱敏字段为「脱敏展示」）。

### 2.6 AI 生成标识、非商业声明与下载控制

- 全局页脚与门户 Hero 标注「非商业科研预览（Non-commercial research preview）」；工作台固定「AI 生成」角标、非商业声明与“暂不支持下载”提示；Mock/真实生成结果气泡带「AI 生成」标识。
- 工作台读取 `GET /models` 的 `is_download_allowed`：为 `false` 时隐藏下载按钮并显示「暂不支持下载」；为 `true` 且非 Mock 视频时显示「下载视频」链接（媒体 URL 自动 `withMediaToken`）。Mock 舞台不提供下载。
- 契约新增字段已对齐：`ModelSummary/SessionCreated/TurnMp4Response` 的 `is_ai_generated`、`non_commercial_notice` 已进入类型与 Mock 数据。
- 不接入任何支付/充值入口。

### 2.7 颜色整改（PRD 单色墨白体系，用户反馈）

- `index.css`：删除 `.chip-green/.chip-amber/.chip-rose/.chip-lavender/.chip-red`，仅保留 `chip-neutral / chip-outline / chip-ink / chip-muse`；删除未使用的情绪色 token；`.btn-danger` 改为单色描边；`Alert` 四种 variant 全部改为 `bg-subtle + hairline + 墨色图标`（仅靠图标与标题区分）；`::selection` 改为中性。
- `ModelBadges.tsx`：`StatusChip` 全部 `chip-neutral/chip-outline` + 小圆点；`AccessChip`：Free → `chip-ink`，需通行票 → `chip-outline`。
- 全站排查替换：AccountPage（资格状态/票种/用量条/7 日趋势）、StudioPage（状态 chip、连接 chip、角色 badge、录制指示、MockStage 环境光、消息打断 badge）、VoiceConsentPage（角色 badge、成功图标、倒计时 chip、数字高亮改墨色反色胶囊、录音指示与波形）、PersonasPage（已授权/未授权 badge、占位头像、波形、时长提示）、SettingsPage（已保存 chip）、RedeemPage（成功图标/票种 chip）、AdminModelsPage（统计卡去彩点）、Login/Personas/Admin mock badge 改 `chip-outline`、mock 占位肖像改中性色。
- 首页 Hero Muse 标签改用 `.chip-muse`：浅色 `#FCE5EF` 柔底 + `#F2AFCB` 低透明描边 + `text-secondary` 文字；深色低饱和 Muse 粉底 + 次级文字；无深玫红 `chip-rose`。
- 5 系列马卡龙色仅保留在系列身份（Tab 圆点、家族生态节点、档位条）与 Mood Orb / 首页 orb 氛围 / Hero `.chip-muse` 柔底。

### 2.8 文案整改（去 AI 腔）

- `home.demoTitle`：中文「声音直达，表情随声而生」；英文「Voice straight through, expression follows」。
- `admin.forbiddenDesc`：中文「仅管理员可访问管理后台。」；英文「Administrator access is required for the admin area.」。
- 全站 zh/en 排查对举否定句式；`translations.test.ts` 增加正则断言防止回归（`不是…是/而是`、`Not a … —`）。
- 通行票文案无“码”：`translations.test.ts` 断言所有 `redeem.*` 与 `adminPasses.*` 中文 key 不含“码”，并断言「通行票/潮汐票/涌浪票」与英文 Pass/Tide Pass/Swell Pass 存在。

## 3. 契约 v0.2.0 对齐清单

| 端点 / Schema | 前端对齐 |
| --- | --- |
| `GET /models` | 公开（无 token 不带 Authorization）；`ModelSummary` 新增 `is_ai_generated`、`non_commercial_notice`；5 系列全部 released/free 显示 |
| `POST /series/{slug}/subscribe` | body `{ email, locale }`；响应 `{ series_slug, email, locale, is_subscribed }`；系列详情常驻表单 |
| `POST /passes/preview` | body `{ pass_plain }`；`PassPreview` 含 `applicable_models`、`quota_config` 可为 null；参考 `PassPlainRequest` |
| `POST /passes/redeem` | 请求头 `Idempotency-Key`（UUID）；响应 `RedeemResult { entitlement: EntitlementSummary, is_replayed }`；成功页读取 entitlement |
| `GET /account/summary` | `{ user, role, entitlements: EntitlementSummary[], usage_today, models }`；页面按此渲染，无自造字段 |
| `GET/PATCH /admin/models/{id}` | `AdminModelPatchRequest` 支持 `reason`；PATCH 后重新拉取列表；支持 `is_download_allowed` |
| `GET/POST /admin/passes`、`GET /admin/passes/batches` | `PassBatchCreateRequest`（quantity 1–5000、max_activations 1–100、duration_hours tide 必填 1–8760、scope/targets 正则与空目标规则、canary/额度默认）；响应 `AdminPassGenerationResponse { batch, passes: PassCreated[] }`；列表 `{ items, total }` 仅掩码字段 |
| `SessionCreated` / `TurnMp4Response` | 类型与 Mock 补齐 `is_ai_generated`、`non_commercial_notice` |
| 错误码 | `PASS_LOGIN_REQUIRED` 401、`PASS_NOT_FOUND` 404、`PASS_ALREADY_REDEEMED`/`PASS_EXHAUSTED` 409、`PASS_EXPIRED` 410、`PASS_REVOKED` 403 等按 code 本地化；`PASS_REQUIRED`/`ENTITLEMENT_*`/`QUOTA_EXCEEDED` 已映射 |
| WS 协议 | 未变；`reply.text_delta.is_final`、`reply.done.audio_duration_ms` 等严格必填校验保持 |

## 4. 真实联调证据（backend 8000 + frontend 5173，VITE_USE_MOCK=false）

脚本 `frontend/scripts/m4_live_smoke.py`（管理员凭据从 root `.env` 或 `M4_ADMIN_EMAIL/M4_ADMIN_PASSWORD` 读取，不写入仓库或报告）实际输出摘要（`M4 LIVE SMOKE PASSED`）：

```text
backend health: ok
[1] Public portal (5 series released/free) + subscribe + /muse login gate
  POST /series/world/subscribe -> 200
[2] Register user -> GET /account/summary (models + usage_today)
  POST /auth/register -> 201
  GET /account/summary -> 200
[3] Admin login -> PATCH /admin/models download toggle (restored) -> POST /admin/passes
  POST /auth/login (admin) -> 200
  PATCH /admin/models/{id} (download=true) -> 200
  POST /admin/passes -> 201 body bytes: 758
[4] User redeem: preview -> modal -> redeem (Idempotency-Key) -> account entitlement
  POST /passes/preview -> 200
  POST /passes/redeem -> 200 idempotency-key present: True
  replay same Idempotency-Key -> 200 is_replayed: True
  redeem same pass with new key -> 409 PASS_ALREADY_REDEEMED
M4 LIVE SMOKE PASSED
```

逐项：
- 未登录门户：5 个系列 Tab 均显示 `Free · 免费体验` + `已上线`，无 Coming soon；Hero Muse 标签无 `chip-rose` 且非深玫红；全站无红/绿/琥珀语义 class。
- 未登录 `/muse` → `/login?redirect=...`（仍走原登录/权限）；`/models/world` 订阅 200 并显示成功提示。
- 注册新用户 201 → `/account` 调 `/account/summary` 200，展示今日用量与 5 个模型可用状态；非管理员访问 `/admin/passes` 显示 403。
- 管理员登录 200 → `PATCH /admin/models/{id}` 切换 `is_download_allowed=true` 返回 200，界面刷新显示「允许下载」，随后恢复为 false 并确认「禁止下载」。
- `POST /admin/passes` 生成 1 张潮汐票 201；弹窗一次性明文与 API 响应一致，含 `/redeem?pass=...` 邀请链接；关闭后列表仅掩码、无明文。
- 用户 `/redeem`：`POST /passes/preview` 200 → 确认弹窗展示适用模型 → `POST /passes/redeem` 200 且请求带 `Idempotency-Key` → 成功页 → `/account` 显示该资格卡。
- API 重放同 `Idempotency-Key` → 200 `is_replayed=true` 且返回原 entitlement；新 UUID 键重复兑换同一张票 → 409 `PASS_ALREADY_REDEEMED`。

部分真实截图（本地 `reports/screenshots/`，未入库）：`m4-live-01-home.jpg`、`m4-live-02-series-world.jpg`、`m4-live-03-account-new-user.jpg`、`m4-live-04-admin-models.jpg`、`m4-live-05-admin-models-toggled.jpg`、`m4-live-06-admin-passes.jpg`、`m4-live-07-admin-pass-generated.jpg`、`m4-live-08-admin-passes-list.jpg`、`m4-live-09-redeem-preview.jpg`、`m4-live-10-redeem-success.jpg`、`m4-live-11-account-entitlement.jpg`。

Mock 截图：`m4-01-account.jpg`、`m4-02-home-all-series.jpg`、`m4-03-series-mind.jpg`、`m4-04-studio-download-note.jpg`、`m4-05-redeem-modal.jpg`、`m4-06-admin-models.jpg`、`m4-07-admin-models-download.jpg`、`m4-08-admin-passes.jpg`、`m4-09-admin-passes-generated.jpg`、`m4-10-admin-passes-mobile.jpg`、`m4-11-admin-passes-mobile-modal.jpg`、`m4-12-home-mobile.jpg`。

## 5. 构建与测试结果

### 5.1 `npm test`（Vitest，8 文件 / 33 条）

```text
 Test Files  8 passed (8)
      Tests  33 passed (33)
```

新增/更新：
- `src/lib/pass.test.ts`（4）：通行票格式化/幂等键生成/明文格式与字符集/CSV（BOM、表头、转义、明文与邀请链接）。
- `src/lib/mock/m4.test.ts`（5）：preview→redeem→同键重放→重复兑换；过期/作废/不存在/已用错误码；非管理员管理端拒绝（403）；管理员模型 PATCH 与刷新；通行票批次校验规则（潮汐票缺时长、restricted 空目标、unrestricted 非空目标、max_activations>100 拒绝；一次性明文 + 掩码列表 + 批次筛选 + 涌浪默认值）。
- `src/lib/auth/permissions.test.ts`（1）：仅 admin 可进入管理端。
- `src/lib/i18n/translations.test.ts`（7）：双语 key/占位符/空文案；通行票文案无“码”；AI 腔对举句防回归。
- 原有 `client.test.ts`（6）、`errorText.test.ts`（2）、`protocol.test.ts`（6）、`pcm.test.ts`（4）。

### 5.2 `npm run build` 与 clean build

```text
vite v8.4.6 building client environment for production...
✓ 2294 modules transformed.
dist/index.html                   1.83 kB │ gzip:   0.91 kB
dist/assets/index-*.css          56.x kB │ gzip:  11.x kB
dist/assets/index-BFMU6pCq.js    584.35 kB │ gzip: 167.37 kB
✓ built in 1.49s
```

- `tsc --noEmit` 零报错；仅 Vite >500 kB 体积提示（非错误）。
- 临时移走 `.env.local` 的 clean build（`VITE_USE_MOCK` 缺省 false）：`NO_MOCK_DEMO_DATA`（无 demo 邮箱/演示票号/mock 存储 key/MuseDemo123）、含 `/api/v1`、`NO_FORBIDDEN_HOSTS`（无 127.0.0.1/18090/18091）。
- 静态审计：`src/` 无 `chip-green/red/amber/rose/lavender`、无 `#3fae87/#d65b52/#d99a3d` 等语义色、无 `chip-rose`、无旧 AI 腔文案。

### 5.3 Mock 冒烟

- `scripts/m0_smoke.py`（`npm run dev:mock`）：`M0 SMOKE PASSED`（含 M1 扩展项与管理员模型配置回归，已适配 5 系列 released/free 与通行票确认弹窗）。
- `scripts/m4_smoke.py`（`npm run dev:mock`）：`M4 SMOKE PASSED`（覆盖五系列公开/墨白单色/无 AI 腔/订阅/下载提示/通行票弹窗/账户/设置主题持久化与退出/管理员下载开关/通行票批次校验+CSV+脱敏列表/非管理员 403/移动端 390×844 无溢出、16px 输入、44px 热区、弹窗不超宽）。

## 6. 说明与待办

- 线上 `muse.linkling.cn` 仍为 M1 旧构建（因此用户看到的仍是旧绿色/深玫红）；本次提交后请 captain 用新 `dist/` 部署即可生效（`VITE_API_BASE_URL=/api/v1`、`VITE_WS_BASE_URL=/ws/v1` 同源相对路径）。
- 真实联调会向共享数据库写入测试用户与测试批次（唯一时间戳前缀）；管理员下载开关已还原为 false。
- 脚本 `m4_live_smoke.py` 不包含任何账号密码；读取 root `.env` 的 `BOOTSTRAP_ADMIN_EMAIL/PASSWORD` 或环境变量 `M4_ADMIN_EMAIL/M4_ADMIN_PASSWORD`。
- M2/M3 真实 `turn-mp4` 与实时 WS 音画仍未接入；工作台继续显示「模型服务待接入 / 高算力服务暂未上线」，不伪造结果；所有五系列卡片进入 `/muse` 仍走登录/权限逻辑。
- 截图因根 `.gitignore` 忽略 `*.jpg` 仅保留在工作区，可分别通过 `scripts/m4_smoke.py` 与 `scripts/m4_live_smoke.py` 复现。
