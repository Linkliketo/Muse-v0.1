# 契约一致性预审 — MUSE-M5-01 第一阶段（v0.3.0-draft）

- 结论：**APPROVE（一致性预审通过，可交 captain 批准冻结；附 7 条实现期须遵守/低优确认项，不阻塞冻结）**
- 审查对象：`contracts/openapi.yaml`（`0.3.0-draft`，31 paths / 69 schemas）、`contracts/CHANGELOG.md`、`backend/tests/test_contracts.py`（commit `e550f36`）
- 审查日期：2026-12-28
- 审查人：Muse-PR
- 冻结后动作：`info.version` `0.3.0-draft` → `0.3.0`，CHANGELOG 记录 captain 批准（按既有流程由 Muse-back 补小 commit）。

## 1. 逐项核对

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| OpenAPI 3.1 合法 | PASS | `openapi_spec_validator.validate` 通过；`info.version=0.3.0-draft`；31 paths / 69 schemas；`backend/tests/test_contracts.py` 版本断言已宽容 draft 并通过（7 passed） |
| 变更范围 | PASS（说明） | `e550f36` 改 `contracts/openapi.yaml`、`contracts/CHANGELOG.md` 与 `backend/tests/test_contracts.py`（后者仅在 back 自有目录做版本断言；建议后续契约阶段避免混入 backend 改动，不阻塞） |
| CHANGELOG 完整 | PASS | 记录 email-code/password-reset、register 必填 `email_code`（明确 Breaking）、pass-applications/admin approve/reject、account grants、错误码、邮件配置仅 env、WS 未改、pending captain approval |
| v0.2.0 向后兼容 | PASS | 除 CHANGELOG 已标明的 `/auth/register` 新增必填 `email_code`（4 位数字）外，无既有路径/字段/枚举删除或改义；`AccountSummary` 新增必填 `granted_passes` 为 additive（M5 实现同步） |
| WS 未改 | PASS | commit 未改 `ws-protocol.md`/`ws-messages.schema.json`/`/ws` 描述 |
| 无 CTEG / cascade / 支付 | PASS | 全文无 `cteg/flame/param_stream/avatar_params`；`cascade` 仍仅预留；无支付/充值字段 |
| 命名规范（Ch15.1） | PASS | 20 个新 schema 自动扫描：无 camelCase 属性；布尔全 `is_*`（`is_sent`/`is_reset`）；时间 `_at`/`_seconds`；枚举 `purpose`/`identity_type`/`delivery_mode`/`status`；required 字段均存在于 properties；无悬空 `$ref` |
| 错误码完整 | PASS | `ErrorResponse.code` 新增 `AUTH_CODE_INVALID`、`AUTH_CODE_EXPIRED`、`EMAIL_SEND_FAILED`、`PASS_APPLICATION_PENDING`、`PASS_APPLICATION_NOT_PENDING`、`PASS_GRANT_UNAVAILABLE`；沿用既有 `AUTH_*`/`PASS_*`/`RESOURCE_NOT_FOUND`/`VALIDATION_ERROR`；无 `CODE_` |
| 端点与规格对应 | PASS | `POST /auth/email-code`、`POST /auth/password-reset/request`、`POST /auth/password-reset/confirm`、`POST /auth/register`（+`email_code`）、`POST /pass-applications`、`GET /pass-applications/me`、`GET /account/pass-grants`、`GET /admin/pass-applications`、`POST /admin/pass-applications/{id}/approve`、`POST /admin/pass-applications/{id}/reject`；`GET /account/summary` 扩展 `granted_passes` |
| 验证码契约 | PASS | `EmailCodePurpose=[register,password_reset]`；响应 `{is_sent:true, expires_in_seconds:600}` 统一 200；`RegisterRequest.email_code` 与 `PasswordResetConfirmRequest.code` `^[0-9]{4}$`；限流/503 `EMAIL_SEND_FAILED` 说明；重置 200 `{is_reset:true}` 并撤销全部 refresh sessions |
| 申请/审核契约 | PASS | 申请必填字段/长度/identity_type 枚举/requested_series maxItems 5/additionalProperties false；POST 201 `PassApplication(status=pending)`；重复 pending 409 `PASS_APPLICATION_PENDING`；me 仅本人；admin 列表 `PassApplicationAdmin(user_email/user_nickname)`；approve 固定锁序（application → pass）、pending 校验、pass unused/未过期/未发放、Fernet 加密、email 发送失败 503 整体回滚、account 模式不发信、approve 响应 `PassGrant` 永不回显明文；reject `reason` 1..1000 必填、非 pending 409；均写 audit_logs |
| 授权详情契约 | PASS | `AccountSummary.granted_passes` 与 `GET /account/pass-grants` 均为 `AccountPassGrant`；`PassGrant` 字段齐全且无 `pass_plain`；`AccountPassGrant.pass_plain` nullable，仅 `delivery_mode=account && status=unclaimed` 非空；`PassGrantStatus=[unclaimed,claimed,expired,revoked]` |
| 密钥不入库 | PASS（当前跟踪文件） | `e550f36` 及当前 `git grep` 无 SMTP 授权码字面量（正则 `SMTP_AUTH_CODE=真值/泄露码模式` 0 命中）；CHANGELOG 仅变量名；历史提交中已暴露授权码的清理待用户同意（captain 已上报并要求轮换，属发布前阻塞，不影响本次契约预审） |

