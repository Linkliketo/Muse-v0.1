# MUSE-M5-03 审查与 E2E 准备清单（Muse-PR）

- 任务：`docs/tasks/M5-03-pr.md`（M5 验证码注册/找回密码、通行票申请审核、SMTP 邮件、页脚联系方式）
- 日期：2026-12-27
- 状态：已读 `M5-01-back` / `M5-02-front` / `M5-03-pr` / `docs/decisions/M5-features.md`；等待 Muse-back 提交 `contracts/openapi.yaml` v0.3.0-draft 后先做一致性预审并回报 captain；back/front `[DONE]` 后执行全量审查，结论写 `reviews/M5-review.md`。
- 基准：v0.2.0 已冻结（M4 APPROVE），M4-07 §8、soft-emboss-design §6/§7/§8、MySQL 5.7 应用层校验规则继续有效。

## 1. 契约 v0.3.0-draft 预审清单

### 1.1 流程与兼容
- [ ] `info.version = 0.3.0-draft`（冻结后 0.3.0）；`contracts/CHANGELOG.md` 记录 v0.3.0 draft、captain 批准与 PR 预审；提交仅 `contracts/`（+ 后续 back 实现范围）。
- [ ] 旧 v0.2.0 既有端点/字段/枚举保持兼容（除 `/auth/register` 新增必填 `email_code` 须在 CHANGELOG 明确为 breaking）；WS 契约不变。
- [ ] 无 CTEG/cascade 实现/payment/recharge 字段；仍非商用科研；`is_*`/`_at`/`*_type`/`duration_hours` 等 Ch15.1 命名；错误码业务域前缀（`AUTH_*` / `EMAIL_*` / `PASS_*` / `APPLICATION_*` 等，无 `CODE_`）。
- [ ] OpenAPI 3.1 校验通过；新 schema 无 camelCase 属性、无未定义 required、无悬空 `$ref`；响应示例与字段一致。

### 1.2 端点与字段（对照 M5-01 规格）
- [ ] `POST /api/v1/auth/email-code`：body `{email, purpose: 'register'|'password_reset'}`；统一 200 响应（不暴露邮箱是否存在/发送失败细节，除 `EMAIL_SEND_FAILED`）；限流响应 429 `AUTH_RATE_LIMITED` + `Retry-After`。
- [ ] `POST /api/v1/auth/register`：新增必填 `email_code`（4 位数字，`0000–9999` 或契约注明）；错误码 `AUTH_CODE_INVALID`/`AUTH_CODE_EXPIRED`/`AUTH_RATE_LIMITED` 在 `ErrorResponse.code` 枚举中。
- [ ] `POST /api/v1/auth/password-reset/request`：body `{email}` -> 统一 200（已注册/未注册一致）；限流。
- [ ] `POST /api/v1/auth/password-reset/confirm`：body `{email, code, new_password}` -> 200；错误码同上；成功后撤销全部 refresh token（在契约 description 写明）。
- [ ] `POST /api/v1/pass-applications`（登录）：body `contact_email`（email 校验）、`real_name`、`organization`、`department`、`identity_type`（`student`/`teacher`/`researcher`/`other`）、`education_info`（≤1000）、`reason`（≤1000）、`requested_series`（可选，系列 slug 数组，枚举/白名单校验）；返回申请记录 `status='pending'`。
- [ ] `GET /api/v1/pass-applications/me`：仅本人列表（含 status/审核备注/时间）。
- [ ] `GET /api/v1/admin/pass-applications?status=pending|approved|rejected`（admin）：含申请人信息+教育资格；分页/limit 上限若有必要。
- [ ] `POST /api/v1/admin/pass-applications/{id}/approve`：body `{pass_id, delivery_mode: 'email'|'account', note?}`；仅 admin；`pass_id` 必须 unused 且未发放；返回申请/发放结果（不含明文通行票；email 模式不返回明文、account 模式响应是否含明文按契约明确且仅 admin 响应/个人中心本人可见——建议 approve 响应不回显明文）。
- [ ] `POST /api/v1/admin/pass-applications/{id}/reject`：body `{reason}` 必填（非空、长度上限）。
- [ ] `GET /api/v1/account/summary` 扩展 `granted_passes` 或新增 `GET /api/v1/account/pass-grants`：字段含 `masked_pass`、`delivery_mode`、`status`、`contact_email`（email 模式）、明文仅 `delivery_mode='account'` 且未激活时返回、`expires_at`/`created_at` 等；已激活/过期状态与时间；无 `pass_hash`；用户间禁止 IDOR。
- [ ] 系统新增错误码完整列入 `ErrorResponse.code`：`AUTH_CODE_INVALID`、`AUTH_CODE_EXPIRED`、`EMAIL_SEND_FAILED`、申请/审核相关域前缀（如 `PASS_APPLICATION_*`/`APPLICATION_*`；确认命名统一）；422/403/404/409/410/429 映射合理。
- [ ] 管理员接口安全声明 `bearerAuth`；用户接口 `bearerAuth`；`/auth/email-code`、`/auth/password-reset/*` 公开但限流说明明确。

