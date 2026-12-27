# MUSE-M4-01 Muse-back：门户完整度后端（通行票、管理员模型管理、账户摘要、系列订阅）

- 里程碑：M4，优先级 P0（当前主线，GPU 暂缓）
- 独占目录：`backend/`、`contracts/`（契约变更须 captain 批准）
- 依据：PRD Ch4（权限矩阵与 `canAccess`）、Ch5（路由）、Ch8（通行票系统）、Ch9（管理员模型管理）、Ch14（AI 标识/下载控制/非商用）、Ch15（命名规范）；契约规范 §6 M4 行
- 数据库：MySQL 5.7.44（服务器），应用层校验 + 唯一索引/外键

## 第一阶段：契约扩展草案（先交 captain 审批再实现）

在 `contracts/openapi.yaml` 增补（版本升 v0.2.0，CHANGELOG 记录），字段严格按 PRD Ch15 命名：
1. `POST /api/v1/passes/preview`（body `pass_plain`）与 `POST /api/v1/passes/redeem`（body `pass_plain`，请求头 `Idempotency-Key`），返回最小字段（适用模型名、赠送时长、每日额度说明；redeem 返回 entitlement 摘要）。错误码 `PASS_LOGIN_REQUIRED` / `PASS_NOT_FOUND` / `PASS_ALREADY_REDEEMED` / `PASS_EXPIRED` / `PASS_EXHAUSTED` / `PASS_REVOKED`。
2. `GET /api/v1/account/summary`：当前用户、角色、有效资格列表（每张独立资格卡）、当日用量摘要、模型可达性（`can_use_now` / `required_action`）。
3. `POST /api/v1/series/{slug}/subscribe`（body `email`、`locale`；幂等或重复订阅返回 200）。
4. 管理员：`GET/PATCH /api/v1/admin/models`、`/api/v1/admin/models/{id}`（上下线状态、`access_type`、`is_download_allowed`、引擎参数；仅 admin；最后一个管理员保护适用于用户管理，不在本轮范围）；`GET/POST /api/v1/admin/passes`（生成批次与票，明文只在创建响应返回一次，列表只出 `masked_pass`）、`GET /api/v1/admin/passes/batches` 或按批次列出（最小实现）。
5. `POST /api/v1/sessions` 权限判定接入 `canAccess`：模型 `access_type='free'` 或用户持有效且范围覆盖的资格（`entitlements` 快照，多条覆盖取当日额度上限最高、同额优先早到期）才放行，否则返回 `PASS_REQUIRED`（或契约明确的错误码）。
6. 保持 `interaction_mode` 仅 `voice_direct`（`cascade` 预留拒绝），模型暂不可用时仍以 `MODEL_UNAVAILABLE` 优雅降级。

契约草案 `[DONE]` 后先交 Muse-PR 做一致性检查再交 captain 批准冻结，才可并行让 front 接端点。

## 第二阶段：实现

1. **迁移（Alembic，MySQL 5.7）**：新增 `pass_batches`、`passes`、`pass_redemptions`、`entitlements`、`quota_usage_daily`、`email_subscriptions`（表名复数 snake_case，字段/约束按 PRD Ch15；MySQL 无 JSONB/无强制 CHECK -> 应用层校验 + 唯一索引兜底）：
   - `passes`：`ticket_type` 仅 `tide_pass`/`swell_pass`；`pass_hash` SHA-256 唯一；`masked_pass`；`scope_type` `restricted`/`unrestricted`；`allowed_targets` JSON；`duration_hours`（潮汐票必填 1..8760，应用层强制）；`redeem_deadline_at`；`max_activations`/`activated_count`；`is_unlimited_quota`；`max_concurrency`（潮汐票默认 3）；`quota_config` JSON；`is_canary_allowed`；`status`。
   - `pass_redemptions`：双唯一 `uk_pass_redemptions_pass_user(pass_id,user_id)` 与 `uk_pass_redemptions_user_idem(user_id,idempotency_key)`。
   - `entitlements`：快照 `ticket_type/is_unlimited_quota/max_concurrency/scope_type/allowed_targets/quota_config`、`starts_at`、`expires_at`、`status`；索引 `idx_entitlements_user_exp`。
   - 票号格式形如 `SL-MUSE-7K9P-2XQ8-M4RN`（去除 `0/O/1/I/L`），测试用确定性种子/工具函数生成。
2. **兑换事务（PRD 8.4 固定锁序）**：单事务内 `SELECT ... FROM passes WHERE id=? FOR UPDATE` -> 状态/截止/名额校验 -> 插入 `pass_redemptions`（唯一冲突按已激活/幂等重试处理）-> `activated_count+1` -> 插入独立 `entitlements`（`expires_at = now + duration_hours`）-> 提交；任何一步失败整体回滚。5 并发同码实测只成功 1 次、无 500/死锁。
3. **防爆破限流**：preview/redeem 每账号每分钟 5 次（Redis-C），连续失败 10 次锁 30 分钟；preview 不泄露批次/备注/人数等信息。
4. **管理员模型管理**：`GET/PATCH /admin/models`（仅 admin；非 admin 403 `AUTH_FORBIDDEN`），支持上下线状态 `status`（draft/trial/released/maintenance/archived）、`access_type`（free/pass_required）、`is_download_allowed`；写 `audit_logs`（表已建或本轮新增，按 Ch15 命名）。
5. **非商用与下载控制**：默认 `is_download_allowed=false`；媒体/结果接口返回 `is_ai_generated=true` 与 `non_commercial_notice` 字段（或在模型/会话响应中体现），无任何支付/充值逻辑。
6. **系列订阅**：`email_subscriptions`（`email`、`series_slug`、`locale`、`unsubscribe_token`、`created_at`）。
7. 单元/接口测试：通行票预览/兑换（成功、过期、名额满、重复激活、幂等重试、并发 5 次只成功 1 次、潮汐票缺时长被拒）、权限判定 `canAccess`（free vs pass_required、restricted/unrestricted、到期实时失效、多资格取最优）、admin 鉴权、非商用标识字段。
8. 交付报告 `backend/reports/M4-back.md`（迁移、测试输出、契约变更记录、commit）。

## 约束

- 不实现真实支付/充值；不实现 M2/M3 GPU 推理。
- 异步铁律；提交前 `.git/muse-git.lock`；只 `git add backend/ contracts/`。
