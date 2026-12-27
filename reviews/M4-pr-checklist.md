# MUSE-M4-03 审查与 E2E 准备清单（Muse-PR）

- 任务：`docs/tasks/M4-03-pr.md`（M4 上线前门禁）
- 日期：2026-12-27
- 状态：已读 `M4-01-back` / `M4-02-front` / `M4-03-pr` 规格；等待 Muse-back 提交 `contracts/openapi.yaml` v0.2.0 草案后先做一致性预审并回报 captain，待 back/front 正式 `[DONE]` 后执行全量审查，结论写 `reviews/M4-review.md`。
- 审查依据：① 模型覆盖说明 ＞ ② 接口契约规范 ＞ ③ PRD v2.3（Ch4/Ch8/Ch9/Ch14/Ch15/Ch19/Ch20/Ch21）＋ ② 已冻结 `contracts/internal-model-api.md` v0.1-M1（M1 基线）

## 1. 契约 v0.2.0 预审清单（back 草案提交后优先执行）

### 1.1 版本与流程
- [ ] `info.version = 0.2.0`（或草案 v0.2.0-draft），`CHANGELOG.md` 记录 captain 批准的变更项；冻结后改动须走审批。
- [ ] v0.1.0 既有路径/字段/枚举保持向后兼容（除非 CHANGELOG 记录并 captain 批准）；ws 协议与 `ws-messages.schema.json` 不受破坏。
- [ ] 无 CTEG / 53 维 FLAME / `param_stream` / `3d_render` / `avatar_params` 字段；`interaction_mode` 仍为 `voice_direct`（`cascade` 仅预留拒绝）；不出现任何支付/充值端点或字段（非商用）。
- [ ] 契约新增与 M4-01 规格一致：`POST /passes/preview`、`POST /passes/redeem`、`GET /account/summary`、`POST /series/{slug}/subscribe`、`GET/PATCH /admin/models`、`/admin/models/{id}`、`GET/POST /admin/passes`、`GET /admin/passes/batches`（或批次列表）；
- [ ] `POST /sessions` 权限错误码与 `canAccess` 语义明确（`free` vs `pass_required`、`PASS_REQUIRED` / `ENTITLEMENT_REQUIRED` / `ENTITLEMENT_EXPIRED` 等不冲突）。

### 1.2 字段与命名（PRD Ch15.1）
- [ ] 所有请求/响应字段：布尔 `is_*`、时间 `_at`、时长带单位（`duration_hours`/`_ms`/`_seconds`）、枚举 `*_type`、状态 `status`/`*_status`。
- [ ] 通行票字段：`ticket_type` (`tide_pass`/`swell_pass`)、`scope_type` (`restricted`/`unrestricted`)、`allowed_targets`、`duration_hours`、`is_unlimited_quota`、`max_concurrency`、`quota_config`、`is_canary_allowed`、`masked_pass`、`pass_plain`（仅请求/一次性响应）；列表响应**绝不**含明文或批次备注/名称/人数/他人信息。
- [ ] 资格（entitlement）字段：`ticket_type`、`is_unlimited_quota`、`max_concurrency`、`scope_type`、`allowed_targets`、`quota_config`、`starts_at`、`expires_at`、`status`；每条独立快照。
- [ ] 错误码域前缀：`PASS_*`、`ENTITLEMENT_*`、`MODEL_*`、`AUTH_*`、`QUEUE_*`、`FILE_*`、`QUOTA_*`，无 `CODE_`；新增错误码在 ErrorResponse 枚举中完整列出。
- [ ] 管理员生成通行票响应：明文 `pass_plain` 仅创建响应出现一次；列表只返回 `masked_pass`。
- [ ] `openapi_spec_validator` 通过；schema `additionalProperties` 与必填字段明确。

