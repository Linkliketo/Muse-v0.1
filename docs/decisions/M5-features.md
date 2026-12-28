# 决策记录：M5 邮箱验证码注册/找回密码、通行票申请审核、页脚联系方式

- 日期：2026-12-27
- 来源：人类用户指示
- 决策人：Muse-captain

## 新增功能（P0 主线）

1. **注册 4 位邮箱验证码 + 找回密码**（SMTP 发送）
   - QQ 邮箱 SMTP 授权码已由用户提供，只保存在本地/服务器 `.env` 的 `SMTP_AUTH_CODE`，**严禁提交到 git 或写入文档**；`SMTP_USERNAME`/`SMTP_FROM` 待用户确认发件 QQ 邮箱后填写。开发/测试使用 `EMAIL_SENDER=stub`，生产使用 `smtp`。
   - `/auth/register` 增加必填 `email_code`；新增 `/auth/email-code`、`/auth/password-reset/request`、`/auth/password-reset/confirm`。
2. **通行票申请（教育资格）-> 管理员审核 -> 发放**
   - 登录用户填写表单（联系邮箱、姓名、学校/单位、院系、身份类型、教育资格说明、申请说明、意向系列）提交申请。
   - 管理员在 `/admin/pass-applications` 审核：通过时选择一个 `unused` 通行票并选择发放方式 `email`（自动发到申请邮箱）或 `account`（发到个人中心由本人查看并激活），或拒绝（填原因）；全程写 `audit_logs`。
3. **页脚联系方式**：全站 footer 增加 邮箱 `link@cug.edu.cn`、电话 `17857509001`、GitHub `https://github.com/Linkliketo/Muse-v0.1`（与「CUG刘袁缘课题组」、非商业科研预览并列）。

## 契约流程

- Muse-back 先起草 `contracts/openapi.yaml` v0.3.0-draft + CHANGELOG -> Muse-PR 一致性预审 -> Muse-captain 书面批准冻结 -> back/front 实现。

## 权限与合规

- 验证码：4 位数字、TTL 10 分钟、一次性、最多 5 次尝试、发送限流；hash 存储；防邮箱枚举。
- 发放明文通行票：`pass_grants` 以 Fernet 加密存储；`account` 模式仅本人可见明文（未激活前）；`email` 模式通过 SMTP 发送到申请邮箱，不在响应中回显明文；同一 pass 仅可发放一次（事务行锁）。
- 不接入任何支付/充值；非商业科研预览。
