# REVIEW — MUSE-M6-02（Muse-back：平台化多系列会话路由 + canary 统一 + 主域）

- 结论：**APPROVE（M6 后端/契约审查通过；待 Muse-front M6 交付后复审前端并出 `reviews/M6-review.md` 总结论）**
- 审查人：Muse-PR
- 日期：2026-12-28
- 审查范围：
  - 契约冻结：`42d6f29`（v0.4.0，captain 批准 `docs/decisions/M6-01-contract-freeze-v040.md`；预审 `reviews/M6-01-contract-preview.md`）
  - 实现：`156c41e`（`backend/`，仅 `backend/`；报告 `backend/reports/M6-back.md`）
- 独立验证：`backend/.venv/Scripts/python.exe -m pytest -o addopts="" -q` → **146 passed**；`alembic current` = `20261227_0004 (head)`（无新迁移）；`backend/tests/test_contracts.py` → 7 passed。

## 1. 核对结果

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 契约冻结与实现一致 | PASS | `42d6f29` 升 `0.4.0` 并记录冻结规则；`SessionCreateRequest.model_version_id: UUID \| None = None`（可选可空）；`SessionCreated.model_version_id: str` 必填回显；未知模型 404 `MODEL_NOT_FOUND`、非上线 403 `MODEL_NOT_AVAILABLE`、mock 无引擎 503 `MODEL_UNAVAILABLE` 与契约完全一致；无 WS/其他端点改动 |
| 校验顺序（预审要求） | PASS | `create_session`：底档归属（`get_owned_profile` 404）→ `cascade` 400 → 底档授权 `CONSENT_NOT_VERIFIED`（在模型路由之前）→ `resolve_session_model`（404 → 403 状态 → mock 503）→ `check_model_access`（资格/配额）→ `delivery_type` 兼容 400 → bridge 创建；单测 `test_authz_before_model_gates_and_mock_applies_to_admin` 验证未核验底档 + mock 模型返回 403 `CONSENT_NOT_VERIFIED`（授权先于模型） |
| 默认模型兼容 | PASS | `model_version_id` 省略或 `null` 走 `get_default_voice_direct_model`（优先非 mock `muse-rivus`），单测断言默认/null/显式 Muse 三种方式均路由到 `muse-rivus` 且响应 `model_version_id` 等于 Muse id；session 行记录一致 |
| 多系列 mock 路由 | PASS | `resolve_session_model`：指定 mirror/mind/sense/world mock 模型（非 admin，released 状态通过状态门禁）→ `ensure_model_engine_available` → 503 `MODEL_UNAVAILABLE`，message 含 "mock placeholder"/"Muse voice_direct model" 清晰指引；发生在 session 落库/bridge/配额之前（单测断言无 session 行、无 bridge 调用、无配额）；admin 对 mock 也 503；`turn_service` 对已有会话同样调用 mock 引擎检查 |
| canary 统一 | PASS | `evaluate_model_access` 新增 `canary` 分支：非 admin 可见但 `can_use_now=false`/`required_action=coming_soon`；admin 可预览 true/none；`resolve_session_model` 非 admin 非 `trial/released` 一律 403 `MODEL_NOT_AVAILABLE`（含 canary），admin 仅 `archived` 403、draft/internal/canary/maintenance 可预览；单测 `test_unknown_offline_and_admin_preview_model_rules` 覆盖 canary 非 admin 403 + `/models` false/coming_soon、admin true + 可创建（mock 仍 503）、archived 403 |
| 未知/非上线模型 | PASS | `db.get` 未命中 404 `MODEL_NOT_FOUND`；`draft/internal/maintenance/archived` 非 admin 403 `MODEL_NOT_AVAILABLE`；`ensure_model_engine_available` 在状态门禁之后（mock 状态非上线时先 403，符合顺序；上线 mock 才 503）|
| 主域名与 `invite_url` | PASS | `config.public_web_base_url` 默认改 `https://sentiluna.linkling.cn`；单测 `test_pass_invite_url_uses_public_web_base_url` 断言 `invite_url == https://sentiluna.linkling.cn/redeem?pass={plain}`；`.env.example`/deploy 脚本主域已由 captain 更新（`d7aa6c2`） |
| `/models` 5 系列准确 | PASS | 单测 `test_models_series_slug_and_model_key_are_accurate` 断言 `mirror/muse/mind/sense/world` 对应 `*-rivus`、`series_slug`/`model_key`/状态/访客可用/AI 标识；无 schema 变更（符合契约） |
| 权限/配额/授权回归 | PASS | 既有 `check_model_access`（free/pass_required/多资格/配额）保持；`delivery_type` 按所选模型校验；既有 M1–M5 测试 146 全部通过；`SessionCreated.model_version_id` 新必填字段已同步既有测试与前端待更新 |
| 目录/安全 | PASS | `156c41e` 仅改 `backend/`；`42d6f29` 仅改 `contracts/`；无 `.env`/密钥/大文件；报告与实现无真实凭据 |

## 2. 非阻塞建议（P2，不阻塞 M6 后端 APPROVE）

1. **前端同步 `SessionCreated.model_version_id` 与错误文案**：`frontend/src/lib/api/types.ts` 的 `SessionResource` 需补必填 `model_version_id`（尚未提交的 M6 前端会处理）；`MODEL_UNAVAILABLE` 文案对 mock 模型应与「模型服务待接入」区分或复用清晰提示；`/models` 中 canary 的 `can_use_now=false/coming_soon` 由既有 `ModelAction` 展示（确认不跳工作台）。
2. **默认模型选择在 Muse 下线时的边界**：若 `muse-rivus` 变为 maintenance/draft，`get_default_voice_direct_model` 仍可能返回该非 mock 模型（导致非 admin 403），而不会回退到其他 released 真实模型；当前仅 Muse 有真实引擎，行为可接受，后续多真实引擎接入时建议按 `status=released` 优先选择。
3. **bridge 可用性依赖**：本地 8000 `.env` 的 `MODEL_BRIDGE_BASE_URL` 仍指向 18091（ASR），M6 真实 Muse 会话创建本地返回 503 `MODEL_UNAVAILABLE` 属配置预期；部署前按 M2 报告切 18092。mock 系列 503 与真实 bridge 503 共用 `MODEL_UNAVAILABLE`，前端应展示 message 而非一律"不可用"。

## 3. 后续

- M6 后端 APPROVE；待 Muse-front 提交 M6（`/studio/:series`、按 `model_version_id` 路由、§9+§10 按钮两态/hover 光感、主域、footer/平台化文案），复审前端并写 `reviews/M6-review.md` 最终结论；随后可补实时 `tests/e2e/test_m6_platform.py`（`/models` 5 系列、未知模型 404、mock 503、canary 403/admin、invite_url 主域）。