### 1.3 数据库/配置契约说明
- [ ] 迁移预期新增 `pass_applications`、`pass_grants`（复数 snake_case；`is_*` 布尔、`_at` 时间、`*_type` 枚举、`status`、`contact_email`、`delivery_mode`、`pass_id`、`application_id`、`user_id`、`encrypted_pass_plain` 等）；应用层校验（MySQL 5.7 CHECK 不生效）；唯一约束防同一 pass 重复发放（如 `uk_pass_grants_pass_id`）；约束显式命名 `pk_/fk_/uk_/ck_/idx_`。
- [ ] `PASS_ENCRYPTION_KEY`（Fernet）从 `.env` 读取；缺失时的回退策略（JWT 密钥 sha256 派生 + warning）在文档说明；SMTP 配置仅 `.env`，契约/文档不含真实值。

## 2. 后端实现审查清单（M5-01）

### 2.1 验证码安全
- [ ] 4 位数字（建议 `1000–9999` 或 `secrets.randbelow(10000)` 补零）、`secrets` 生成；Redis-C 存 hash（`hash(email+purpose)` 为 key，value 仅 `code_hash`（如 SHA-256/HMAC）+ `attempts` + `expires_at`，**不存明文 code**）；TTL = 600s（10 分钟）。
- [ ] 一次性：成功校验/注册/重置后立即删除 key；校验错误递增 attempts；达到最大尝试次数（5）作废；过期返回 `AUTH_CODE_EXPIRED`，错误返回 `AUTH_CODE_INVALID`；并发使用同一验证码仅成功一次（原子 GETDEL/Lua/事务）。
- [ ] 发送限流：同 email（按 purpose）60s 内 1 次、每小时最多 5 次、同 IP 限流；`429 AUTH_RATE_LIMITED` + `Retry-After`；Redis 不可达时不得 fail-open 成无限发码或绕过校验（校验必须 fail-closed）。
- [ ] 防枚举：`/auth/email-code`（register/password_reset）与 `/auth/password-reset/request` 对已注册/未注册邮箱返回**相同状态码与响应体**，响应时间/错误信息不泄露存在性；相关接口不返回验证码（`EMAIL_SENDER=smtp` 时）；stub 发送器仅当 `EMAIL_SENDER=stub` 显式配置，且不得在响应中返回 code；生产配置默认 `smtp`，stub 不可被外部触发；日志不打印验证码明文/SMTP 授权码。
- [ ] `/auth/register` 必须验证 `email_code`（缺/错/过期/超次数拒绝，不创建账号）、仍保留密码强度/邮箱校验；旧测试同步更新为带验证码流程。
- [ ] `/auth/password-reset/confirm`：仅重置匹配邮箱账号；错误码/尝试次数/过期同规则；成功后撤销该用户**全部** refresh token（`auth_sessions` 全部 revoked/删除，旧 access token 的行为按 JWT 短时/黑名单说明，至少 refresh 全部失效，旧密码不能登录，新密码可登录）；不能修改他人账号（无 user id 入参，只按 email+code 匹配）。
- [ ] 验证码错误路径不泄露账号是否存在（邮箱不存在时 response 与错误码一致，或统一 `AUTH_CODE_INVALID`）。

