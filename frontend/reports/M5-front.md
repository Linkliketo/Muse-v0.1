# MUSE-M5-02 交付报告：验证码注册/找回密码、通行票申请审核、个人中心发放与页脚联系方式

- 任务：`MUSE-M5-02`（M5 新增功能，P0）+ 契约冻结 v0.3.0
- 负责角色：Muse-front
- 修改范围：仅 `frontend/`（未触碰 `backend/`、`gpu_workers/`、`contracts/`、`article/`、根配置）
- 契约基线：`contracts/openapi.yaml` v0.3.0（Muse-captain 冻结；预审 `reviews/M5-01-contract-preview.md` APPROVE；决策 `docs/decisions/M5-02-contract-freeze-v030.md`）
- 安全约束：前端只调用同源 `/api/v1/auth/email-code` 与 `/api/v1/auth/password-reset/request|confirm`；不读取/不写入/不提交任何 SMTP 授权码、SMTP 密码或服务器密钥；无真实密钥出现在代码、测试、报告或截图中。

## 1. 交付物

| 交付物 | 路径 | 说明 |
| --- | --- | --- |
| 注册/找回密码 | `src/pages/RegisterPage.tsx`、`src/pages/ForgotPasswordPage.tsx`、`src/pages/LoginPage.tsx` | 4 位邮箱验证码、60 秒倒计时、统一防枚举提示、登录入口链接 |
| 验证码倒计时 | `src/lib/countdown.ts`、`src/lib/hooks/useCountdown.ts`、`src/lib/countdown.test.ts` | 倒计时纯函数 + Hook |
| 通行票申请 | `src/pages/ApplyPassPage.tsx`、`src/lib/passApplications.ts` | 申请表单 + 我的申请列表与审核备注 |
| 个人中心 | `src/pages/AccountPage.tsx` | `granted_passes` / `GET /account/pass-grants` 展示与去激活、我的申请 |
| 管理端审核 | `src/pages/AdminPassApplicationsPage.tsx`、`src/components/layout/AdminNav.tsx` | pending/approved/rejected 列表、选择 unused 票、email/account 发放、通过/拒绝弹窗 |
| 页脚联系方式 | `src/components/layout/SiteFooter.tsx`、`src/lib/constants/contacts.ts`、`src/lib/contacts.test.ts` | 邮箱/电话/GitHub 链接与署名、非商业声明并列 |
| API/类型/Mock | `src/lib/api/types.ts`、`src/lib/api/endpoints.ts`、`src/lib/api/errorText.ts`、`src/lib/mock/data.ts`、`src/lib/mock/api.ts` | v0.3.0 字段、6 个新错误码、Mock 全流程 |
| 双语文案 | `src/lib/i18n/translations.ts` | zh-CN/en-US 全量新增 key |
| 测试 | `src/lib/mock/m5.test.ts`、`src/lib/countdown.test.ts`、`src/lib/contacts.test.ts` | 验证码倒计时/注册/找回密码/申请表单/管理端审核/页脚链接 |
| Mock 冒烟 | `scripts/m5_smoke.py` | 桌面端完整 UI 流程（注册→申请→管理员审核→账户去激活→找回密码→页脚） |
| 390×844 截图与 QA | `scripts/soft_emboss_screens.py`（扩展） | M5 页面浅/深色 390×844 截图 + 浮雕/淡彩/平面容器/触控/无溢出断言 |
| 构建与测试输出 | 本报告 §5 | tsc / Vitest / build / clean build |
| 截图 | `reports/screenshots/m5-*.jpg`、`m5-emboss-mobile-*.jpg` | 本地生成（根 `.gitignore` 忽略 `*.jpg`，可脚本复现） |

## 2. 功能完成情况

### 2.1 注册页 4 位邮箱验证码（`/register`）

