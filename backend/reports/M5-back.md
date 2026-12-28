# MUSE-M5-01 Muse-back 交付报告（邮箱验证码注册/找回密码、通行票申请审核发放、SMTP）

- 任务：MUSE-M5-01
- 负责人：Muse-back
- 完成时间：2026-12-28
- 数据库：MySQL 5.7.44（服务器）；Redis-C 用于验证码/限流
- 状态：[DONE] 待 Muse-PR 审查 + Muse-captain 验收/部署

## 1. 契约

- `contracts/openapi.yaml` 冻结为 **v0.3.0**（commit `86c2119`，captain 书面批准 `docs/decisions/M5-02-contract-freeze-v030.md`，PR 预审 APPROVE `reviews/M5-01-contract-preview.md`）；冻结时按预审 §2.4 将 `PassApplicationCreateRequest.requested_series` items 限定为 `[mirror,muse,mind,sense,world]` 枚举，并在 `contracts/CHANGELOG.md` 记录 v0.3.0 冻结与 7 项实现约束。
- 破坏性变更已记录：`POST /api/v1/auth/register` 现在必须携带 4 位数字 `email_code`（旧测试/客户端需先调用 `/auth/email-code`）；其余为新增端点与 AccountSummary 新增 `granted_passes`。

## 2. 数据库迁移（MySQL 5.7）

- 文件：`backend/alembic/versions/20261227_0004_m5_email_codes_applications.py`
- 变更：
  - `passes` 新增 `pass_plain_encrypted TEXT NULL`（生成通行票时以 Fernet 加密存储明文，供后续按 `pass_id` 审核发放；旧数据该列为空时审批返回 409 `PASS_GRANT_UNAVAILABLE`，需重新生成）。
  - 新增 `pass_applications`（id、user_id、contact_email、real_name、organization、department、identity_type、education_info、reason、requested_series JSON、status、review_note、delivery_mode、reviewer_user_id、reviewed_at、created_at、updated_at；显式命名 `pk_/fk_/ck_/idx_`，枚举应用层+显式 CHECK）。
  - 新增 `pass_grants`（id、application_id 唯一、pass_id 唯一、user_id、delivery_mode、pass_plain_encrypted、contact_email、emailed_at、created_at；`uk_pass_grants_pass_id` 兜底同一 pass 仅发放一次，`uk_pass_grants_application_id`）。
- 迁移实测：`alembic upgrade head`（0003 -> 0004）、`alembic downgrade 20261227_0003`、再 `upgrade head` 均通过。

## 3. 实现内容与 PR §2 七项要求落实

### 3.1 邮箱验证码（4 位）

- 验证码 1000–9999（`secrets`）；Redis-C 仅存 **HMAC-SHA256(server_secret, purpose:email:code)**，不存明文/裸 SHA-256；键 TTL 600s。
- 校验一次性：`GET` 比对 HMAC 后 `DEL` 返回 1 才成功（并发只有 DEL 命中者可消费）；错误累计 attempts（最多 5 次，达到即删除 code key），TTL 同码周期；Redis 故障时 **fail-closed**（发送 503 `EMAIL_SEND_FAILED`，校验/注册/重置 503 `INTERNAL_ERROR`）。
- 发送限流：同邮箱同 purpose 60s 冷却（Redis INCR+EXPIRE，超限 429 `AUTH_RATE_LIMITED` + `Retry-After`）、每邮箱每小时 5 次、每 IP 每小时 20 次；发送失败会删除已存验证码与冷却键以便重试。
- 防枚举与 503 一致性：`/auth/email-code` 与 `/auth/password-reset/request` 无论邮箱是否存在都**真实发送同一验证码邮件**并返回同一 `{is_sent:true, expires_in_seconds:600}`；SMTP 失败对存在/不存在邮箱都返回同一 503 `EMAIL_SEND_FAILED`（测试覆盖）。重置确认时未知邮箱与错误验证码统一返回 400 `AUTH_CODE_INVALID`，不泄露用户是否存在。
- 响应/日志/测试不打印验证码与 SMTP 凭据；`StubEmailSender` 仅日志记录收件人/主题（不记录正文/验证码）；测试使用可录制的 `RecordingEmailSender`（仅内存、仅测试）。
- 注册：`/auth/register` 先消费 `purpose=register` 验证码，再检查重复邮箱（409 `AUTH_EMAIL_TAKEN`）。
- 找回密码：`/auth/password-reset/request` 发送 `purpose=password_reset` 验证码；`/auth/password-reset/confirm` 消费验证码、新密码强度与注册一致（8–128 位且含字母与数字，Argon2）、撤销该用户**全部** `auth_sessions` refresh token（`revoked_at=now`）；旧密码登录 401、旧 refresh 401、新密码 200。