### 1.3 数据库契约（若草案含字段/表说明）
- [ ] MySQL 5.7 兼容：`JSON` 非 JSONB；无 `gen_random_uuid`（应用侧 uuid4）；`VARCHAR(32)+CHECK` 仅声明、应用层强制；无 PG 原生 ENUM。
- [ ] 表：`pass_batches`、`passes`、`pass_redemptions`、`entitlements`、`quota_usage_daily`、`email_subscriptions`、`audit_logs`（复数 snake_case）；约束显式 `pk_/fk_/uk_/ck_/idx_`。
- [ ] `pass_redemptions` 双唯一：`uk_pass_redemptions_pass_user(pass_id,user_id)` + `uk_pass_redemptions_user_idem(user_id,idempotency_key)`；`passes.pass_hash` 唯一（SHA-256 存储，不存明文）；`idx_entitlements_user_exp`。
- [ ] 潮汐票 `duration_hours` 必填 1..8760（应用层强制，`is_unlimited_quota` 默认 true、`max_concurrency` 默认 3）；`ck_passes_tide_duration` / `ck_passes_scope_consistency` 显式命名。

## 2. 后端实现审查清单（M4-01）

### 2.1 通行票安全与原子性（PRD Ch8）
- [ ] 未登录调用 `/passes/preview` 与 `/passes/redeem` 返回 401/403 `PASS_LOGIN_REQUIRED` 且不消耗票。
- [ ] preview 仅返回最小确认字段（模型名/天数/额度），不泄露 `batch_name`、`note`、`max_activations`、`activated_count`、他人信息；响应全文 grep 校验。
- [ ] 兑换单事务固定锁序：`SELECT passes ... FOR UPDATE` → 状态/截止/名额校验 → 插入 `pass_redemptions` → `activated_count+1` → 插入 `entitlements`（`expires_at = now + duration_hours`）→ 提交；任一步失败整体回滚（无资格无流水不增计数）。
- [ ] 幂等：同用户同 `Idempotency-Key` 重试返回原结果不重复发资格/不重复扣名额；不同 key 同用户同票 → `PASS_ALREADY_REDEEMED`（`uk(pass_id,user_id)` 兜底）。
- [ ] 并发：同一张码 5 并发仅 1 次成功、无 500/死锁、无重复资格、`activated_count` 只 +1（`tests/e2e` 并发用例实测）。
- [ ] 过期/撤销/名额满/不存在分别 `PASS_EXPIRED` / `PASS_REVOKED` / `PASS_EXHAUSTED` / `PASS_NOT_FOUND`；`redeem_deadline_at` 实时判定（`now < redeem_deadline_at`）。
- [ ] 潮汐票缺 `duration_hours` 或越界（0/负数/>8760/非法类型）经 API 被应用层 400/422 拒绝（MySQL 5.7 CHECK 不生效，不能仅靠 DDL）。
- [ ] 限流：preview/redeem 每账号每分钟 5 次；连续失败 10 次锁 30 分钟（Redis-C）；返回 429 + `Retry-After`；单测 + e2e 可选验证。