- 邮箱输入 + 「发送验证码」按钮：调用 `POST /auth/email-code`，body `{ email, purpose: 'register' }`；成功后启动 60 秒倒计时（`startCountdown(60)` → `tickCountdown` 每秒递减到 0），按钮显示 `{seconds} 秒后重新发送` 并禁用；再次可发送时恢复。
- 4 位验证码输入框：`inputMode="numeric"`、`pattern="[0-9]*"`、`autoComplete="one-time-code"`、`maxLength=4`、仅保留数字、JetBrains Mono 等宽字体、大字号；提交注册携带 `email_code`。
- 错误码 zh-CN/en-US 本地化：`AUTH_CODE_INVALID`（验证码不正确）、`AUTH_CODE_EXPIRED`（验证码已过期）、`AUTH_RATE_LIMITED`（操作过于频繁）、`EMAIL_SEND_FAILED`（邮件发送失败）。
- Mock 模式显示固定验证码提示 `Mock 模式：邮箱验证码固定为 1234`，仅用于本地演示/测试；真实模式无任何泄露。
- 本地校验：未发码/4 位不足提示「请输入 4 位邮箱验证码。」；保留昵称/密码规则校验与 `redirect` 回跳。

### 2.2 找回密码（`/forgot-password`）

- 登录页「忘记密码？」改为站内链接 `Link to="/forgot-password"`。
- 输入邮箱 → 调 `POST /auth/password-reset/request`（`{ email }`）→ 统一显示「若邮箱存在，验证码已发送，请查收邮箱（10 分钟内有效）。」（防邮箱枚举，无论邮箱是否存在同一提示）。
- 请求成功后展示 4 位验证码输入框（同注册属性 + 等宽字体）、新密码 / 确认新密码、重发按钮（60 秒倒计时）；提交 `POST /auth/password-reset/confirm`（`{ email, code, new_password }`）。
- 成功跳转 `/login?reset=1`，登录页顶部展示「密码已重置，请使用新密码登录。」；失败错误码本地化（`AUTH_CODE_INVALID` / `AUTH_CODE_EXPIRED` / `AUTH_RATE_LIMITED` / `EMAIL_SEND_FAILED` / 密码规则/两次不一致）。

### 2.3 通行票申请（`/apply-pass`）

- 路由登录保护；`/redeem` 顶部与 `/account` 资格区提供「申请通行票」入口。
- 表单字段（对齐 `PassApplicationCreateRequest`）：`contact_email`（默认当前账号邮箱）、`real_name`、`organization`、`department`、`identity_type`（`student|teacher|researcher|other` 下拉）、`education_info`（≤1000）、`reason`（≤1000）、`requested_series`（Mirror/Muse/Mind/Sense/World 多选 `button.soft-choice` + `aria-pressed`）。
- 提交 `POST /pass-applications`：提交前本地必填/邮箱/长度校验；409 `PASS_APPLICATION_PENDING` 本地化；成功后显示「申请已提交，当前状态为审核中…」，禁用再次提交并刷新「我的申请」。
- 我的申请列表 `GET /pass-applications/me`：状态淡彩胶囊（pending 淡黄 / approved 淡青 / rejected `chip-reject` 墨色）、提交/审核时间、申请人/联系邮箱/单位院系/身份/意向系列/教育资格/申请说明/审核备注 `review_note`、通过时展示发放方式与前往个人中心链接。
- 页面文案提示审核由管理员人工完成，通过后通行票发送至邮箱或发放到个人中心。

### 2.4 个人中心 `/account`

- 新增「被发放的通行票」区：
  - 数据来自 `GET /account/summary.granted_passes`（首屏）与 `GET /account/pass-grants`（刷新）；两者字段按 `AccountPassGrant`。
  - `delivery_mode='account'` 且 `status='unclaimed'`：展示等宽明文 `pass_plain` + 「去激活」按钮；按钮调 `POST /passes/redeem`（UUID `Idempotency-Key`，复用 `createIdempotencyKey()`），成功后刷新资格/发放记录并提示「通行票已激活，已添加到我的通行票资格。」；激活后明文清空、状态变「已激活」。
  - `delivery_mode='email'`：展示「已发送至 {contact_email}」、发送时间 `emailed_at` 与状态，并提示明文仅通过邮箱发送、不在个人中心展示。
  - status 映射：`unclaimed` 淡蓝 / `claimed` 淡青 / `expired`、`revoked` 使用 `chip-reject` 墨色拒绝态；不展示已领取/过期/作废票据的明文。
