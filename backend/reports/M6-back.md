# MUSE-M6-02 Muse-back 交付报告（多系列平台化路由 + canary 一致性）

- 任务：MUSE-M6-02（多系列模型路由、可选 model_version_id、canary 策略统一、PUBLIC_WEB_BASE_URL 域名）
- 负责人：Muse-back
- 完成时间：2026-12-28
- 状态：[DONE] 契约冻结 + 实现 + 测试完成，待部署/联调

## 1. 契约 v0.4.0

- 草案 commit `337cbdf`（v0.4.0-draft，PR 预审 `reviews/M6-01-contract-preview.md` APPROVE）；冻结 commit `42d6f29`（Muse-captain 书面批准 `docs/decisions/M6-01-contract-freeze-v040.md`）：`contracts/openapi.yaml` `info.version` 升至 `0.4.0`，`contracts/CHANGELOG.md` 记录冻结与 canary 统一策略。
- 契约变更（向后兼容）：
  - `SessionCreateRequest` 新增可选可空 `model_version_id`（UUID；省略/null 默认 Muse `muse-rivus`）。
  - `SessionCreated` 新增必填 `model_version_id` 回显所选模型。
  - `POST /api/v1/sessions` 文档明确路由规则：未知模型 404 `MODEL_NOT_FOUND`；未上线 403 `MODEL_NOT_AVAILABLE`；mock/无引擎 503 `MODEL_UNAVAILABLE`（清晰 message，不 500）；其余权限/配额/授权/bridge 校验保持。
- 其他契约未改（WS 协议、公开契约其余端点不变）。

## 2. 实现

### 2.1 `POST /api/v1/sessions` 多系列路由与校验顺序

1. 登录鉴权（401）。
2. 角色底档归属校验（他人/不存在 404 `RESOURCE_NOT_FOUND`）。
3. `interaction_mode=cascade` 400 `MODEL_UNSUPPORTED_MODE`；枚举/参数校验（422）。
4. 底档授权核验：`is_voice_consent_verified=false` -> 403 `CONSENT_NOT_VERIFIED`（在模型路由之前，符合 PR 预审确认顺序）。
5. 模型解析（`resolve_session_model`）：
   - 传 `model_version_id` -> 按 id 查询；不存在 -> 404 `MODEL_NOT_FOUND`；
   - 省略/null -> `get_default_voice_direct_model`（优先非 mock 的 `muse-rivus`）；无可用模型 -> 503 `MODEL_UNAVAILABLE`。
   - 上线状态：非 admin 仅 `trial`/`released` 允许（`draft/internal/canary/maintenance/archived` -> 403 `MODEL_NOT_AVAILABLE`）；admin 可预览 `draft/internal/canary/maintenance`，`archived` -> 403 `MODEL_NOT_AVAILABLE`。
   - 引擎检查：`is_mock=true` 或 `adapter_type=mock` -> 503 `MODEL_UNAVAILABLE`，message 明确 `model '<key>' has no inference engine yet (mock placeholder); please use the Muse voice_direct model`；**不写 session、不调用 bridge、不扣配额**。
6. 权限/配额：`check_model_access`（通行票/免费额度/日轮数配额，保持 M4 规则）。
7. `delivery_type` 必须是该模型支持的类型（400 `MODEL_UNSUPPORTED_MODE`）。
8. bridge 创建 worker 会话（失败 503 `MODEL_UNAVAILABLE` 且不落库会话行）；成功写 `sessions.model_version_id` 与 `worker_session_id`，响应回显 `model_version_id`。

### 2.2 canary 策略统一（与 `/models` 一致）

- 未实现灰度路由规则前，非管理员对 canary 模型不可直接使用：
  - `POST /sessions`（含显式 `model_version_id` 指向 canary）-> 403 `MODEL_NOT_AVAILABLE`；
  - `GET /api/v1/models` -> 该模型仍可见（`status=canary`）但 `can_use_now=false`、`required_action=coming_soon`；
  - 管理员可预览（`/models` `can_use_now=true`，`/sessions` 允许创建，mock 模型仍 503）。
- 已在 `app/services/model_service.py::evaluate_model_access` 与 `app/services/session_service.py::resolve_session_model` 同步实现，单测覆盖。

### 2.3 `/models` 系列准确性 & invite_url 域名

- `GET /api/v1/models` 返回 5 个系列准确的 `series_slug` / `model_key`：`mirror -> mirror-rivus`、`muse -> muse-rivus`、`mind -> mind-rivus`、`sense -> sense-rivus`、`world -> world-rivus`（版本 0.1.0、released、free、guest 可用、AI 标识齐全），测试断言。
- `config.py` 的 `public_web_base_url` 默认值改为 `https://sentiluna.linkling.cn`（服务器 `.env` 已设置同值）；管理员通行票 `invite_url` 为 `https://sentiluna.linkling.cn/redeem?pass=...`，新增测试断言。

## 3. 测试

```text
$ cd backend && .venv/Scripts/python.exe -m pytest -o addopts="" -q
146 passed in 179.42s
```

新增/更新测试（`tests/test_m6_platform.py`、`tests/test_contracts.py`，并同步既有 session/turn 测试）：
- `/models` 5 系列 `series_slug`/`model_key`/状态/访客可用/AI 标识准确。
- 省略/`null`/显式 Muse `model_version_id` 三种方式均路由到 Muse 且默认与显式等价、响应回显 `model_version_id`、session 行记录正确。
- 显式 mirror/mind/sense/world mock 模型 -> 503 `MODEL_UNAVAILABLE`（清晰 message、无 session 行、无 bridge 调用）；admin 对 mock 仍 503。
- 未核验底档 + mock -> 403 `CONSENT_NOT_VERIFIED`（授权先于模型路由）；已核验 -> 503；未核验 + 默认 Muse -> 403（M1 兼容）。
- 未知模型 UUID -> 404 `MODEL_NOT_FOUND`；非上线 `draft/internal/maintenance/archived` -> 403 `MODEL_NOT_AVAILABLE`；canary -> 非管理员 `/sessions` 403 + `/models` `can_use_now=false`/`required_action=coming_soon`，admin `/models` true 且可创建；admin draft 可预览创建、archived 403。
- 管理员通行票 `invite_url` 精确等于 `https://sentiluna.linkling.cn/redeem?pass={plain}`。
- 既有 M0–M5 全部测试（146）通过；契约 v0.4.0 校验通过。

## 4. 部署与联调

- 无新增数据库迁移（仍为 `20261227_0004`）；服务器同步 `backend/` 并重启 18100 即生效。
- 服务器 `.env` 的 `PUBLIC_WEB_BASE_URL=https://sentiluna.linkling.cn` 已由 captain 更新；本地未设置时使用同值默认。
- 前端联调：`POST /sessions` 可传 `model_version_id`（从 `/models` 列表项 `id` 获取；不传仍默认 Muse）；请求非 Muse 占位模型会得到 503 `MODEL_UNAVAILABLE`，请展示模型引擎待接入提示；canary 模型展示 `can_use_now=false`/`required_action=coming_soon`；响应 `model_version_id` 可用于会话归属展示。
- 共享 DB 的 `model_versions` 需保持全部 `released`、`access_type=free`（管理员测试/切换后请恢复，避免 `/models` 只显示部分系列）。
- 报告与实现仅改 `backend/`、`contracts/`；未提交密钥/上传文件/真实凭据；无新增外部依赖。
