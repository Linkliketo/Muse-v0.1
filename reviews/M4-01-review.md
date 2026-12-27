# REVIEW — MUSE-M4-01 + MUSE-M4-04（Muse-back：门户完整度后端）

- 结论：**APPROVE**（M4 后端代码质量与安全检查通过，可交 captain 验收；附 4 条非阻塞低优建议，不阻塞上线）
- 审查范围：`c7bcc63`（契约 v0.2.0 冻结）+ `752066f`（M4-01/M4-04 实现，仅 `backend/`）
- 审查日期：2026-12-27
- 审查人：Muse-PR
- 配套证据：新增 `tests/e2e/test_m4_passes.py`（7 用例）+ `tests/e2e/test_m4_access_admin.py`（4 用例），对运行中 8000 + 隧道 MySQL/Redis 实测 **11 passed**；`backend/tests` 独立复跑 **106 passed**；`alembic current` = `20261227_0003 (head)`。

## 1. 契约一致性（v0.2.0 冻结版）

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 契约冻结流程 | PASS | `c7bcc63` 将 `info.version` 升 `0.2.0`、`QuotaConfig` 三键必填、CHANGELOG 记录 captain 批准（`docs/decisions/M4-02-contract-freeze-v020.md`）；无冻结后未授权改动 |
| 端点/响应字段逐项一致 | PASS | 实时 e2e：`POST /passes/preview` 返回键集合严格等于契约 `PassPreview` 8 字段；`redeem` 返回 `{entitlement, is_replayed}` 与 `EntitlementSummary` 全字段（`source_masked_pass` 仅掩码）；`/account/summary` `user/role/entitlements/usage_today/models` 全字段；`/series/{slug}/subscribe`；`/admin/models`、`/admin/models/{id}`（GET/PATCH）、`/admin/passes`（GET/POST）、`/admin/passes/batches` |
| 错误码与 HTTP 映射 | PASS | 未登录 `passes` 端点 401 `PASS_LOGIN_REQUIRED`（含无效 token）；403 `PASS_REVOKED`/`AUTH_FORBIDDEN`；404 `PASS_NOT_FOUND`/`MODEL_NOT_FOUND`/`RESOURCE_NOT_FOUND`；409 `PASS_ALREADY_REDEEMED`/`PASS_EXHAUSTED`；410 `PASS_EXPIRED`；422 `VALIDATION_ERROR`；429 `AUTH_RATE_LIMITED`；`/sessions` 切换为 403 `PASS_REQUIRED` / `ENTITLEMENT_EXPIRED` |
| 无 CTEG / cascade 实现 / 支付 | PASS | 代码与契约无 `cteg/flame/param_stream/3d_render/avatar_params`；`cascade` 仍 400 `MODEL_UNSUPPORTED_MODE`；无支付/充值/订单/价格逻辑（grep 仅声明性文案） |
| 命名规范（Ch15.1） | PASS | 迁移 0002 新增 7 表：`pass_batches`/`passes`/`pass_redemptions`/`entitlements`/`quota_usage_daily`/`email_subscriptions`/`audit_logs` 复数 snake_case；ORM 布尔列全 `is_*`（脚本扫描 0 违规）；时间 `_at`/`_date`；枚举 VARCHAR(32)+显式 `ck_`；`pk_/fk_/uk_/idx_` 显式命名；无 JSONB/`gen_random_uuid`/`asyncpg`/PG ENUM |
| 审计日志 | PASS | 实时 e2e：admin PATCH 后 `audit_logs` 写入 `action=model.update,target_type=model_version,target_id,admin_user_id,before_json/after_json,reason,ip,created_at`；仅 `reason` 400 不写审计；no-op 不写空审计；pass 批次创建审计不含明文（`test_admin.py::test_pass_batch_creation_writes_audit_log_without_plaintext`） |