- 新增「我的通行票申请」区：复用 `ApplicationCard` 展示申请状态、审核备注与发放方式。
- 原身份卡/我的通行票资格/今日用量/模型可用状态保持不变。

### 2.5 管理端 `/admin/pass-applications`

- `ProtectedRoute requireAdmin`；非 admin 进入 403；`AdminNav` 增加「通行票申请」入口。
- 列表数据 `GET /admin/pass-applications?status=pending|approved|rejected`（默认筛选「待审核」；支持全部/待审核/已通过/已拒绝，平面 `soft-tab` 筛选条，无外槽）；展示申请人姓名、账号邮箱/昵称、联系邮箱、单位院系、身份、意向系列、教育资格、申请说明、提交时间；已审核展示审核备注、发放方式、审核时间。
- 审核通过弹窗：
  - 打开时拉取 `GET /admin/passes?status=unused&limit=200`；下拉列出 `masked_pass · 票种 · 时长`，无可用票时给出提示；
  - 发放方式 `button.soft-choice`：`email`（发送明文到申请邮箱）或 `account`（发到个人中心由本人查看激活）；
  - 可选审核备注 `note`（≤500，超出本地校验）；提交 `POST /admin/pass-applications/{id}/approve`（`{pass_id, delivery_mode, note}`）；成功提示并刷新当前筛选列表。
- 拒绝弹窗：必填 `reason`（≤1000）；提交 `POST /admin/pass-applications/{id}/reject`（`{reason}`）；成功提示并刷新；错误码 `PASS_GRANT_UNAVAILABLE`、`PASS_APPLICATION_NOT_PENDING`、`EMAIL_SEND_FAILED` 等本地化（不使用红色）。

### 2.6 页脚联系方式

- `SiteFooter` 在品牌区「非商业科研预览」/署名附近新增「联系方式」块，与「CUG刘袁缘课题组」淡彩胶囊、非商业声明同时展示：
  - 邮箱：可见文本 `link@cug.edu.cn`，`href="mailto:link@cug.edu.cn"`；
  - 电话：可见文本 `17857509001`，`href="tel:17857509001"`；
  - GitHub：可见文本 `https://github.com/Linkliketo/Muse-v0.1`，`href="https://github.com/Linkliketo/Muse-v0.1"`，`target="_blank"`，`rel="noreferrer noopener"`。
- 390×844 下纵向排列/可换行、`break-all`、单链接宽度不超视口，浅/深色均可见；不改变既有中国地质大学（CUG）课题组说明与「CUG刘袁缘课题组」署名。

### 2.7 契约对齐（v0.3.0 冻结）