### 2.2 通行票申请/审核
- [ ] `POST /pass-applications` 仅登录；字段应用层校验（`contact_email` 邮箱格式；`identity_type` 枚举；`education_info` ≤1000；`reason` ≤1000；`real_name`/`organization`/`department` 非空与长度；`requested_series` 仅 5 系列 slug 白名单，去重）；重复提交策略明确（允许/拒绝/限制频率，防刷）；返回 `status=pending`。
- [ ] `GET /pass-applications/me` 仅本人数据（按 `user_id` 过滤；越权取他人 id 无接口或 404）；`GET /admin/pass-applications` 仅 admin（未登录 401、普通用户 403）；status 筛选校验。
- [ ] approve：仅 admin；`delivery_mode` 枚举 `email|account`；`note` 长度；固定锁序事务（先 `SELECT ... FOR UPDATE` 申请行再锁 `pass` 行——或与 M4 兑换锁序一致，避免与 `/passes/redeem` 反向死锁）；申请必须 `pending`；`pass` 必须 `status='unused'`、`activated_count=0` 且未被任何 grant 发放；同一申请/同一 pass 并发 approve 仅一次成功、其余 409/4xx 域错误、无 500/死锁；失败整体回滚（无孤儿 grant、pass 状态不变）；成功写 `audit_logs`。
- [ ] reject：仅 admin；`reason` 必填且非空、长度上限；仅 pending 可拒绝；写 `audit_logs`；重复拒绝/已通过拒绝返回错误码。
- [ ] `pass_grants`：`encrypted_pass_plain` 使用 Fernet（`PASS_ENCRYPTION_KEY`）；DB 中不存明文、不存 `pass_hash` 返回给用户；解密仅服务端按需；密钥缺失回退策略记录 warning 且不回显密钥。
- [ ] 发放目标邮箱 `email` 模式使用申请填写的 `contact_email`（邮箱格式已在提交校验）；调用邮件服务发送明文通行票+非商业声明；`account` 模式不发邮件，仅本人个人中心可读取明文；email 模式不在 API 响应中返回明文（admin approve 响应/用户 summary 均不返回明文），仅可在邮件收到；grant 状态与 pass 状态联动（激活后/过期后按契约返回状态，且 account 模式明文在激活后不再返回）。
- [ ] IDOR：用户 A 不能读取用户 B 的 pass_grants 明文/记录（`/account/summary` 或 `/account/pass-grants` 仅返回自己；越权尝试 404/403）；admin 列表/approve 不返回无关用户明文（除契约允许）；审计日志不包含明文通行票/授权码。
- [ ] `/account/summary` 扩展或 `/account/pass-grants` 字段与契约一致：`granted_passes` 含 `masked_pass`、`delivery_mode`、`status`、`request` 状态/审核备注；明文仅 `account` 且未激活（`activated_at IS NULL` 且未过期/未撤销）；不泄露他人。

### 2.3 邮件服务
- [ ] `EMAIL_SENDER=smtp|stub`；smtp 用 `aiosmtplib` 异步发送（或 `asyncio.to_thread`），显式超时（如 10–15s），不阻塞事件循环；SSL/端口/用户名来自 `.env`；不在代码/日志/错误信息输出授权码或密码。
- [ ] 发送失败：记录日志（不含凭据），验证码接口返回通用 `EMAIL_SEND_FAILED`（非 500/非堆栈）；审核发放 email 模式失败时事务回滚或明确失败状态（不得标记 approved 但未发信/不得吞错），错误对外通用。
- [ ] 邮件模板含：4 位验证码 / 明文通行票、10 分钟有效说明（验证码）、非商业科研预览声明、发件人名称；非 HTML 注入（用户邮箱/姓名若进入模板需转义，header injection 校验 CRLF）；主题/正文 UTF-8。
- [ ] SMTP 授权码/密码不入库：git 历史与当前跟踪文件不包含真实 SMTP 授权码字面量；不包含 `SMTP_AUTH_CODE=` 真值（仅 `.env.example` 占位符/空值）；`.env` 未被 git 跟踪；报告/测试/日志无泄漏（审查时用脚本只扫描不打印 secret）。

