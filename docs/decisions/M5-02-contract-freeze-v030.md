# 决策记录：M5 契约扩展 v0.3.0 冻结

- 日期：2026-12-27
- 决策人：Muse-captain
- 预审：Muse-PR `reviews/M5-01-contract-preview.md` -> APPROVE（commit 4242012）
- 草案：Muse-back commit e550f36（openapi 31 paths / 69 schemas）

## 批准内容

1. `POST /auth/email-code`（purpose `register`/`password_reset`）、`POST /auth/password-reset/request`、`POST /auth/password-reset/confirm`；`POST /auth/register` 增加必填 `email_code`（breaking change 已在 CHANGELOG 注明）。
2. 通行票申请与审核：`POST /pass-applications`（重复 pending 409 `PASS_APPLICATION_PENDING`）、`GET /pass-applications/me`、`GET /admin/pass-applications?status=`、`POST /admin/pass-applications/{id}/approve`（`pass_id` + `delivery_mode` `email|account` + `note`；固定锁序事务；email 发送失败回滚并返回 503 `EMAIL_SEND_FAILED`；响应不回显明文）、`POST /admin/pass-applications/{id}/reject`（必填 `reason`）。
3. `GET /account/pass-grants` 与 `AccountSummary.granted_passes`。
4. 错误码：`AUTH_CODE_INVALID`、`AUTH_CODE_EXPIRED`、`EMAIL_SEND_FAILED`、`PASS_APPLICATION_PENDING`、`PASS_APPLICATION_NOT_PENDING`、`PASS_GRANT_UNAVAILABLE`。
5. 验证码：4 位 1000–9999、带密钥 hash 存 Redis-C、TTL 600s、最多 5 次、一次性原子消费、防枚举统一 200；SMTP 配置仅环境变量名，无任何真实授权码。

## 执行要求（PR 预审报告 §2 的 7 条）

- Muse-back：升版本 `0.3.0` + `contracts/CHANGELOG.md` 记录冻结，按报告 §2 实现；重点：防枚举与 503 失败响应一致；验证码带密钥 hash + 原子一次性；`requested_series` 五系列白名单；approve 事务内发信硬超时 + 失败真回滚；单 pending 并发锁 + `pass_grants.pass_id` 唯一兜底；reset 撤销全部 refresh token。
- Muse-front：以冻结 v0.3.0 对齐 M5 页面字段。
- 安全：真实 SMTP 授权码/密码严禁写入任何提交文件、测试、报告、CHANGELOG；历史中已泄露的授权码待用户轮换并同意后清理。