| 端点 / Schema | 前端对齐 |
| --- | --- |
| `POST /auth/email-code` | `EmailCodeRequest {email, purpose}` -> `EmailCodeSentResponse {is_sent, expires_in_seconds}`；60 秒 UI 倒计时；公开（auth:false） |
| `POST /auth/register` | `RegisterRequest` 必填 `email_code`（4 位数字）；仍走原 201 AuthResponse 自动登录 |
| `POST /auth/password-reset/request` | `{email}` -> `EmailCodeSentResponse`；统一提示（防枚举）；公开 |
| `POST /auth/password-reset/confirm` | `{email, code, new_password}` -> `{is_reset: true}`；成功跳 `/login?reset=1` |
| `POST /pass-applications` | 8 个字段 + 可选 `requested_series`（≤5 个五系列 slug）；201 `PassApplication`；重复 pending 409 |
| `GET /pass-applications/me` | `{items: PassApplication[]}`（仅本人） |
| `GET /admin/pass-applications?status=` | `{items: PassApplicationAdmin[]}`（含 `user_email/user_nickname`）；仅 admin |
| `POST /admin/pass-applications/{id}/approve` | `{pass_id, delivery_mode, note?}` -> `PassGrant`（无 `pass_plain`）；`email`/`account` 两种模式；仅 admin |
| `POST /admin/pass-applications/{id}/reject` | `{reason}` -> `PassApplication`（`status=rejected`, `review_note=reason`）；仅 admin |
| `GET /account/pass-grants` & `AccountSummary.granted_passes` | `AccountPassGrant { ...PassGrant, pass_plain: string \| null }`；明文仅 `delivery_mode='account' && status='unclaimed'` 返回 |
| 错误码 | 新增映射：`AUTH_CODE_INVALID → auth.codeInvalid`、`AUTH_CODE_EXPIRED → auth.codeExpired`、`EMAIL_SEND_FAILED → auth.emailSendFailed`、`PASS_APPLICATION_PENDING → errors.passApplicationPending`、`PASS_APPLICATION_NOT_PENDING → errors.passApplicationNotPending`、`PASS_GRANT_UNAVAILABLE → errors.passGrantUnavailable`；`AUTH_RATE_LIMITED` 复用 `errors.rateLimited`（中英文完整） |

## 3. Mock 数据与演示说明

- Mock 存储版本升至 `sentiluna.mock.v3`（含 `emailCodes`、`passApplications`、`passGrants`、`passPlains`）。
- Mock 验证码固定 `1234`（注册与找回密码均在 UI 显示 Mock 提示）；Mock 发送 60 秒内重复请求返回 429 `AUTH_RATE_LIMITED`；找回密码对不存在邮箱不落码但统一返回 200（防枚举）。
- 预置：
  - 用户 `student@example.com / StudentDemo123` 的待审核申请（管理端默认待审核列表可见）。
  - 演示账号 `demo@sentiluna.dev` 的两条已通过申请（account/email 各一）与一条已拒绝申请（含审核备注）；两条被发放通行票：account 模式未激活（`SL-MUSE-GRNT-2XQ8-GRN7`，明文可在个人中心看到并「去激活」）、email 模式（`SL-MUSE-****-****-E9M4`，显示已发送至 `demo@sentiluna.dev`）。
  - 可用 unused 票 `...-A7K2`、`...-B3X6` 供管理端审核选择；已发放过的 `...-GRN7`、`...-E9M4` 若被再次选中会返回 `PASS_GRANT_UNAVAILABLE`。
- Mock 管理端审核与个人中心联动采用同一 localStorage 状态；`m5_smoke.py` 通过同一浏览器上下文注销/登录不同角色完成完整闭环。

## 4. 端到端冒烟证据

### 4.1 `scripts/m5_smoke.py`（`npm run dev:mock`，桌面 1280×900）

```text
[1] Footer contacts -> 邮箱/电话/GitHub 链接与 CUG刘袁缘课题组、非商业声明可见
[2] Register with 4-digit email code + countdown
    - 发送验证码 -> 已发送提示 + 「N 秒后重新发送」禁用倒计时
    - 输入属性 inputMode=numeric / autocomplete=one-time-code / font-mono
    - 9999 -> 验证码不正确；1234 -> 注册成功 -> /account
[3] Apply for a Pass -> pending -> my applications
    - 联系邮箱自动带入账号邮箱；五系列多选；提交后审核中 + 提交按钮禁用 + 我的申请详情
[4] Admin reviews: reject seed applicant + approve new user (account mode)
    - 拒绝张同学（原因必填）-> 已拒绝列表显示原因
    - 通过 M5 新同学：从 unused 票选择 A7K2 + account 发放 + 备注 -> 已通过列表
[5] Account granted pass: plaintext -> activate -> claimed + entitlement
    - 显示个人中心发放、明文 SL-MUSE-A7K2-2XQ8-A7K2、我的申请已通过与审核备注
    - 点击去激活 -> 提示已激活、明文隐藏、状态已激活、新增 Muse 系列资格卡
[6] Forgot password flow -> 统一提示 + 倒计时 + 4 位码/新密码/确认 -> /login?reset=1 提示 -> 新密码登录成功
    - demo 个人中心显示邮箱发放（已发送至 demo@sentiluna.dev，无明文）+ 账户模式明文
M5 SMOKE PASSED
```

