# MUSE-M5-01 Muse-back：邮箱验证码注册/找回密码、通行票申请与管理员审核发放、SMTP 邮件

- 里程碑：M5（用户新增需求），优先级 P0，当前主线
- 独占目录：`backend/`、`contracts/`（契约变更须 captain 批准）
- 依据：用户 2026-12-27 指示 + 现有契约 v0.2.0 / PRD Ch8、Ch15
- 数据库：MySQL 5.7.44（服务器），Redis-C 用于验证码/限流；命名规范 PRD Ch15.1

## 第一阶段：契约扩展 v0.3.0 草案（先交 captain 审批 + PR 一致性检查）

新增到 `contracts/openapi.yaml`（版本 0.3.0-draft）：
1. 邮箱验证码与注册/找回密码：
   - `POST /auth/email-code` body `{email, purpose: 'register'|'password_reset'}`：发送 4 位数字验证码到邮箱；响应统一 200（不暴露邮箱是否存在/失败细节）；限流（同 email 60s 内 1 次、每小时最多 5 次、同 IP 限流）。
   - `POST /auth/register` 增加必填 `email_code`（4 位数字）；校验通过才建账号；旧测试同步更新。
   - `POST /auth/password-reset/request` body `{email}` -> 200（发送 4 位验证码，无论邮箱是否存在统一响应）。
   - `POST /auth/password-reset/confirm` body `{email, code, new_password}` -> 200（重置成功，撤销全部 refresh token）。
   - 验证码：4 位数字 `0000–9999`（建议 1000–9999 便于识别），Redis-C 存储 `hash(email+purpose) -> {code_hash, attempts, expires_at}`，TTL 10 分钟，最多校验 5 次，成功一次性作废；错误码 `AUTH_CODE_INVALID`/`AUTH_CODE_EXPIRED`/`AUTH_RATE_LIMITED`。
2. 通行票申请与审核发放：
   - `POST /pass-applications`（登录用户）body：`contact_email`、`real_name`、`organization`（学校/单位）、`department`、`identity_type`（枚举 `student`/`teacher`/`researcher`/`other`）、`education_info`（学号/工号/主页/研究方向等，文本 ≤1000）、`reason`（申请说明 ≤1000）、`requested_series`（可选，系列 slug 数组）。返回申请记录与 `status='pending'`。
   - `GET /pass-applications/me`：本人申请列表与状态/审核备注。
   - `GET /admin/pass-applications?status=pending|approved|rejected`（仅 admin）：含申请人信息与教育资格。
   - `POST /admin/pass-applications/{id}/approve` body `{pass_id, delivery_mode: 'email'|'account', note?}`（仅 admin；`pass_id` 必须是当前 `unused` 且未发放的通行票）：事务内标记申请 `approved`、创建 `pass_grants` 记录（加密存储明文，Fernet 密钥来自 `.env` `PASS_ENCRYPTION_KEY`），若 `delivery_mode='email'` 通过 SMTP 发送明文通行票到申请人 `contact_email`；`account` 模式则不发送邮件、由个人中心展示明文。
   - `POST /admin/pass-applications/{id}/reject` body `{reason}`（仅 admin，必填原因）。
   - `GET /account/summary` 扩展返回 `granted_passes`（或新增 `GET /account/pass-grants`）：本人被发放的通行票（`masked_pass`、明文仅 `delivery_mode='account'` 且未激活时返回；已激活/过期返回状态与时间）、申请审核结果。
3. 邮件发送服务配置（`.env`，不写入任何提交文件/文档）：`SMTP_HOST=smtp.qq.com`、`SMTP_PORT=465`、`SMTP_USE_SSL=true`、`SMTP_USERNAME`、`SMTP_AUTH_CODE`（已写入服务器/本地 .env，真实授权码不得入库）、`SMTP_FROM`、`SMTP_FROM_NAME`、`EMAIL_SENDER=smtp|stub`。`stub` 仅用于测试/联调（日志打印，不返回给客户端）；生产 `smtp` 用 aiosmtplib 异步发送、超时与失败不抛 500（记录日志，接口对验证码发送失败返回 `EMAIL_SEND_FAILED` 通用错误）。
4. 审计：管理员审核/发放/拒绝写入 `audit_logs`。

## 第二阶段：实现（契约批准后）

- Alembic 迁移（MySQL 5.7）：`pass_applications`、`pass_grants`（字段/约束按 PRD Ch15；`is_*`、`_at`、`*_type`、`status`；应用层校验 + 唯一/外键兜底）。
- 验证码服务（Redis-C，原子计数、TTL、一次性）；SMTP 邮件发送（aiosmtplib 或线程池 smtplib，模板含 4 位数字、10 分钟有效、非商业声明、发件人）。
- 注册/找回密码流程改造；
- 通行票申请、管理员审核（approve 固定锁序事务、防止并发重复发放同一 pass：`SELECT ... FOR UPDATE` 锁定申请行 + pass 行）、发放记录加密（Fernet，key 由 `PASS_ENCRYPTION_KEY` 派生，缺失时由 JWT 密钥 sha256 派生并记录 warning）；
- 测试：验证码发送/过期/重试/一次性、注册需验证码、找回密码流程、申请提交与重复申请、管理员鉴权、approve/reject、同一 pass 不可重复发放、account/email 两种 delivery_mode（stub sender）、个人中心明文仅本人可见、IDOR 防护、审计日志。全部 pytest 通过。
- 交付报告 `backend/reports/M5-back.md`；部署到服务器说明。

## 约束

- SMTP 授权码/密码只放本地与服务器 `.env`，严禁写入代码、测试、报告、CHANGELOG 或任何提交文件。
- 不改变现有已冻结端点行为（除 register 增加必填 email_code）；向后兼容说明写入 CHANGELOG。
- 异步铁律；提交前 `.git/muse-git.lock`；只 `git add backend/ contracts/`。
