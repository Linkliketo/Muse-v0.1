# 契约一致性预审 — MUSE-M4-01 第一阶段（v0.2.0-draft）

- 结论：**APPROVE（一致性预审通过，可交 captain 批准冻结；附 6 条实现期须遵守/低优确认项，不阻塞冻结）**
- 审查对象：`contracts/openapi.yaml`（`0.2.0-draft`，22 paths / 49 schemas）、`contracts/CHANGELOG.md`（commit `a9853cd`）
- 审查日期：2026-12-27
- 审查人：Muse-PR
- 冻结后动作：版本号 `0.2.0-draft` → `0.2.0`，CHANGELOG 记录 captain 批准（按既有流程由 Muse-back 补小 commit）。

## 1. 逐项核对

### 1.1 版本、范围与流程

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| OpenAPI 3.1 合法 | PASS | `openapi_spec_validator.validate` 通过；`info.version=0.2.0-draft`；22 paths / 49 schemas |
| 变更范围仅契约 | PASS | `a9853cd` 仅改 `contracts/openapi.yaml` 与 `contracts/CHANGELOG.md` |
| CHANGELOG 完整 | PASS | 记录 passes/preview+redeem、account/summary、series subscribe、admin/passes+batches、admin/models/{id} GET、AdminModelPatchRequest.reason、AI 标识、canAccess 说明、WS 未改；标注 pending captain approval |
| v0.1 既有路径/枚举向后兼容 | PASS | 无既有 path/字段/枚举被删改；新增字段见 §2.1（实现需同步，见实现要求） |
| WS 协议未改 | PASS | `ws-protocol.md` / `ws-messages.schema.json` 未在 diff 中；`/ws/v1/sessions/{session_id}` 描述不变 |
| 无 CTEG / cascade 实现残留 | PASS | 全文无 `cteg/flame/param_stream/3d_render/avatar_params`；`interaction_mode` 仍为 `voice_direct` + `cascade`（仅预留、400 `MODEL_UNSUPPORTED_MODE` 说明保留） |
| 无真实支付/充值 | PASS | 全文 `payment`/`recharge` 仅出现于 "no payment or recharge logic/endpoints" 声明；无支付/订单/价格/充值端点或字段 |
| 命名规范（PRD Ch15.1） | PASS | 20 个新 schema 自动扫描：无 camelCase 属性；布尔全 `is_*`；时间 `_at`/`_date`；时长 `duration_hours`/`_ms`；枚举 `ticket_type`/`scope_type`/`status`；required 字段均存在于 properties；错误码全在 `ErrorResponse.code` 枚举中 |
| 仅掩码 / 明文仅一次 | PASS | `PassListItem`/`PassBatch`/`PassPreview` 均无 `pass_plain`/`pass_hash`；明文与 `invite_url` 仅在 `PassCreated`（`AdminPassGenerationResponse`，201 创建响应）出现；`EntitlementSummary.source_masked_pass` 仅掩码 |
| 错误码 HTTP 映射 | PASS | preview/redeem：401 登录(`PASS_LOGIN_REQUIRED`)/无效 token、403 `PASS_REVOKED`、404 `PASS_NOT_FOUND`、409 `PASS_ALREADY_REDEEMED`/`PASS_EXHAUSTED`、410 `PASS_EXPIRED`、422 `VALIDATION_ERROR`、429 `AUTH_RATE_LIMITED`；admin 401/403/404/422；subscribe 404/422/429；均与 `ErrorResponse.code` 枚举一致 |
| 新增端点与 M4-01 规格对应 | PASS | `POST /passes/preview`、`POST /passes/redeem`（`Idempotency-Key` header required，uuid）、`GET /account/summary`、`POST /series/{slug}/subscribe`、`GET/POST /admin/passes`、`GET /admin/passes/batches`、`GET/PATCH /admin/models/{id}`（新增 GET）、`PATCH` 的 `reason` 字段 |
| 合计 22 paths 与新增 6 条目 | PASS | 原 16 + `/passes/preview`、`/passes/redeem`、`/account/summary`、`/series/{slug}/subscribe`、`/admin/passes`（GET/POST）、`/admin/passes/batches`（GET） |

### 1.2 关键 schema 设计核对