截图（本地 `reports/screenshots/`）：`m5-01-footer-contacts.jpg`、`m5-02-register-code.jpg`、`m5-03-apply-form.jpg`、`m5-04-apply-pending.jpg`、`m5-05-admin-approve-modal.jpg`、`m5-06-admin-approved-list.jpg`、`m5-07-account-granted.jpg`、`m5-08-account-activated.jpg`、`m5-09-forgot-password.jpg`、`m5-10-account-demo-grants.jpg`。

### 4.2 390×844 浅/深色 QA（`scripts/soft_emboss_screens.py` 扩展部分）

- 浅色：`m5-emboss-mobile-01-register.jpg`（验证码发送后倒计时）、`02-forgot.jpg`（统一提示 + 验证码/新密码表单）、`03-apply-pass.jpg`（表单 + 我的申请）、`04-account.jpg`（被发放通行票 + 申请状态）、`05-admin-applications.jpg`、`06-admin-approve-modal.jpg`。
- 深色：`m5-emboss-mobile-11-register-dark.jpg`、`12-forgot-dark.jpg`、`13-account-dark.jpg`、`14-apply-dark.jpg`、`15-admin-applications-dark.jpg`；页脚联系方式在深浅色移动端均断言存在、宽度不超视口。
- 逐页断言继续满足 §6/§7/§8：无控件 border、无 backdrop-filter、容器/卡片/弹窗全平面 `box-shadow: none`、无 `soft-tab-slot`、输入框凹陷 + focus 柔光环、按钮/Tab/选项触屏平→凸、淡彩/拒绝色规范与对比度、无横向溢出、触控热区 ≥44px。

### 4.3 `scripts/m5_live_smoke.py`（真实后端 8000，契约 v0.3.0）

使用现有账号登录（凭据仅从环境变量或 root `.env` 读取，不写入脚本/报告）执行真实 API 全链路，唯一时间戳前缀避免碰撞：

```text
[1] Health + user/admin login + M5 endpoints exist
  user login 200; admin login 200
  admin POST /admin/passes -> 201 (2 passes)
[2] User pass application: create -> duplicate pending 409 -> me
  POST /pass-applications -> 201 (...), duplicate -> 409 PASS_APPLICATION_PENDING, GET /me 200
[3] Admin review list + approve account mode + user grant plaintext + redeem
  admin approve (account) -> 200 PassGrant (no plaintext)
  /account/pass-grants plaintext visible -> /passes/redeem 200 -> claimed & pass_plain null
[4] Admin email mode + reject flow + non-admin 403
  email mode approve 200 (emailed_at set, no plaintext), reject 200, non-admin 403
M5 LIVE SMOKE PASSED
```

逐项确认：`POST /pass-applications` 201 `status=pending`、重复 pending 409 `PASS_APPLICATION_PENDING`；`GET /admin/pass-applications?status=pending` 含 `user_email`；`approve` account 模式返回 `PassGrant` 不含明文、`/account/pass-grants` 与 `/account/summary.granted_passes` 对本人返回 `pass_plain`、`/passes/redeem` 后 `status=claimed` 且 `pass_plain=null`；email 模式 `emailed_at` 有值且个人中心 `pass_plain=null`；`reject` 必填原因写入 `review_note`；普通用户访问 admin 端点 403。**真实后端 M5 接口已验证通过**（当前 stub 邮箱模式不发送真实邮件；真实验证码注册/找回密码 e2e 需读取 stub 码，由 Muse-PR `tests/e2e` 进一步覆盖）。

## 5. 构建与测试结果