## 2. 通行票安全与原子性（PRD Ch8）

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 未登录/无效 token | PASS | e2e：preview/redeem 无 token 与无效 token 均 401 `PASS_LOGIN_REQUIRED` |
| preview 最小字段不泄露 | PASS | e2e：响应键严格 8 字段；原始响应全文不含 `batch_name`、`note`、`pass_plain`、`pass_hash`、`activated_count`、`max_activations`、`created_by`；`applicable_models`/`allowed_targets` 仅 portal 可见目标（`draft` 不泄露，见 §4） |
| 明文仅一次 / 掩码 / 哈希 | PASS | 创建响应 `pass_plain` 符合 `^SL-MUSE(-[2-9A-HJKMNP-Z]{4}){3}$`（不含 `0/O/1/I/L`），`masked_pass=SL-MUSE-****-****-XXXX`；`invite_url` 指向 `/redeem?pass=`；`GET /admin/passes` 列表无 `pass_plain`/`pass_hash`；DB 仅 `pass_hash=SHA-256(normalize(plain))`（e2e 实测）；批次审计不含明文 |
| 潮汐票时长应用层强制 | PASS | e2e：缺少 `duration_hours` → 400 `VALIDATION_ERROR`；0/-1/8761 → 400/422；8760 → 201 且默认 `is_unlimited_quota=true`、`max_concurrency=3`、`quota_config=null`；`is_unlimited_quota=false` 无 `quota_config` → 400；`scope_type`/`allowed_targets` 一致性校验（空 restricted/非空 unrestricted/未知目标）均 400；`DEFAULT_SWELL_QUOTA` 与默认 168h/并发 1 正确 |
| 兑换原子性与锁序 | PASS | `redeem_pass`：先按 `(user_id, idempotency_key)` 幂等查询；`SELECT passes WHERE id=? FOR UPDATE`（当前读）后再用 `FOR UPDATE` 复核幂等/已激活记录、状态/截止/名额；事务内插 `pass_redemptions` + `entitlements` 快照 + `activated_count+1` + status 更新；`IntegrityError` 回滚后按幂等/已激活兜底映射；任一步失败整体回滚（`get_db` 自动 rollback） |
| 并发 5 次不同 key | PASS | e2e（真实 MySQL，5 线程 Barrier 同时发）：`[200, 409, 409, 409, 409]`，无 500；DB `pass_redemptions` 1 行、`entitlements` 1 行、`activated_count=1` |
| 并发 5 次同 key | PASS | e2e（5 线程同 UUID key）：`5×200`、同一 entitlement id、`is_replayed` 1 false + 4 true；DB 1 流水 1 资格、`activated_count=1` |
| 幂等/重复/过期/耗尽 | PASS | e2e：同 key 重放 `is_replayed=true` 同 entitlement id 且不新增资格卡；二次不同 key → 409 `PASS_ALREADY_REDEEMED`；截止时间已过 → preview/redeem 410 `PASS_EXPIRED`；名额用尽后他人 preview → 409 `PASS_EXHAUSTED` |
| 限流与失败锁定 | PASS | `_guard` 共用 `pass_action_user` 5/min（preview/redeem 共享），`_ensure_not_locked` 检查 10 次失败锁 1800s（429 + `Retry-After`），成功清失败计数；Redis-C 不可达 fail-open 记日志；单测 `test_pass_rate_limit_and_failure_lockout` 覆盖；e2e 5 并发恰好在限额内全部进入业务处理 |
| 到期实时失效 | PASS | `select_covering_entitlement` 用 `starts_at <= now < expires_at`；`compute_entitlement_status` 计算 expired；e2e：DB 将测试资格 `expires_at` 置过去后立即 403 `ENTITLEMENT_EXPIRED`，`/account/summary` 卡片 `status=expired` |

## 3. 权限、账户、订阅与合规

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| `/admin/*` 鉴权 | PASS | e2e：未登录 401 `AUTH_REQUIRED`；普通用户 GET/POST/PATCH 全部 403 `AUTH_FORBIDDEN`；admin 正常；`get_admin_user` 基于 DB 用户角色（非仅 JWT claim） |
| `canAccess` free vs pass_required | PASS | e2e：muse-rivus 改 `pass_required` 后无资格 403 `PASS_REQUIRED`；拥有覆盖 swell 资格后 `POST /sessions` 201；多资格不叠加取最高日额度：低 20/日 + 高 50/日，当日用量 20 时会话放行（若错误取低档会 429 `QUOTA_EXCEEDED`）；恢复 `access_type=free` 后正常 |
| 资格选择规则 | PASS | 有效覆盖 `tide_pass` 优先（最晚到期）；否则 `swell_pass` 按 `daily_turns` 降序、平额最早到期；有效条件含 `status=active`、`starts_at <= now < expires_at`；不叠加；`quota_limit_for` 潮汐 `is_unlimited_quota=true` 跳过日额度（单测 `test_can_access.py` 覆盖 tie-break/多资格/免费升额） |
| unrestricted 不越权 | PASS | `entitlement_covers_model` unrestricted 仅覆盖 `trial`/`released`；`_check_model_access` 先做状态门禁（`draft/internal/maintenance/archived` → 403 `MODEL_NOT_AVAILABLE`）；e2e：mirror-rivus 临时 `draft` 时，持 unrestricted tide 票用户 `/models` 不返回该模型、无限票 preview 的 `applicable_models` 也不含它 |
| 账户摘要归属 | PASS | e2e：`/account/summary` 无 token 401；用户 A/B 仅见自身 user/entitlements，资格卡 id 不相交；不含 `password_hash`/`quota_override`；`usage_today.usage_date`；`models` 含 `can_use_now`/`required_action` 与 AI 字段 |
| 系列订阅 | PASS | e2e：US 幂等、locale 更新、DB 唯一 1 行且不返回 `unsubscribe_token`；未知 slug 404 `RESOURCE_NOT_FOUND`；非法 email/locale 422；`world` 可订阅；IP 限流 20/min（单测覆盖） |
| AI 标识与非商用 | PASS | `ModelSummary`/`SessionCreated`/`AdminModel` 均含 `is_ai_generated=true` 与 `non_commercial_notice`；媒体响应头 `X-AI-Generated: true`/`X-Non-Commercial: true`；`is_download_allowed` 默认 false 且 admin PATCH 后公共 `/models` 实时反映 | 
| 5 系列公开（M4-04） | PASS | 实时 `/models` 5 条：`mirror/muse/mind/sense/world-rivus` 全部 `released`/`free`/`is_guest_allowed=true`/`is_download_allowed=false`/`is_ai_generated=true`；Muse `is_mock=false`、`adapter_type=video_mp4`，其余 4 个 `is_mock=true`；`alembic current` = 0003 head |
| Bootstrap admin / CLI | PASS | `ensure_bootstrap_admin` 启动时幂等创建（已存在不覆盖/不提权）、非法邮箱/弱密码跳过并 warning、DB 异常不阻塞启动（8s 超时）；`app.cli create-admin` 运维入口；无凭据入日志/仓库 |

