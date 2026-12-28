# M5 里程碑质量门禁审查报告（MUSE-M5-03）

- 结论：**APPROVE**（M5 后端 + 前端全量审查通过；可交 Muse-captain 做最终业务验收与部署）
- 审查人：Muse-PR
- 日期：2026-12-28
- 审查范围：
  - Muse-back：契约 `86c2119`（v0.3.0 冻结）+ 实现 `3e72c79`（同批含 M2-02，M2 见 `reviews/M2-02-review.md`）
  - Muse-front：`f0ccd14`（M5-02 + M2-03，仅 `frontend/`）
  - 预审：`reviews/M5-01-contract-preview.md`（v0.3.0-draft APPROVE）

## 1. 独立验证汇总

```text
backend:   backend/.venv/Scripts/python.exe -m pytest -o addopts="" -q -> 140 passed
migration: alembic current (tunnel MySQL 5.7.44) -> 20261227_0004 (head)
e2e M5:    tests/e2e/test_m5_auth_codes.py (4) + test_m5_pass_applications.py (3) -> 全部通过
frontend:  npx tsc --noEmit -> 0 错；npx vitest run -> 11 files / 43 passed；npm run build -> exit 0
clean:     临时移走 .env.local build -> 无 Mock 演示数据/演示票号、含 /api/v1、无 127.0.0.1/18090/18091
secrets:   git grep 旧 SMTP 授权码/真实码字面量 -> 0；git log --all -S <旧码> -> 0（历史已清理）；
           .env 未被跟踪；前端/reports/scripts 无 SMTP 密钥字面量
```

> 环境备注：M5 e2e 首次运行时遇到一次瞬时 503 "verification service temporarily unavailable"（注册消费验证码阶段，疑似 Redis/隧道瞬时抖动），独立重试与后续运行均正常；非可复现代码缺陷，建议运维侧关注隧道稳定性。测试覆盖期间达到过 email-code IP 限流上限（20/h），重复运行会按设计 skip（单次完整运行约 8 个发码请求，在限额内）。

