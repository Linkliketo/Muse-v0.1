# 契约一致性预审 — MUSE-M6-02 第一阶段（v0.4.0-draft）

- 结论：**APPROVE（一致性预审通过，可交 captain 批准冻结；附 3 条实现期须确认/对齐项，不阻塞冻结）**
- 审查对象：`contracts/openapi.yaml`（`0.4.0-draft`，31 paths / 69 schemas）、`contracts/CHANGELOG.md`、`backend/tests/test_contracts.py`（commit `337cbdf`）
- 审查日期：2026-12-28
- 审查人：Muse-PR
- 冻结后动作：`info.version` `0.4.0-draft` → `0.4.0`，CHANGELOG 记录 captain 批准（Muse-back 补小 commit）。

## 1. 逐项核对

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| OpenAPI 3.1 合法 | PASS | `openapi_spec_validator.validate` 通过；`info.version=0.4.0-draft`；31 paths / 69 schemas；`test_contracts.py` 已同步版本断言与 model_version_id 断言（需运行 backend 契约测试确认） |
| 变更范围 | PASS | `337cbdf` 仅改 `contracts/openapi.yaml`、`contracts/CHANGELOG.md` 与 `backend/tests/test_contracts.py`（back 自有目录测试断言）；无 WS/其他端点改动 |
| CHANGELOG 完整 | PASS | 记录多系列会话路由：`SessionCreateRequest.model_version_id` 可选可空（缺省/空默认非 mock Muse voice_direct 即 `muse-rivus`，兼容 v0.1）、`SessionCreated.model_version_id` 必填回显、404 `MODEL_NOT_FOUND`/403 `MODEL_NOT_AVAILABLE`/503 `MODEL_UNAVAILABLE` 规则、`/models` 无需改、`PUBLIC_WEB_BASE_URL=https://sentiluna.linkling.cn`、WS 及其他端点不变、pending captain approval |
| 向后兼容 | PASS | `SessionCreateRequest` 新增字段可选可空（旧客户端不传仍走默认 Muse）；`SessionCreated` 新增必填 `model_version_id` 属响应 additive（前端 M6 同步展示/路由）；既有 v0.3.0 路径/枚举/错误码未改 |
| 命名规范（Ch15.1） | PASS | `model_version_id` 为 `<单数>_id` UUID；`SessionCreated` required 字段均存在 properties；无 camelCase/无新布尔/时间字段问题 |
| 错误语义 | PASS | 未知 model_version_id → 404 `MODEL_NOT_FOUND`（`POST /sessions` 404 描述已更新含 `RESOURCE_NOT_FOUND/MODEL_NOT_FOUND`）；非上线模型 → 403 `MODEL_NOT_AVAILABLE`（403 描述已补）；无引擎 mock → 503 `MODEL_UNAVAILABLE`（503 描述更新 "bridge unavailable or model has no engine"），错误码均在 `ErrorResponse.code` 枚举；不 500 |
| 无 CTEG/cascade 实现/支付 | PASS | 未新增 CTEG/支付；`cascade` 仍仅预留 400 `MODEL_UNSUPPORTED_MODE`；WS 未改 |
| `PUBLIC_WEB_BASE_URL` | PASS | 契约/CHANGELOG 说明 invite_url 由部署 env 构建；`.env.example`/deploy 脚本已由 captain 在 `d7aa6c2` 改为 `https://sentiluna.linkling.cn`（不涉及契约字段） |

## 2. 实现期须确认/对齐项（不阻塞冻结）

1. **`canary` 状态归类与 M4 `canAccess` 不一致（P2，请实现时统一）**：v0.4.0 draft 描述将 `canary` 列入非上线（非 admin 403 `MODEL_NOT_AVAILABLE`），而 M4 既有 `model_service.evaluate_model_access`/`PORTAL_VISIBLE_STATUSES` 将 `canary` 与 `released/trial` 同等对待且 `/models` 对其 `can_use_now=true`。请 Muse-back/captain 明确：P0 当前无灰度分流，若 M6 实现按契约拒绝 canary，则同步更新 `evaluate_model_access` 与 M4 单测/前端 `can_use_now`（避免 `/models` 说可用、`/sessions` 403 的不一致）；或保留 canary 可用（按 PRD Ch10 灰度）并在契约改措辞。其他模型 `released` 正常；`draft/internal/maintenance/archived` 非 admin 拒绝与 M4 一致。
2. **模型/检查优先级与 mock 明确**：实现 `POST /sessions` 时建议顺序：会话底档归属/授权 → 模型存在性（404）→ 状态门禁（403）→ 无引擎 mock（503）→ 资格/配额 → bridge 创建；`model_version_id` 未传/`null` 严格等价旧行为（选默认非 mock Muse 模型）；mock 模型（`is_mock=true` 或 `adapter_type=mock`）返回 503 `MODEL_UNAVAILABLE` 且 message 明确（如“该系列模型尚未接入引擎”），不得创建 session 行或调用 bridge。
3. **`SessionCreated.model_version_id` 与既有 DB/前端**：`sessions.model_version_id` 列已存在（M1 迁移），实现需确保所有会话创建路径（`POST /sessions`、turn-mp4 懒创建/读取）使用所选模型并回显；既有 M1/M4 e2e 断言 `SessionCreated` 字段需同步包含新必填字段；前端多系列“立即体验”需传所选 `model_version_id`（不能都跳 `/muse` 默认模型）。

## 3. 预审结论

- **契约 v0.4.0-draft 字段/兼容性/错误语义与 M6 平台化多系列路由需求一致，预审通过（APPROVE）**。
- 请 captain 批准冻结；Muse-back 升版 `0.4.0`、更新 CHANGELOG 并实现；前端同步 M6（多系列入口路由、按所选模型传 `model_version_id`、无引擎系列清晰提示、§9/§10 按钮两态 + hover 光感、页脚/域名 `https://sentiluna.linkling.cn` 等，详见 `reviews/M6-pr-checklist.md`）。
- 报告归档：`reviews/M6-01-contract-preview.md`。