## 4. 非阻塞建议（低优，不阻塞 M4 后端 APPROVE）

1. **管理员 + maintenance 模型会话门禁不一致（P2）**：契约 `POST /sessions` 描述 "admin: allowed once model status is routable (... maintenance/archived reject new sessions)"，但 `backend/app/services/session_service.py:38-41` 对 admin 直接 `return`，而 `get_default_voice_direct_model` 包含 `maintenance`，因此 admin 在模型处于 maintenance 时仍能创建会话；建议将 `maintenance/archived` 状态门禁移到 admin 早退之前（或经 captain 书面明确 admin 例外）。正常用户路径正确（403 `MODEL_NOT_AVAILABLE`，单测覆盖）。
2. **`GET/PATCH /admin/models/{id}` 404 错误码文档（低）**：契约 404 引用 `NotFound`（描述为 `RESOURCE_NOT_FOUND`），后端未知模型返回 `MODEL_NOT_FOUND`（两侧枚举都存在）；建议在契约 CHANGELOG 说明或统一为 `MODEL_NOT_FOUND`。
3. **`pass_redemptions.entitlement_id` 无外键（低）**：迁移 0002 中该列有索引但未建 FK 到 `entitlements.id`（`entitlements.redemption_id` 有反向 FK SET NULL）；当前事务内保证一致；后续迁移可补 FK 或注明有意设计。
4. **`_applicable_models` 逐 target 查询（低性能）**：restricted 目标多时存在 N+1 查询；当前单 pass 目标通常 <10，可接受；量大时可一次预取 series/models。
5. **`quota_usage_daily` 只读未写**：按报告为 M2/M3 真实生成结算预留，M4 不扣减以避免空会话误扣，符合当前 web-first 阶段预期；M2/M3 接入时须补 CAS 结算与 `is_quota_settled` 语义（PRD BUG-08）。

## 5. 证据摘要

```text
backend/.venv/Scripts/python.exe -m pytest -o addopts="" -q              -> 106 passed
backend/.venv/Scripts/python.exe -m pytest tests/e2e/test_m4_*.py -q     -> 11 passed
alembic current (tunnel MySQL 5.7.44)                                    -> 20261227_0003 (head)
GET /api/v1/models (guest) -> 5 released/free, is_ai_generated=true, non_commercial_notice present
e2e: 5 concurrent distinct keys -> [200,409,409,409,409] (1 redemption, 1 entitlement, activated_count=1)
e2e: 5 concurrent same key      -> 5x200, 1 entitlement id, 1 false + 4 replayed
e2e: tide missing duration -> 400 VALIDATION_ERROR; 0/-1/8761 -> 400/422; 8760 -> 201 defaults true/3
e2e: multi-entitlement 20 vs 50 daily_turns with used=20 -> session 201; expire -> 403 ENTITLEMENT_EXPIRED
e2e: admin PATCH audit_logs before/after + reason; reason-only 400; noop no audit
git show --name-only 752066f -> 仅 backend/；c7bcc63 仅 contracts/
```

## 6. 后续

- M4 后端结论：**APPROVE**；待 Muse-front 交付 M4 前端后复审并汇总 `reviews/M4-review.md` 最终 M4 门禁结论。
- 上述低优建议可在前端/部署阶段顺手处理或记入 M4 后续 backlog；不阻塞 captain 对后端进行业务验收。