### 3.2 通行票申请与审核发放

- 用户：`POST /api/v1/pass-applications`（登录；字段 Pydantic 校验：邮箱/长度/identity_type 枚举/`requested_series` 五系列白名单+去重；空白字段拒绝）；单 pending 并发约束：事务内先 `SELECT users ... FOR UPDATE` 锁用户行，再以 locking read 查 pending（同用户并发提交只成功 1 条，其余 409 `PASS_APPLICATION_PENDING`）；`GET /api/v1/pass-applications/me` 仅返回本人记录。
- 管理员：`GET /api/v1/admin/pass-applications?status=...`（仅 admin；含 `user_email`/`user_nickname`）；
  - `POST .../{id}/approve`：
    - 固定锁序：`SELECT pass_applications ... FOR UPDATE` -> 校验 pending（否则 409 `PASS_APPLICATION_NOT_PENDING`）-> `SELECT passes ... FOR UPDATE` -> 校验 pass 存在（404 `PASS_NOT_FOUND`）、`status=unused`、`activated_count=0`、未过兑换截止、存在加密明文、且不存在既有 grant（409 `PASS_GRANT_UNAVAILABLE`）-> 解密/重加密通行票明文 -> 创建 `pass_grants`（Fernet 密文）并标记申请 approved/review_note/delivery_mode/reviewer/reviewed_at -> `flush`（`uk_pass_grants_pass_id` 兜底并发）。
    - `delivery_mode=email`：校验与锁之后、提交之前通过注入的 `EmailSender` 发送明文通行票 + 兑换链接（`PUBLIC_WEB_BASE_URL/redeem?pass=...`）+ 非商业声明；服务层 `asyncio.wait_for` 硬超时 ≤10s；任何失败/超时记录通用 warning 后 `rollback()`（application 仍 pending、pass 仍 unused、无 grant 行、无 audit 行）并返回 503 `EMAIL_SEND_FAILED` 供管理员重试；成功写 `emailed_at`。
    - `delivery_mode=account`：不发邮件，`emailed_at=null`。
    - 写 `audit_logs`（`action=pass_application.approve`、target、before/after JSON、reason、ip、admin_user_id；JSON 仅含 `masked_pass`/pass_id/grant_id，绝不含明文）。
    - 响应为 `PassGrant`（不含 `pass_plain`）。
  - `POST .../{id}/reject`：必填 reason（1–1000，空白 422），仅 pending 可拒绝（否则 409），写 `audit_logs`（`pass_application.reject`）并返回更新后的申请。
- 发放查看：`GET /api/v1/account/pass-grants`（仅当前用户）与 `GET /api/v1/account/summary.granted_passes`：grant 状态实时计算 `unclaimed/claimed/expired/revoked`；`pass_plain` **仅当 `delivery_mode=account` 且 `status=unclaimed`** 时解密返回，其他情况一律 `null`；email 模式/他人账号永远看不到明文（IDOR 测试覆盖）。
- 加密：`app/services/crypto_service.py` 使用 Fernet；种子优先 `PASS_ENCRYPTION_KEY`，缺失时由 `JWT_SECRET_KEY` SHA-256 派生并记录 warning；密钥仅从环境变量读取、从不记录。`passes.pass_plain_encrypted` 与 `pass_grants.pass_plain_encrypted` 均为密文（测试断言不含明文且可解密还原）。

### 3.3 邮件服务