### 2.4 数据库/命名/迁移
- [ ] Alembic 新迁移在 MySQL 5.7.44 可 upgrade/downgrade/upgrade；新增表/列命名符合 Ch15.1（复数表、`id`、`<单数>_id`、`is_*`、`_at`、`*_type`、`status`、`pk_/fk_/uk_/ck_/idx_`）；应用层枚举/范围校验有测试；无 JSONB/gen_random_uuid/asyncpg。
- [ ] 现有 M1/M4 数据/端点/测试不回归（旧 register 测试更新；106+ tests）；`pass_applications`/`pass_grants` 外键/唯一约束正确；索引合理（user_id/status/pass_id）。
- [ ] 审计日志：申请/approve/reject 写 `audit_logs`（admin_user_id、action、target_type、target_id、before/after、reason、ip、created_at），不包含明文通行票/验证码。

### 2.5 异步/安全通用
- [ ] async 路由无阻塞（SMTP/Argon2 等用 async 或 to_thread）；Redis 操作原子；DB 会话释放；错误信息不泄露内部细节/凭据；日志不打印验证码/密码/通行票明文。
- [ ] 目录纪律：仅 `backend/` + 经批准的 `contracts/`；无 `.env`/密钥/大文件提交；UTF-8。

## 3. 前端审查清单（M5-02）

- [ ] 契约 v0.3.0 字段逐项对齐（types/endpoints）；无自造字段；错误码本地化：`AUTH_CODE_INVALID`、`AUTH_CODE_EXPIRED`、`AUTH_RATE_LIMITED`、`EMAIL_SEND_FAILED`、申请/审核域错误。
- [ ] `/register`：邮箱 + 发送验证码（`purpose=register`，60s 倒计时防重发，按钮禁用）、4 位数字等宽输入（`inputMode="numeric"`、`autocomplete="one-time-code"`）、提交带 `email_code`；注册成功后流程正常；校验邮箱/密码提示。
- [ ] `/forgot-password`：邮箱 → 发码（统一提示"若邮箱存在已发送"）→ 4 位码 + 新密码 → 成功跳登录提示；登录页有「忘记密码？」入口；错误码本地化；不暴露邮箱是否注册。
- [ ] `/apply-pass`（或 `/redeem` 入口）：登录后表单字段全（联系邮箱、姓名、机构、院系、身份类型、教育资格说明、申请说明、意向系列多选）；校验与长度限制符合契约；提交后显示审核中与我的申请列表（pending/approved/rejected + 审核备注）；未登录跳登录。
- [ ] `/account`：显示 `granted_passes`/pass grants：account 模式未激活显示明文（等宽）+「去激活」按钮调 `/passes/redeem`；email 模式显示已发送邮箱与状态（不显示明文）；已激活/过期显示状态；与我的申请状态；他人数据不可见（接口保证）。
- [ ] `/admin/pass-applications`：仅 admin（非 admin 403、未登录跳登录）；待审核/已通过/已拒绝列表展示申请人信息+教育资格+说明；通过弹窗选择 `/admin/passes?status=unused` 通行票 + delivery_mode（email/account）+ 备注；拒绝填必填原因；操作后刷新与成功/错误提示；AdminNav 入口；软质压膜浮雕/淡彩规范。
- [ ] 页脚联系方式：`link@cug.edu.cn`（`mailto:`）、`17857509001`（`tel:`）、`https://github.com/Linkliketo/Muse-v0.1`（正确 href/target/rel），与「CUG刘袁缘课题组」、非商业声明一起展示；390×844 不拥挤不溢出；i18n 双语。
- [ ] 视觉规范：延续 §6/§7/§8（容器平面、控件浮雕/淡彩、移动端平→凸、无 red/green 高饱和、无 AI 腔、无 emoji、对比度 ≥4.5）；i18n 新增 key 双语齐全；`translations.test.ts` 覆盖。
- [ ] 工程：`npx tsc --noEmit` 0 错；`vitest` 全通过（新增验证码倒计时/找回/申请/审核/页脚测试）；`npm run build` + clean build（无 `.env.local`）无 Mock 数据/无硬编码/含署名；390×844 浅/深截图（脚本复现）；提交仅 `frontend/`，无 `.env.local`/截图/构建产物入库。

## 4. `tests/e2e/` M5 测试计划（真实后端 + 隧道 MySQL/Redis + stub 邮件）