## 2. 后端 M5 审查（3e72c79）

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 契约实现一致（v0.3.0） | PASS | 新增端点/字段/错误码与冻结契约一致；`RegisterRequest.email_code` 必填（缺失 422，实测）；`email-code` 响应严格 `{is_sent:true,expires_in_seconds:600}`；`PasswordResetResult{is_reset:true}`；申请/审核/grants 字段与 `PassApplication`/`PassApplicationAdmin`/`PassGrant`/`AccountPassGrant` 对齐；e2e 实测通过 |
| 验证码安全 | PASS | `email_code_service.py`：1000–9999 `secrets`；Redis 仅存 64-hex `HMAC-SHA256(jwt_secret, purpose:email:code)`（e2e 通过 Redis 读取验证为 64-hex 并可用独立 HMAC 暴力匹配；Redis 中无 4 位明文）；TTL 600s；成功 GET+DEL 原子单次消费（DEL==1 胜出）；错误 attempts 最大 5（e2e 5 次错误后正确码也失败）；Redis 异常 fail-closed（503）；限流 1/email/60s + 5/email/h + 20/IP/h（e2e 60s 冷却 429 + `Retry-After`）；发送失败清理 code/cooldown 键 |
| 防枚举 | PASS | `email-code` 与 `password-reset/request` 对存在/不存在邮箱均实际尝试发信并返回完全相同 200 body（e2e 对比 known vs unknown 响应一致）；SMTP 失败均 503 `EMAIL_SEND_FAILED`；未知邮箱与错误码在 confirm 返回相同 400 `AUTH_CODE_INVALID` 相同 message（e2e 对比）；响应不含验证码（e2e 断言），Stub 日志仅收件人/主题 |
| 注册/找回密码 | PASS | 注册先消费 code 再建账号（e2e 通过）；重置密码：密码强度与注册一致（`PasswordResetConfirmRequest` 422 拦截弱密码且不消耗 code）；成功更新 Argon2 哈希并撤销全部 `auth_sessions` refresh token（e2e 旧密码 401、新密码 200、旧 refresh 401）；code 重放失败；未知邮箱统一错误 |
| 通行票申请 | PASS | 仅登录（未登录 401）；`PassApplicationCreateRequest` extra=forbid/字段长度/EmailStr/identity_type 枚举/`requested_series` 五系列白名单+去重（e2e `["muse","muse","world"]`→`["muse","world"]`，非法/超长/空白 422）；单 pending 强制：用户行 `FOR UPDATE` + 锁定读查 pending（e2e 重复 409 `PASS_APPLICATION_PENDING`）；`/me` 仅本人；`/admin/pass-applications` 仅 admin（普通用户 403、未登录 401） |
| 审核/发放 | PASS | approve 固定锁序：application `FOR UPDATE` → `pending` 校验 → pass `FOR UPDATE` → `unused/activated_count=0/未过期/有密文/existing grant` 校验（全部在当前读下）；`uk_pass_grants_pass_id` + `uk_pass_grants_application_id` 兜底；e2e 并发：同申请两 pass 仅 1 成功（200+409 无 500，DB 1 grant）；两申请同一 pass 仅 1 成功（DB pass grant=1）；已发放 pass 再审 409 `PASS_GRANT_UNAVAILABLE`；未知申请/pass 404；reject `reason` 空白 422、必填、非 pending 409；approve/reject 均写 `audit_logs`（e2e 校验 admin_user_id 且不含明文） |
| 明文加密与 IDOR | PASS | `passes.pass_plain_encrypted`/`pass_grants.pass_plain_encrypted` Fernet（`PASS_ENCRYPTION_KEY` 或 JWT 派生 + warning）；e2e 读取 DB 密文验证不含明文且可用 Fernet 解密回原文；approve 响应 `PassGrant` 无 `pass_plain` 字段/全文无明文；account 模式个人中心/`account/summary.granted_passes` 仅本人可见明文，激活后 `pass_plain=null`、`status=claimed`；email 模式 `emailed_at` 非空、响应/个人中心永不见明文；用户 B 看不到用户 A 的 grant（IDOR e2e）；审计日志无明文 |
| 邮件服务 | PASS | `EmailService`：`EMAIL_SENDER=stub|smtp`，未知值 fail-closed；SMTP 用 `aiosmtplib` + `asyncio.timeout`（≤10s）异步发送，失败仅记录异常类型名并抛 `EmailSendError`，不泄露凭据/响应细节；模板含 4 位码/通行票明文/有效期/兑换链接/非商业声明；e2e 以 stub 验证 email 模式流程；单元测试 `RecordingEmailSender` 覆盖正文含明文与兑换链接、失败回滚（申请 pending、pass unused、无 grant/无 audit）、超时/缺配置失败 |
| 迁移/命名（MySQL 5.7） | PASS | `0004` 新增 `passes.pass_plain_encrypted`、`pass_applications`、`pass_grants`：复数 snake_case、`id` CHAR(36)、`_at`、`is_*`/`*_type`/`status`、显式 `pk_/fk_/uk_/ck_/idx_`（`ck_pass_applications_identity_type/status/delivery_mode`、`ck_pass_grants_delivery_mode`、`uk_pass_grants_pass_id/application_id`）；无 JSONB/gen_random_uuid/asyncpg；应用层校验+测试覆盖；`alembic current` = 0004 head |
| 异步/错误/日志 | PASS | SMTP/Argon2/文件 IO 不阻塞事件循环；HTTP 错误不泄露内部细节；日志/响应不打印 code/密码/通行票明文/SMTP 凭据；旧 M0–M4 测试全部保持通过（140 total） |
| SMTP 密钥与历史 | PASS | 当前 `git grep` 0 命中；历史扫描 `git log --all -S` 0 命中（filter-repo 已清理）；用户已轮换 SMTP 授权码；`.env` 未跟踪；报告/测试仅占位符 |