- `app/services/email_service.py`：`EmailSender` 协议 + `StubEmailSender` / `SmtpEmailSender` / `FailingEmailSender`；`build_email_sender(settings)` 依 `EMAIL_SENDER` 选择（未知值 fail-closed）。
- `smtp` 使用 `aiosmtplib` 异步发送，`SMTP_USE_SSL=true` 走 465 TLS，超时 `min(SMTP_TIMEOUT_SECONDS, 10)` 并通过 `asyncio.timeout` 硬截止；失败只记录异常类型名并抛 `EmailSendError`，不返回/记录 SMTP 响应细节与凭据。
- 配置仅读环境变量：`EMAIL_SENDER`、`SMTP_HOST`、`SMTP_PORT`、`SMTP_USE_SSL`、`SMTP_USERNAME`、`SMTP_AUTH_CODE`、`SMTP_FROM`、`SMTP_FROM_NAME`。模板包含 4 位验证码 / 通行票明文、10 分钟有效或兑换链接、非商业科研预览声明。**任何提交文件/测试/报告/日志均不含真实 SMTP 授权码**（测试用占位串 `test-auth-code-placeholder`）。

## 4. 自动化测试

```text
$ cd backend && .venv/Scripts/python.exe -m pytest -o addopts="" -q
140 passed in 116.77s
```

M5 新增测试（`tests/test_email_code.py`、`tests/test_email_sender.py`、`tests/test_pass_applications.py`）覆盖：
- 验证码发送/格式 1000–9999/HMAC 存储（非明文）/10 分钟常量/单次使用/错误尝试 5 次作废/重发/过期/冷却 429(+Retry-After)/每小时 5 次/IP 限流/防枚举一致性（含 SMTP 失败分支）/SMTP 失败不残留验证码/Redis 故障 fail-closed。
- 注册必须带验证码（旧测试全部同步更新）；找回密码完整流程、错误/过期/一次性、弱密码 422、未知邮箱统一错误、旧 refresh 撤销、旧密码 401 新密码 200。
- SMTP sender：消息构造、凭据不落日志、失败映射 EmailSendError 且不泄露异常文本/凭据、硬超时、缺配置 fail-closed、模板内容、sender 工厂、Stub 不记录正文/验证码。
- 申请：提交/列表/重复 pending 409/字段与系列白名单校验；管理员鉴权与状态筛选；account 模式发放（无邮件、响应无明文、本人个人中心可见明文、他人不可见、加密落库、审计无明文、激活后明文隐藏且状态 claimed、赎回成功）；同一 pass 不可重复发放、未知申请/pass 404、非 pending 409、revoked/expired pass 不可发放；email 模式发信成功（正文含明文与兑换链接、响应无明文、个人中心无明文、可凭邮件明文激活）；email 失败 503 且真实回滚（申请仍 pending、pass unused、无 grant/无审计残留），重试成功；reject 必填原因/审计/可重新申请。
- 既有 M0–M4 测试（140 总）全部通过；契约 v0.3.0 校验同步。

## 5. 真实服务冒烟（本地 8000 + 隧道 MySQL/Redis，EMAIL_SENDER=stub）

- `GET /api/v1/health` -> `status=ok`。
- `POST /api/v1/auth/email-code`（stub）-> 200 `{is_sent:true, expires_in_seconds:600}`；`POST /api/v1/auth/password-reset/request` -> 200 统一响应（日志不输出验证码）。
- 用户提交申请 -> 201 pending，`requested_series=["muse","muse"]` 去重为 `["muse"]`；重复提交 -> 409 `PASS_APPLICATION_PENDING`。
- 管理员生成新通行票 -> 选择该 pass 以 `delivery_mode=account` 批准 -> 200 grant（响应不含明文、`emailed_at=null`）；申请人 `/account/pass-grants` 可见明文（`unclaimed`），`/passes/redeem` 激活 200 后状态 `claimed`、`pass_plain=null`；申请列表状态 `approved`。

## 6. 部署说明（服务器 18100）