| 项 | 结果 | 说明 |
| --- | --- | --- |
| `PassBatchCreateRequest` 潮汐票约束 | PASS（契约层说明） | `duration_hours` 允许 null 供涌浪票省略，描述明确 `tide_pass` 必填 1..8760 且由应用层强制（MySQL 5.7 CHECK 不生效）；`is_unlimited_quota`/`max_concurrency` 默认值（潮汐 true/3、涌浪 false/1）与 `allowed_targets`/`scope_type` 一致性描述完整 |
| `RedeemResult` 幂等语义 | PASS | `{entitlement, is_replayed}`；同 user + `Idempotency-Key` 重放返回原 entitlement 且 `is_replayed=true`；`IdempotencyKey` 为必填 header（uuid） |
| `EntitlementSummary` | PASS | 独立快照字段齐全；`status` 描述明确 `expires_at <= now` 计算为 expired；`source_masked_pass` 仅掩码 |
| `AccountSummary` | PASS | `user`/`role`/`entitlements`/`usage_today`/`models`（ModelSummary 含 `can_use_now`/`required_action`）；`usage_date` 符合 `_date` 规范 |
| `series subscribe` | PASS | 公开、幂等、重复返回 200 `is_subscribed=true`；slug 未知 404 `RESOURCE_NOT_FOUND`；无 unsubscribe_token 泄露 |
| AI 标识 | PASS | `ModelSummary`/`SessionCreated`/`TurnMp4Response` 均新增必填 `is_ai_generated`（const true）与 `non_commercial_notice` |
| `canAccess` 说明（`POST /sessions`） | PASS（与 captain 已同意的 4 点一致） | free 放行（有覆盖涌浪票时取最高日额度，否则 free_user_quota）；pass_required 需有效覆盖资格（tide 直接放行/无限日额度；swell 取最高日额度，平额最早到期）；不叠加；无有效覆盖资格 403 `PASS_REQUIRED`，仅过期 403 `ENTITLEMENT_EXPIRED`；日额度不足 429 `QUOTA_EXCEEDED`；unrestricted 不得绕过 draft/internal/maintenance/archived |
| `AdminModelPatchRequest` | PASS | 新增 `reason`（maxLength 500）记录 audit_logs；保留原字段 |

## 2. 实现期要求 / 非阻塞确认项（不阻塞本次冻结）

1. **新必填 AI 标识字段的落地时序（P2，实现同步）**：`ModelSummary`/`SessionCreated`/`TurnMp4Response` 变为必填 `is_ai_generated`+`non_commercial_notice`，v0.1.0 现有 backend/frontend 响应尚未包含。M4 实现必须同步补齐（`GET /models`、`GET /account/summary.models`、`GET /admin/models*` 的 AdminModel 继承 ModelSummary 也需带这两个字段），部署时以 M4 完整版本上线，避免线上 v0.1 前端/后端对着 v0.2.0 契约缺字段。
2. **`QuotaConfig` 必填键与 M1 应用层校验对齐（P2，建议冻结前顺手在 description 注明）**：M1 `validation.py` 对非空 `quota_config` 要求同时含 `daily_turns`/`daily_video_seconds`/`max_concurrency` 三键，而 `QuotaConfig` schema 未标 required。请 Muse-back 在 M4 实现中保持一致（建议在 `QuotaConfig` 增加 required 或在 description 注明三键必填），前端构造请求时带全三键，避免契约合法而服务端 400。
3. **preview 返回的 `applicable_models`/`allowed_targets` 与未上线模型（P2，安全实现要求）**：若管理员为 `restricted` 票配置了 `model:<draft/internal>` 目标，preview/`applicable_models` 不应向普通用户泄露未上线模型名称/存在性。实现时请只对 portal 可见状态返回模型名称（或对不可见目标返回通用目标标识）；`unrestricted` 同样不得越权访问未上线模型。`PassPreview` 字段本身不阻塞。
4. **未登录错误码覆盖（P2，实现要求）**：`/passes/preview|redeem` 缺少/无效 Authorization 时必须返回 401 `PASS_LOGIN_REQUIRED`（而非 M1 通用 `AUTH_REQUIRED`），`tests/e2e` 将据此断言。
5. **`AdminModelPatchRequest` 仅含 `reason`（低）**：`minProperties: 1` 允许只传 `reason` 无实际变更；实现时请返回 400 `VALIDATION_ERROR` 或明确 no-op 不写审计，避免产生空变更审计记录。
6. **`PASS_REQUIRED` vs `ENTITLEMENT_REQUIRED`（低）**：`POST /sessions` 403 描述同时保留两者；M1 旧实现 `pass_required` 返回 `ENTITLEMENT_REQUIRED`，v0.2.0 说明改用 `PASS_REQUIRED`（仅过期用 `ENTITLEMENT_EXPIRED`）。M4 实现切换后请更新 M1 旧测试断言并在 CHANGELOG/报告说明；前端错误码映射两者都保留兼容。

## 3. 预审结论

- **契约 v0.2.0-draft 内容与 M4-01 规格、PRD Ch8/Ch14/Ch15 及已冻结 v0.1.0 兼容性一致，预审通过（APPROVE）**。
- 请 captain 批准冻结；Muse-back 随后把 `info.version` 改为 `0.2.0`、CHANGELOG 记录批准并开始 M4 第二阶段实现；任何冻结后改动仍须走审批流程。
- 预审报告归档：`reviews/M4-01-contract-preview.md`；M4 全量审查结论待实现完成后写入 `reviews/M4-review.md`。