### 2.2 权限与 `canAccess`（PRD Ch4 / 9）
- [ ] 到期实时判定 `now < expires_at`；`status='revoked'` 不生效；多条资格各自独立，当日额度取**最高**不叠加（同额优先早到期，按 PRD 8.4 与任务书）；范围 `restricted` 仅 `allowed_targets` 覆盖；`unrestricted` 仅覆盖已上线模型，**不得**访问 `draft`/`internal`/`archived`/`maintenance`。
- [ ] `/api/v1/admin/*` 全部要求 admin 角色：普通用户 403 `AUTH_FORBIDDEN`、未登录 401；响应不泄露管理字段。
- [ ] PATCH `/admin/models/{id}` 修改 `status`/`access_type`/`is_download_allowed`/engine 参数后写 `audit_logs`（`admin_user_id`、`action`、`target_type`、`target_id`、`before_json`、`after_json`、`created_at`），只增不改；改 `access_type` 只影响新轮次。
- [ ] `/admin/passes` 创建：明文 `pass_plain` 仅创建响应一次；`GET /admin/passes` 及批次列表只返回 `masked_pass`（如 `SL-MUSE-****-****-4RN` 或契约格式），无 `pass_hash`、无明文；DB 存 SHA-256 hash。
- [ ] 票号随机性：`secrets` 生成、字符集去 `0/O/1/I/L`、足够熵（≥12 有效随机字符），不按顺序可枚举；hash 加盐或至少 SHA-256 防直接反查（PRD 要求 hash；如用不加盐 SHA-256 需评估枚举空间并说明）。
- [ ] 系列订阅：邮箱校验、slug 白名单（mirror/muse/mind/sense/world，World 不改名）、重复订阅幂等 200、不泄露订阅者列表；`unsubscribe_token` 不透出给未授权者。
- [ ] 账户摘要：只返回当前用户数据；`can_use_now`/`required_action` 与 `/models` 规则一致；普通用户访问 /admin/* 拒绝。

### 2.3 合规与安全
- [ ] 无真实支付/充值/价格/订单接口或字段（非商用科研）；全站保留非商用声明与 AI 生成标识字段（如 `is_ai_generated`/`non_commercial_notice`，按契约）。
- [ ] `is_download_allowed` 默认 false；关闭时下载/导出接口拒绝或隐藏（按契约）；响应不泄露他人资源。
- [ ] 密钥/大文件无入库；`git ls-files` 目录纪律（back: backend/contracts；front: frontend/；captain: 根配置/docs/infra）；`.env` 未跟踪；UTF-8。
- [ ] 异步铁律：async 路由无阻塞（无 `time.sleep`/同步 requests/同步 ORM）；通行票事务无跨 await 锁持有导致的死锁隐患；DB session 释放。
- [ ] 日志/异常不回显密钥、票明文、refresh token、内部堆栈；MySQL 5.7 命名/校验扫描通过。
- [ ] 审计日志写入失败不影响业务但需告警；管理员接口变更前后值记录完整。

### 2.4 迁移
- [ ] Alembic 新迁移：表/字段/约束命名符合 Ch15.1；`upgrade head` / `downgrade` / 再 `upgrade` 在 MySQL 5.7.44 实测通过（作者报告 + 必要时我用只读/测试库核对）；现有 M1 数据（users/persona_profiles/sessions/model_versions）不破坏；种子/默认模型 `is_download_allowed=false`。
- [ ] 无 JSONB/gen_random_uuid/asyncpg/PostgreSQL 残留；无 `ENUM(` 原生类型。

## 3. 前端审查清单（M4-02）

- [ ] `npm run build` exit 0；`vitest run` 全通过；clean build 无 `.env.local` 时 dist 无 Mock 演示数据、包含 `/api/v1`、无 127.0.0.1/18090/18091。
- [ ] 真实 API 对接 v0.2.0 字段逐项一致；错误码本地化（`PASS_*`/`ENTITLEMENT_*`/`MODEL_*`）；无自造字段。
- [ ] `/redeem`：`?pass=` 登录/注册后回跳保留；preview 弹窗不展示批次/备注；确认激活前端生成 `Idempotency-Key` 且请求中按钮禁用防双击；错误码友好提示；文案用"通行票/潮汐票/涌浪票"，不出现"体验码"类误用（PRD 要求）。
- [ ] `/account`：调用 real `GET /account/summary`，资格卡独立展示、到期状态、当日用量；与 `/settings` 分离；不请求未授权接口。
- [ ] `/admin/models`、`/admin/passes`：非 admin 403 卡片/重定向；编辑上下线/access_type 有二次确认防误触；生成票明文仅创建时展示一次，列表仅掩码；潮汐票时长必填禁永久；CSV 下载/邀请链接 `/redeem?pass=...` 不含多余敏感字段；无明文 token 泄漏。
- [ ] 合规标识：全局非商用声明、生成结果区/AI 水印可见且不可关；`is_download_allowed=false` 时隐藏下载并提示；无支付/充值入口。
- [ ] 订阅表单：邮箱校验、i18n 成功/失败提示、slug 仅 5 系列（World 固定）。
- [ ] 工作台降级态：模型未接入时明确"模型服务待接入"，不伪造结果；登录/底档/授权/通行票可用。
- [ ] 美学红线：无 emoji 图标、无廉价渐变按钮、无霓虹赛博风；5 系列色与副标题定稿；主题/语言切换持久化无闪烁。
- [ ] 移动端 390×844：`100dvh`+安全区+输入框≥16px；通行票/管理端/账户页无横向溢出；按钮可点；Playwright 390×844 冒烟。
- [ ] 安全：真实模式 localStorage 仅会话 token/user，不存密码；错误不泄露 token；`withMediaToken` 仅同源；无 `dangerouslySetInnerHTML` 注入用户输入（XSS 检查）。

## 4. `tests/e2e/` M4 测试计划（真实后端 + 隧道 MySQL/Redis）

新增文件（待契约冻结后按字段落盘）：
- `tests/e2e/test_m4_passes.py`
  - 未登录 preview/redeem → 401/403 `PASS_LOGIN_REQUIRED`，码未被消耗。
  - 注册用户 A/B；用 admin 或 DB/管理接口生成测试票（涌浪票/潮汐票），验证 preview 最小字段（不含 batch/note/max_activations）。
  - 兑换成功 → 返回 entitlement 摘要 + 有效期；重放同 `Idempotency-Key` → 幂等同结果；再次兑换同用户 → `PASS_ALREADY_REDEEMED`；他人 B 用同一张码（已满/已用按单码单用户语义）行为正确。
  - **5 并发同码**：仅 1 成功、其余 4xx 域错误、无 500、无重复资格、额度只 +1 次。
  - 过期票、撤销票、名额满、不存在票、潮汐票缺时长（经 admin 创建接口应 400/422）→ 对应错误码。
  - 限流：连续预览/兑换 >5/min → 429 `AUTH_RATE_LIMITED` + Retry-After；失败 10 次锁 30 分钟（按实现时间窗口谨慎测试，避免影响主测试）。
- `tests/e2e/test_m4_access_admin.py`
  - 权限矩阵：`free` 模型普通用户可建会话；把模型改 `pass_required`（admin PATCH）→ 普通用户 403 `PASS_REQUIRED`/`ENTITLEMENT_REQUIRED`；A 用 restricted/scope 覆盖票兑换后放行，B 无资格拒绝；unrestricted 票不能访问 draft/internal/archived；到期实时失效（可设短时票或 DB 构造，注意不污染生产数据）。
  - 普通用户访问 `GET/PATCH /admin/models`、`GET/POST /admin/passes`、批次列表 → 403；未登录 401；admin 成功并验证 `audit_logs` 记录（通过 admin API 或只读 DB 查询/审计端点，按契约）。
  - 管理端改 `is_download_allowed`/`access_type`/`status` 生效；`/admin/passes` 创建响应含明文一次，列表仅 `masked_pass` 且无 `pass_hash`。
  - `/account/summary` 归属隔离与字段；系列订阅幂等 + slug 白名单 + 非法 slug 400。
- 更新 `tests/e2e/README.md` 里程碑表。

## 5. 执行步骤（提交者 `[DONE]` 后）

1. `git log`/`git show --stat` 检查目录归属、`.env`/大文件、提交信息；`python reviews/static_check.py`。
2. 独立运行 backend pytest、alembic 状态核对、frontend build + vitest + clean build。
3. 运行 `tests/e2e` 全量（M1 既有 7 条 + M4 新增）并记录输出。
4. 人工走查：通行票并发/幂等/锁序、canAccess 规则、admin 鉴权/audit、合规标识、移动端 390×844 冒烟（Playwright，可用 frontend 脚本或自写只读测试）。
5. 写出 `reviews/M4-review.md`（文件路径+行号+原因+严重级别+修改要求），通过 herdr 发 `[REVIEW]` 给作者与 captain；仅 `git add reviews tests/e2e` 提交。

## 6. M4-06 软质压膜浮雕（Soft-Laminated Emboss）P0 验收清单（docs/design/soft-emboss-design.md §6）

> 来源：2026-12-27 用户 P0 设计要求（commit `77680ee`）；优先级高于现有页面实现，M4 前端复审必须逐项核查，并与既有颜色/文案整改同时保留。

- [ ] 全站所有矩形/圆角矩形/椭圆控件（按钮、chip/标签、Tab、输入框、文本域、select、开关、复选/单选、滑块、Alert/Toast/Modal 按钮、进度条等）**无 `border` 表达轮廓**（`border: 0` 或仅结构性 hairline 分隔，不用边框围合控件）；无 `backdrop-filter` 用于控件（无玻璃拟态/毛玻璃）。
- [ ] 凸起控件具备**多层体积配方**（非单层弥散阴影）：外阴影右下 + 外高光左上 + inset 右下轻微暗/inset 左上亮边 + 低对比（2%–4% 明度）曲率渐变；使用统一 CSS 变量/工具类（`.soft-raised` 等），组件内不散写一套值。
- [ ] 凹陷控件（输入框/文本域/select/槽体/选中项/按下态）：`inset` 左上压暗 + 右下提亮（深色主题低亮度），表面曲率反向；不再用外凸阴影。
- [ ] 全局光源固定左上：凸起左上亮右下暗、凹陷反向；全站方向一致。
- [ ] 状态反馈：默认凸起；hover 仅在 `@media (hover: hover)` 下轻抬（`translateY(-1px)` + 柔和投影增强）；`:active`/按下平滑转凹陷（`160–220ms cubic-bezier(0.22, 1, 0.36, 1)`，禁线性硬切/弹跳）；焦点为外围柔光环 `0 0 0 3px --emboss-ring` + 柔光扩散（保留 `:focus-visible`，不得恢复细描边）；`prefers-reduced-motion: reduce` 关闭位移/过渡；`forced-colors` 下保留系统 outline；禁用态降不透明度/近平面微凹且无 hover 动效。
- [ ] 形态圆角：按钮/Tab/胶囊 9999px；卡片/弹窗 24px；输入框/气泡 14–16px；同屏凸起层级不超过两档（主按钮一档、chip/提示框更浅一档）；弹窗/浮层整体扁平同层 + 极轻曲面/克制外阴影，无悬浮卡片感；结构化内容卡片不用边框/重投影/毛玻璃。
- [ ] 材质克制红线：无大面积黑影、无强渐变按钮（仅 2%–4% 曲率差）、无发光描边、无夸张 3D 斜面、无金属质感、无锐利浮雕线/硬切边。
- [ ] 对比度：正文与控件文字 ≥ 4.5:1（浅色/深色两主题，主按钮文字符合 PRD）；`--emboss-surface` 与页面同色系不牺牲可读性。
- [ ] 移动端 390×844：可交互控件命中区 **≥ 44×44px**（按钮/输入框高度 ≥44px，可点击 chip 用外层 padding/`::before` 扩大热区）；小屏外阴影模糊/偏移缩小约 30%–40%；`:active` 立即凹陷 + `touch-action: manipulation`；hover 动效仅 `hover: hover` 生效；输入框 `font-size ≥ 16px` 且 focus 光环不引起横向溢出；`100dvh` + `env(safe-area-inset-*)` 保留；底部操作区同层压膜无发光/重阴影；`overflow` 不裁剪柔光环；单元素 box-shadow ≤6 层；滚动列表不启用水滴/位移动画。
- [ ] 竖屏 390×844 冒烟截图覆盖：首页、系列页、登录/注册、角色底档、授权核验、通行票兑换、账户、设置、管理端（模型+通行票）、工作台降级态、弹窗/Toast（截图可本地生成不入库，脚本复现）。
- [ ] 保留此前文案/美学整改；颜色部分以 §7 淡彩规则为准（仍无 `chip-green/red/amber/rose/lavender` 原定义、无高饱和红绿、hero 浅柔底 + 次级文字、无 AI 腔对举句、通行票文案无「码」字）。
- [ ] 前端修复验证：`npm run build`、`vitest`（含新增 emboss/颜色/文案/PassStatus/quota_config 测试）、clean build 无 Mock、真实 8000 联调（含按实际前端请求创建涌浪票 201、新票列表状态 `unused` 与筛选 200）。

**审查执行方式**：静态扫描（`border`/`backdrop-filter`/`box-shadow` 层数/`chip-*`/红绿 hex/`@media (hover: hover)`/`prefers-reduced-motion`/`forced-colors`/`touch-action`/44px 命中）+ 样式 token 核对 + 用 Playwright 在 390×844 实测控件高度/对比度计算/横溢/焦点柔光环；对照截图与 `frontend/reports/M4-front.md` 证据。M4 最终 APPROVE 需同时满足 §6 清单与既有后端/契约/e2e 门禁。

## 7. M4-06 §7 色彩规则补充（用户第二轮反馈，优先级最高，commit `843eb76`）

> §7 覆盖此前“全站墨白单色”的收紧解读；与 §6 浮雕规范同时生效；仍禁止高饱和纯绿/纯红（如 `#22c55e`/`#ef4444`）及 `chip-green`/`chip-red`/`chip-amber` 原定义。

- [ ] 状态/开放/Free/系列胶囊使用**低饱和淡彩**（淡粉/淡黄/淡蓝/淡紫/淡青）；不再出现黑灰底胶囊（拒绝/不可用状态除外）。
- [ ] 淡彩调色板符合 §7.1 表：淡粉 `#FCE5EF`/文字 `#8A4A64`（不得用更深 `#9a3d62`）、淡蓝 `#E4EEFF`/`#3E5A8A`、淡紫 `#ECE5FD`/`#5A4A96`、淡青 `#E0F8F0`/`#2F6B5C`、淡黄 `#FDF0DC`/`#7A5A2E`；深色主题同色系低饱和底（约 14% tint）+ 对应浅色文字；文字与底对比度 ≥ 4.5:1（浅/深两主题）。
- [ ] 「已上线 · 体验开放」状态胶囊：浅色淡青或淡蓝（不用纯绿）；深色同色系低饱和淡彩底 + 浅色文字；**禁止黑灰底**。
- [ ] 「Free · 免费体验」access 胶囊：浅色淡黄或淡粉柔底 + 同色系中深文字；深色低饱和淡黄/淡粉底 + 浅色文字；**禁止黑底白字黑胶囊**（当前 `AccessChip` Free → `chip-ink` 必须改）。
- [ ] 五系列卡片/光球/系列标签使用 PRD §2.2 定稿马卡龙色，文字与底对比 ≥4.5:1。
- [ ] 主按钮 CTA（立即体验/登录/提交等）保留 PRD §2.3 墨白胶囊（浅色墨底白字/深色月白底墨字），不改为彩色渐变按钮。
- [ ] **黑色/墨色仅用于拒绝与不可用**：archived、maintenance、不可用、禁用、无权限、操作被拒绝等状态胶囊/控件用墨色或深灰（浅色 `#141826` 底 + `#FFFFFF` 字；深色深墨底 + 月白字）；不使用红色表达拒绝。
- [ ] 淡彩胶囊仍遵守 §6 软质压膜浮雕体积配方（淡彩曲面染色 tint，高光/阴影仍用 `--emboss-*` 层次，阴影用同色系低透明色而非灰黑重阴影）；不得引入强饱和渐变或发光。
- [ ] 既有整改保持：无 `chip-green/red/amber/rose/lavender` 原定义、无高饱和纯绿纯红；文案去 AI 腔、通行票无「码」；390×844 移动端截图中复核淡彩文字对比度。
- [ ] 静态审计 grep：`AccessChip`/`ModelBadges`/状态胶囊不使用 `chip-ink` 表示 Free/已上线（仅拒绝/不可用/主按钮 CTA）；淡彩 token 使用 §7.1 指定色值；对比度可用脚本计算 WCAG 比值验证。

## 8. M4-07 §8 浮雕作用范围与移动端按压规则（用户第三轮反馈，优先级最高，commit `b13d870`）

> §8 覆盖此前“所有矩形控件均浮雕/移动端按压凹陷”的解读；与 §6/§7 同时有效（§6 的体积配方与光源仍适用，但只用于 §8.1 限定的两类元素）。

- [ ] **浮雕仅用于两类元素**：① 重要信息提示（需要被注意到的状态/提示胶囊、Alert/Toast、关键标签等）；② 可点按交互控件（按钮、可点击 Tab/选项、输入框、开关、滑钮等）。
- [ ] **容器一律平面**：Tab 条外槽/分段控件外框、卡片外框、面板/分区外框、弹窗容器、列表容器、侧栏分组、页面区块 wrapper 等不得有浮雕阴影/高光/内阴影；可保留极淡同色表面与结构性 hairline；全站静态扫描不得存在 `soft-tab-slot`/`soft-flat`/`soft-float` 等浮雕外槽用于纯容器（弹窗若需克制外阴影须按 §3 规则且不呈槽体/悬浮卡片感；按 §8.1 严格口径容器平面化优先）。
- [ ] **首页系列选择条**（`HomePage.tsx` `role="tablist"`）：外容器去掉 `soft-tab-slot` 凹槽/阴影，改平面透明/无阴影仅保留横向滚动与间距；未选中 Tab 为平面纯文字 + 系列色点（无凸起/无凹槽背景）；选中 Tab 仅轻微凸起；无「凹槽+内嵌」整体槽体效果。
- [ ] 同类排查：任何把一组控件包进浮雕框的容器（分段控件、卡片、弹窗、侧栏分组）全部去除浮雕，只给组内可点按项本身。
- [ ] **桌面**（`@media (hover: hover) and (pointer: fine)` 且宽度 ≥768px）：默认凸起 → hover 轻抬 → `:active` 平滑转凹陷 → 松开回凸起。
- [ ] **移动端/触屏/窄屏**（`@media (hover: none)`、`(pointer: coarse)`、或 `max-width: 767px` 任一命中）：
  - 可点按控件默认**平面**（无凸起浮雕）；`:active`/点按直接呈**轻微凸起**（过渡约 120–160ms，仅 box-shadow/背景明度变化，无明显位移），松开回平面；选中态保持凸起；
  - **不得出现凹陷态**（无 inset 背景/内阴影）——即 平 → 凸；
  - 输入框/文本域保持默认凹陷材质（材质非按压态）；
  - 选中态 Tab/选项移动端凸起、未选中平面。
- [ ] 键盘 `:focus-visible` 两端保留外围柔光环；`prefers-reduced-motion` 生效；输入框 still inset。
- [ ] 复验方式：静态扫描（§8 容器类是否去除浮雕/`soft-tab-slot`；`@media` 桌面 vs 触屏规则覆盖顺序——移动端规则必须在后或更具体以避免桌面 inset 生效）+ Playwright 390×844（`hover:none`/`pointer:coarse` 模拟）实测 `.soft-raised/.soft-tab/.soft-choice` 默认 shadow 平面、`:active`/按压态为 raised 且**不含 inset**、容器/Tablist 无阴影；桌面视口按压实测含 inset 凹陷；截图覆盖首页系列条与按钮/Tab/选项；保持 §6 浮雕配方与 §7 淡彩/对比度/署名。