> 测试要求：`EMAIL_SENDER=stub`（仅测试服务配置；stub 验证码可通过测试可读方式获取，如后端提供的仅测试/日志文件注入或 Redis 查询 hash 键后比对——不得在报告/仓库写明文真实验证码或密码）。若生产 SMTP 开启则跳过发码相关用例或使用显式测试端点/配置。SMTP 授权码不得出现在任何 test/e2e 输出。

- `tests/e2e/test_m5_auth_codes.py`
  - 请求注册验证码（有效邮箱）→ 200；响应体不含验证码；通过 Redis/测试注入获取 4 位码（hash 校验，Redis 中无明文）；同邮箱 60s 内第二次发码 → 429 `AUTH_RATE_LIMITED`（或契约规定）；1 小时内超 5 次限流。
  - 错误码/过期码/缺码注册 → 4xx 域错误（`AUTH_CODE_INVALID`/`AUTH_CODE_EXPIRED`），账号未创建；错误 5 次后码作废；并发用同一码注册仅一次成功。
  - 正确码注册 → 201 登录成功；验证码一次性（重放注册/再校验失败）；Redis key 已删除。
  - 防枚举：`/auth/email-code` 与 `/auth/password-reset/request` 对已注册/未注册邮箱返回一致状态码与响应结构（不打印完整响应中的敏感值）。
  - 找回密码：请求码（已注册邮箱）→ confirm 成功 → 旧密码登录 401、新密码 200、旧 refresh token 刷新 401（全部 refresh 撤销）；未注册邮箱请求返回统一 200（不泄露存在性）；错误码/过期/尝试上限。
  - 限流：同 IP 发码/校验频率 429 + `Retry-After`。
- `tests/e2e/test_m5_pass_applications.py`
  - 普通用户提交申请（字段齐全，含 `requested_series`）→ 201/200 `status=pending`；字段校验（非法邮箱、非法 identity_type、超长 education_info/reason、非白名单 series）→ 422/400；未登录 401。
  - `GET /pass-applications/me` 仅本人；用户 B 看不到 A 的申请；admin 列表仅 admin（普通用户 403、未登录 401）。
  - Admin 创建 unused pass（涌浪/潮汐）→ approve（email 模式）→ 申请 approved；stub 邮件发送被调用且内容含明文通行票 + 联系邮箱为申请 `contact_email`（通过 stub 投递记录/日志验证，不泄露到报告）；API 响应不含明文；grant 仅 `masked_pass`；用户个人中心 `granted_passes` 状态 approved/未激活且 email 模式不回显明文；审计日志存在 approve。
  - approve（account 模式）→ 不发信；本人 `GET /account/summary`/grants 可见 `delivery_mode=account` 明文（未激活）并可 `/passes/redeem` 激活；激活后明文不再返回、状态已使用；用户 B 看不到 A 的 grant（IDOR 404/空）。
  - 并发审批：同一申请两个并发 approve（不同 pass）仅一次成功；同一 pass 并发审批两个申请仅一次成功；失败返回 4xx 域错误、无 500/死锁；DB 无重复 grant/无重复 pass 发放、audit 记录正确。
  - approve 用已 used/partial/revoked/expired pass → 4xx 域错误且申请保持 pending/不变；reject 缺 reason → 422；reject 成功写审计并状态 rejected，已 rejected/approved 不可再操作。
  - 管理员列表/个人中心/邮件均不泄露他人明文；审计日志不含明文通行票。
- 更新 `tests/e2e/README.md` 与 `reviews/M5-review.md`。

## 5. 执行步骤（back `[DONE]` 后）

1. 契约预审：读 v0.3.0-draft diff、OpenAPI 校验、逐项比对 §1 并回报 captain（先于实现）。
2. 代码审查：git scope/密钥扫描（含 git 历史 SMTP 授权码真实授权码字面量模式，只查不打印）、静态扫描异步/编码/命名、人工走查验证码/申请/Fernet/SMTP/审计。
3. 独立运行 backend pytest、alembic 状态、新增 M5 e2e（真实隧道 + stub）、M1/M4 e2e 回归。
4. 前端 `tsc`/vitest/build/clean build + 390×844 冒烟（含 M5 新页面、页脚链接、浮雕/淡彩规范）+ 链接 href 校验。
5. 写 `reviews/M5-review.md`（文件+位置+原因+严重级别+修改要求），通过 herdr 发 `[REVIEW]`；仅 `git add reviews tests/e2e` 提交。