1. 同步最新 `backend/`（含迁移 0004）并安装 `requirements.txt` 新增 `aiosmtplib==3.0.2`；在服务器执行 `.venv/bin/python -m alembic upgrade head`（升至 `20261227_0004`）。
2. 服务器 `.env` 配置（真实值不入 git）：
   - `EMAIL_SENDER=smtp`（本地/测试 `stub`）
   - `SMTP_HOST=smtp.qq.com`、`SMTP_PORT=465`、`SMTP_USE_SSL=true`
   - `SMTP_USERNAME=<发件 QQ 邮箱>`、`SMTP_FROM=<发件 QQ 邮箱>`、`SMTP_FROM_NAME=Sentiluna Muse`
   - `SMTP_AUTH_CODE=<QQ 邮箱 SMTP 授权码>`（仅服务器/本地 `.env`；**旧码待用户轮换**，任何文件/文档/提交不得写入）
   - `PASS_ENCRYPTION_KEY=<独立随机强密钥>`（未设置会由 JWT 密钥派生并 warning，建议显式配置且上线后不更换，否则旧密文无法解密）
   - `SMTP_TIMEOUT_SECONDS=10`（硬上限 10s）
3. 重启单 worker（127.0.0.1:18100）；部署前建议先用 `EMAIL_SENDER=stub` 冒烟，再切 `smtp` 验证真实发信。
4. 前端需同步 v0.3.0：注册先调 `/auth/email-code` 再带 `email_code` 注册；找回密码调用新端点；申请/审核/个人中心 grant 展示按契约字段接入。
5. 与 M2 部署共用同一后端/数据库；`MODEL_ASR_BASE_URL`、`MODEL_BRIDGE_BASE_URL` 按 M2 报告配置。

## 7. 目录纪律与说明

- 修改 `backend/` 与 `contracts/`（冻结 commit `86c2119`）；未改 `frontend/`、`gpu_workers/`、`infra/`、`docs/`、根配置与根 `.env`。
- 未提交 `.env`/`.venv`/上传文件/真实密码或密钥；真实 SMTP 授权码未出现在任何代码、测试、报告或 CHANGELOG 中（仅测试占位符）。
- 与 M2-02 实现同批提交（共享 backend 文件）；两者契约 commit 各自独立（M2 `37a916c`、M5 `86c2119`）。


## 8. P0-UX 验证码邮件改版（MUSE-M5-04）

- **标题固定格式**：注册与找回密码验证码邮件 Subject 均为 `Sentiluna Muse 邮箱验证码：{4位码}`。
- **用途说明**：正文明确用途（注册：「用于注册 Sentiluna Muse」；找回密码：「用于重置密码」），中英双语并列，便于不同语言用户阅读。
- **HTML + 纯文本 fallback**：`SmtpEmailSender` 使用 `EmailMessage.set_content(text)` + `add_alternative(html, subtype="html")` 生成 `multipart/alternative`；HTML 采用 QQ 邮箱兼容的 `table` 布局 + 内联 CSS，不含外部图片/字体/脚本或外链资源。
  - 品牌头 `Sentiluna · Muse`，淡彩卡片底色 `#FCE5EF`（品牌头）/`#E4EEFF`（验证码区），墨色文字（`#1F2430`/`#141A26`，对比度 > 4.5:1）。
  - 4 位验证码使用 40px 等宽字体（Consolas / Courier New / monospace）并设置 `letter-spacing:0.3em`，居中醒目。
  - 提示「10 分钟内有效 · 仅可使用一次 · 请勿转发」（附英文提示）与「Sentiluna 非商业科研预览 · Non-commercial research preview」、`CUG刘袁缘课题组 · 中国地质大学` 署名；页脚联系邮箱 `link@cug.edu.cn`（`mailto:` 链接）。
- 纯文本 fallback 同步更新标题、用途、提示、非商业声明、课题组署名与联系邮箱。
- `EmailSender` 协议增加可选 `html_body` 参数（stub/失败/录制 sender 同步适配；通行票发放邮件继续使用纯文本）；`StubEmailSender` 仍只记录收件人/主题，日志不输出正文、验证码或凭据。
- 测试：`tests/test_email_sender.py` 与 `tests/test_email_code.py` 增加标题/HTML/纯文本/QQ 兼容（无 script/img/外链）/multipart/alternative 断言；全量 `pytest` 通过（140 passed）。未包含任何真实 SMTP 授权码。
