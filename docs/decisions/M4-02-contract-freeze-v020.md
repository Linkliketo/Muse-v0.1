# 决策记录：M4 契约扩展 v0.2.0 冻结

- 日期：2026-12-27
- 决策人：Muse-captain
- 预审：Muse-PR `reviews/M4-01-contract-preview.md` -> APPROVE（commit a8601d0）
- 草案：Muse-back commit a9853cd（openapi 22 paths / 49 schemas）

## 批准内容

1. 新增端点：`POST /passes/preview`、`POST /passes/redeem`（请求头 `Idempotency-Key`）、`GET /account/summary`、`POST /series/{slug}/subscribe`、`GET/POST /admin/passes`、`GET /admin/passes/batches`、`GET/PATCH /admin/models/{id}`（补 GET 与 `AdminModelPatchRequest.reason`）。
2. `ModelSummary` / `SessionCreated` / `TurnMp4Response` 增加 `is_ai_generated=true` 与 `non_commercial_notice` 字段；`POST /sessions` 无有效资格时返回 `PASS_REQUIRED`，过期资格 `ENTITLEMENT_EXPIRED`，配额 `QUOTA_EXCEEDED`。
3. pass 接口错误 HTTP 映射：未登录 401 `PASS_LOGIN_REQUIRED`；404 `PASS_NOT_FOUND`；409 `PASS_ALREADY_REDEEMED`/`PASS_EXHAUSTED`；410 `PASS_EXPIRED`；403 `PASS_REVOKED`；429 `AUTH_RATE_LIMITED`。
4. preview 仅返回适用模型名（`name_zh`/`name_en`）等最小字段，不含批次/备注/人数，且不泄露未上线模型名。
5. 管理端生成通行票响应一次性返回明文 + `masked_pass` + `invite_url`（域名取 `PUBLIC_WEB_BASE_URL`，默认 `https://sentiluna.linkling.cn`）；列表与资格仅掩码。
6. WS 契约未改；v0.1.0 向后兼容；无 CTEG、无 cascade 实现、无支付/充值逻辑。

## 执行要求

- Muse-back：按预审报告 §2 的 6 条实现期要求实现；将版本升为 `0.2.0` 并在 `contracts/CHANGELOG.md` 记录后开始 M4 实现。
- Muse-front：以 `contracts/openapi.yaml` v0.2.0 为准对齐 M4 页面字段，不新增未入契约字段；`PUBLIC_WEB_BASE_URL` 已加入 `.env.example` 与服务器 `.env`。
- 冻结后任何契约变更须重新走 Muse-PR 检查 + Muse-captain 批准流程。