## 3. 前端 M5 审查（f0ccd14，仅 frontend/）

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 工程与契约 | PASS | `tsc --noEmit` 0 错；`vitest` 11 文件 **43 passed**（新增 countdown/contacts/m5 mock 全流程/错误码/i18n 测试）；`npm run build` exit 0；无 `.env.local` clean build 无 Mock/硬编码；`endpoints.ts` 与 `types.ts` 对接 v0.3.0 全部端点/字段（`sendEmailCode`、`requestPasswordReset`、`confirmPasswordReset`、`passApplications.create/mine`、`account.passGrants`、`admin.listPassApplications/approvePassApplication/rejectPassApplication`；`RegisterRequest.email_code`） |
| 注册验证码 | PASS | `/register` 发送验证码（60s 倒计时按钮禁用 `useCountdown`）、4 位数字输入（`inputMode="numeric"`、`autocomplete="one-time-code"`、正则 `^\d{4}$`）、提交带 `email_code`；`AUTH_CODE_INVALID/EXPIRED/RATE_LIMITED/EMAIL_SEND_FAILED` 经 `errorText` 本地化；Mock 测试覆盖 |
| 找回密码 | PASS | `/forgot-password` 统一提示「若邮箱存在已发送」；4 位码 + 新密码（强度前端校验）；成功跳 `/login?reset=1`；登录页「忘记密码？」入口；i18n 双语；路由公开 |
| 通行票申请 | PASS | `/apply-pass` 受 `ProtectedRoute` 登录保护；表单字段/长度/身份枚举/系列多选与 v0.3.0 一致；提交后展示 pending 与我的申请列表（状态/审核备注）；未登录 401 跳转；390×844 布局与浮雕/淡彩规范 |
| 个人中心 grants | PASS | `/account` 对接 `granted_passes` + `/account/pass-grants`：account 模式未激活显示等宽明文 +「去激活」调 `/passes/redeem`（UUID `Idempotency-Key`）；email 模式显示发放模式/发送时间/状态、无明文；claimed/expired/revoked 状态展示；与我的申请状态并列展示；不泄露他人数据（接口隔离） |
| 管理端审核 | PASS | `/admin/pass-applications` 路由 `requireAdmin`；非 admin 403/未登录跳登录；列表 pending/approved/rejected 筛选，展示申请人/教育资格/说明；通过弹窗从 `/admin/passes?status=unused` 选择未使用票 + `delivery_mode=email|account` + 备注；拒绝必填原因；操作后刷新与错误码本地化；`AdminNav` 已加入口 |
| 页脚联系方式 | PASS | `constants/contacts.ts` 精确值：`link@cug.edu.cn`（`mailto:`）、`17857509001`（`tel:`）、`https://github.com/Linkliketo/Muse-v0.1`；`SiteFooter` 外部 GitHub 链接 `target="_blank" rel="noreferrer noopener"`；与非商业声明、「CUG刘袁缘课题组」淡彩署名并列；390×844 可换行不溢出（`contacts.test.ts` + 前端报告 390×844 截图/脚本） |
| 视觉规范回归 | PASS | 延续 M4-07 §8：容器平面、控件浮雕/淡彩、移动端平→凸、无旧 chip 色；M5 新增页面/弹窗通过 `soft_emboss_screens.py`（报告 PASS） |
| 安全/目录 | PASS | 提交仅 `frontend/` 32 文件；无 `.env.local`/截图/构建产物入库；前端/reports/scripts 无 SMTP 密钥字面量；不在前端存 SMTP 配置 |

## 4. 非阻塞建议（P2，可后续迭代，不阻塞 M5 APPROVE）

1. **`EMAIL_SENDER` 默认值（`backend/app/core/config.py`）**：默认 `stub`。生产若漏配 `EMAIL_SENDER=smtp` 会静默成功但不真实发信（含 approve email 模式会置 `emailed_at`）。建议改为 fail-closed（默认空→FailingEmailSender / 或启动时若 `MUSE_ENV=production` 且 stub 则 warning/失败），并在服务器部署验收中核对 18100 `.env` 的 `EMAIL_SENDER=smtp` 与 SMTP 配置（不打印值）。
2. **`password-reset/confirm` 无独立 IP 限流**（`backend/app/api/v1/auth.py`）：当前依赖单码 5 次尝试 + 发送限流；建议增加 IP/账号级确认限流以统一防爆破。
3. **`/pass-applications` 提交未显式限流**：当前仅单 pending 约束；建议按用户/IP 限流防重复提交被拒后的刷接口。
4. **注册消费验证码先于重复邮箱检查**：重复邮箱注册会消耗有效验证码并返回 409；可按需先查邮箱是否存在（注意防枚举权衡，当前行为可接受）。
5. **`approve` 事务内发信**：已按契约 ≤10s 硬超时并失败回滚；若 SMTP 成功后 DB commit 异常仍可能出现「邮件已发但 grant 未落库」的极窄窗口（返回 503 供重试），建议后续采用 outbox/发信幂等键进一步收敛。
6. **`get_account_grants` N+1 查询**：按 grant 逐个查 redemption；数量大时可批量查询优化。

## 5. 上线前检查清单（交 captain）

1. 服务器部署 `3e72c79` + 前端 `f0ccd14`；执行 `alembic upgrade head`（到 `20261227_0004`）；`EMAIL_SENDER=smtp`、`SMTP_*`（授权码仅服务器 `.env`，已轮换）、`PASS_ENCRYPTION_KEY`（上线后不更换）、`MODEL_ASR_BASE_URL=18091`/`MODEL_BRIDGE_BASE_URL=18092`。
2. 历史清理已完成（origin main 已 force push；`git log -S` 0）；确认本地/服务器 `.env` 权限与不进 git。
3. 真机/浏览器验证：注册验证码收发（真实 QQ SMTP 一次）、忘记密码、申请→管理员审核（email/account）、个人中心明文/激活、页脚三链接、390×844 浅/深色与浮雕规范。

## 6. 结论

**M5（后端 + 前端）APPROVE**，可交 Muse-captain 最终业务验收与部署。M2 后端/前端详见 `reviews/M2-02-review.md`。
