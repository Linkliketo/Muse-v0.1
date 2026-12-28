# 决策记录：M6 契约扩展 v0.4.0 冻结（平台化多系列会话路由）

- 日期：2026-12-28
- 决策人：Muse-captain
- 预审：Muse-PR `reviews/M6-01-contract-preview.md` -> APPROVE（commit 337cbdf）
- 基准：v0.3.0

## 批准内容

1. `POST /sessions` 增加可选可空 `model_version_id`（UUID）；缺省/空保持默认 `muse-rivus` 兼容既有客户端。
2. `SessionCreated` 必填回显 `model_version_id`。
3. 规则：未知模型 404 `MODEL_NOT_FOUND`；非上线状态 403 `MODEL_NOT_AVAILABLE`；`is_mock=true` 或 `adapter_type=mock`（无引擎占位，如未接引擎的 Mirror/Mind/Sense/World）返回 503 `MODEL_UNAVAILABLE`（清晰 message，不 500）。
4. `/models` 的 `series_slug`/`model_key` 无需改；`invite_url` 使用 `PUBLIC_WEB_BASE_URL`（主域 `https://sentiluna.linkling.cn`）。
5. 前端按所选 `model_version_id` 路由到对应系列 studio；WS 契约未改。

## 实现期要求（PR 预审提出，Muse-back 落实）

- canary 状态在 `evaluate_model_access`/portal 与 v0.4.0 规则的一致性：M6 实现中统一（按 PRD 灰度语义处理或明确拒绝并在 `/models`/单测/前端同步），不得两处矛盾。
- 校验顺序、默认模型等价性、mock 模型不落库/不调用 bridge。
- 前端按 `series_slug` 路由 `/studio/:series`，并使用 `model_version_id`。