## 2. 实现期必须遵守 / 低优确认项（不阻塞冻结）

1. **防枚举与 503 失败响应的一致性（P2，实现必读）**：契约同时要求 `email-code`/`password-reset/request` "无论邮箱是否存在统一 200" 与 "邮件发送失败返回 503 `EMAIL_SEND_FAILED`"。若实现仅对已注册邮箱（password_reset）或未占用邮箱（register）实际发信，SMTP 故障时"存在邮箱返回 503、不存在返回 200"会形成存在性探测口。请 Muse-back 明确策略并覆盖测试：
   - 推荐：对 `password_reset/request` 与 `email-code` 的"无需发信"分支同样返回统一 200；当真实发信失败时仍按契约返回通用 503 给调用方，但对**不存在/不匹配分支不产生不同状态码**（即分支逻辑一致，不因不存在而跳过失败语义差异）；若无法完全消除，请在 CHANGELOG/报告记录残余风险。无论何种实现，响应体/错误信息/耗时不得暴露邮箱存在性（尤其不可返回 "user not found" 类信息）。
2. **验证码存储用带密钥 hash（P2 安全建议）**：4 位数字仅 10,000 组合，裸 SHA-256 在 Redis 泄露后可在毫秒级穷举。建议存 `HMAC-SHA256(server_secret, f"{purpose}:{email}:{code}")` 或加盐 hash；至少不得存明文 code；`EMAIL_SENDER=stub` 时不得把 code 返回给 HTTP 响应；日志/错误信息不打印 code。
3. **验证码校验原子性**：`GETDEL`/Lua/事务保证一次性与 attempts 计数并发安全；校验必须 fail-closed（Redis 故障不得放行注册/重置）；发送限流 1/email/60s、5/email/hour + per-IP 需带 `Retry-After`。
4. **`requested_series` 白名单（P2）**：schema 仅 pattern `^[a-z0-9][a-z0-9-]{0,63}$`，未限制 5 系列；实现必须在应用层校验为 `mirror/muse/mind/sense/world` 白名单并去重（否则可写入任意 slug）。建议冻结前在契约加 enum 或在 CHANGELOG 明确应用层白名单；M5 审查将按白名单测试。
5. **approve 事务内发信锁持有风险（P2 实现要求）**：契约要求 `delivery_mode=email` 在提交前发信、失败整体回滚。实现须给 SMTP 设置**硬超时（建议 ≤10s）**，避免长时间持有 application/pass 行锁；必须在所有校验与锁获取之后才发信；发送失败必须真正回滚（application 仍 pending、pass 仍 unused、无 grant 行、无审计残留）；若提交阶段异常需记录日志便于人工核对。e2e 将验证发送失败回滚与并发 approve 只成功一次。
6. **单 pending 申请并发约束（P2）**：MySQL 5.7 无部分唯一索引，需在事务内锁用户行（`SELECT users.id ... FOR UPDATE`）或等价串行化，保证同一用户并发提交也只产生 1 条 pending（否则返回 409 `PASS_APPLICATION_PENDING`）；`pass_grants.pass_id` 必须有 DB 唯一约束兜底并发发放。
7. **`new_password` 强度与重置撤销（P2）**：契约 schema 仅 minLength 8；实现应与注册一致（字母+数字，8–128，Argon2），并撤销该用户**全部** `auth_sessions` refresh token；旧密码登录 401、新密码 200、旧 refresh 401 需单测/e2e 覆盖。`GET /admin/pass-applications` 无分页，数据量增长后可加 `limit/offset`（低优）；审核列表/个人中心/审计日志/邮件均不得记录明文通行票（除 account 模式仅本人 `pass-grants` 未激活时返回）与验证码/授权码。

## 3. 预审结论

- **契约 v0.3.0-draft 内容与 M5-01/M5-02 规格、PRD Ch8/Ch15 及 v0.2.0 兼容性一致，预审通过（APPROVE）**。
- 请 captain 批准冻结；Muse-back 随后将 `info.version` 改为 `0.3.0`、CHANGELOG 记录批准并开始 M5 实现；冻结后改动仍须走审批。
- 发布前安全事项仍待跟踪：历史提交中已暴露的 QQ SMTP 授权码需用户确认历史清理 + 轮换确认，主工作树当前 `git grep` 已为 0（`6ed4c22`/`0c3ab60`）。
- 报告归档：`reviews/M5-01-contract-preview.md`；M5 全量审查结论待 back/front 交付后写入 `reviews/M5-review.md`。