### 5.1 `npm test`（Vitest，11 文件 / 43 条）

```text
 Test Files  11 passed (11)
      Tests  43 passed (43)
```

新增测试：
- `src/lib/countdown.test.ts`：60 秒倒计时递减至 0、不出现负数、发送按钮可点条件。
- `src/lib/contacts.test.ts`：页脚 email `mailto:link@cug.edu.cn`、phone `tel:17857509001`、GitHub 精确 URL 与展示文案。
- `src/lib/mock/m5.test.ts`（6 条）：
  1. 注册验证码发送 -> 错误码 `AUTH_CODE_INVALID` -> 正确码注册成功 -> 一次性失效；
  2. 找回密码统一请求（含不存在邮箱）/60 秒重复限流/错误码/成功重置/旧密码失效/新密码登录；
  3. 申请表校验/提交 pending/重复 pending 409/我的申请列表/非 admin 403；
  4. 管理员 account 模式发放：无明文返回 -> 不可重复发放同一 pass 409 `PASS_GRANT_UNAVAILABLE` -> 个人中心 `pass_plain` 可见（summary + pass-grants）-> `/passes/redeem` 激活 -> `claimed` 且明文清空；
  5. 管理员 email 模式发放：`emailed_at` 有值、无明文返回、个人中心 `pass_plain=null`；拒绝必填原因、状态/备注、非 pending 409 `PASS_APPLICATION_NOT_PENDING`；
  6. 新错误码本地化映射。
- 原有 35 条测试全部保持通过（8 文件）。

### 5.2 `tsc --noEmit`、`npm run build` 与 clean build

- `npx tsc --noEmit`：零报错。
- `npm run build`：通过（`tsc --noEmit && vite build`）；仅 Vite >500 kB 体积提示（非错误）。
- 临时移走 `.env.local` 的 clean build（`VITE_USE_MOCK` 缺省 false）通过，产物检查全部 PASS：
  - `has /api/v1`、`has /auth/email-code`、`has /pass-applications`、`has /admin/pass-applications`、`has /account/pass-grants`；
  - `NO mock demo email`、`NO mock pass`、`NO 127.0.0.1`、`NO 18090/18091`、`NO smtp credentials`；
  - `has attribution zh`、`has footer email`、`has footer phone`、`has github`；
  - 产物：`dist/assets/index-ClzSm0uj.js`（约 637 kB）、`dist/assets/index-BO-IBVIs.css`（约 69 kB）。

### 5.3 回归冒烟

- `scripts/m0_smoke.py`（Mock，已适配注册验证码步骤）：`M0 SMOKE PASSED`。
- `scripts/m4_smoke.py`（Mock）：`M4 SMOKE PASSED`。
- `scripts/m5_smoke.py`（Mock）：`M5 SMOKE PASSED`。
- `scripts/soft_emboss_screens.py`（Mock）：`SOFT EMBOSS QA PASSED`（含 M5 浅/深色 390×844 页面与页脚联系方式）。

## 6. 说明与待办

- 契约与后端字段已核对：Muse-back 的 M5 schema（`backend/app/schemas/auth.py`、`pass_applications.py`、`account.py`）与前端类型逐字段一致；真实后端 8000 联调通过（§4.3）。真实 SMTP 发信与 stub 验证码注册/找回密码完整 UI e2e 由 Muse-PR 按 `tests/e2e` 计划执行并在服务器部署后复验；前端 Mock UI 全链路 + 真实 API 全链路均已通过。
- 生产构建（clean build）确认无 Mock 数据与无硬编码服务器/Worker 地址；所有请求走同源相对路径 `/api/v1`。
- 页面截图因根 `.gitignore` 忽略 `*.jpg` 仅保留本地，可由 `scripts/m5_smoke.py` 与 `scripts/soft_emboss_screens.py` 复现。
- 本轮未触碰 `contracts/`、`backend/`、`gpu_workers/`；SMTP 配置与任何密钥均未进入前端代码或提交文件。
