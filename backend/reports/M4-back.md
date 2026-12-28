# MUSE-M4-01 / M4-04 Muse-back 交付报告

- 任务：MUSE-M4-01（门户完整度后端：通行票、权益、管理员模型管理、账户摘要、订阅、AI 标识、审计日志）+ MUSE-M4-04（五个 Sentiluna 系列公开上线种子）
- 负责人：Muse-back
- 完成时间：2026-12-27
- 数据库：用户阿里云 MySQL 5.7.44（经隧道 13306；线上 18100 与本地 8000 共用同一服务器 DB，联调/测试使用唯一前缀账号）
- 状态：[DONE] 待 Muse-PR 审查 + Muse-captain 验收/部署

## 1. 契约

- `contracts/openapi.yaml` 冻结为 **v0.2.0**（commit `c7bcc63`，captain 书面批准 `docs/decisions/M4-02-contract-freeze-v020.md`，PR 预审 APPROVE `a8601d0`）；`contracts/CHANGELOG.md` 记录冻结与 PR §2 六项实现约束。
- 冻结时按预审 §2.2 明确 `QuotaConfig` 三键必填（`daily_turns` / `daily_video_seconds` / `max_concurrency`），与 `backend/app/core/validation.py` 一致；WS 契约未改。

## 2. 数据库迁移（MySQL 5.7，应用层校验 + 唯一索引/外键）

- `backend/alembic/versions/20261227_0002_m4_passes.py`：新增 `pass_batches`、`passes`、`pass_redemptions`、`entitlements`、`quota_usage_daily`、`email_subscriptions`、`audit_logs`。命名全覆盖 PRD Ch15（复数 snake_case 表、`id` CHAR(36) ascii_bin、`<单数>_id`、`is_*` 布尔、`_at` DATETIME(6) UTC、`*_type`/`status` VARCHAR(32)+显式 `ck_` 命名、`pk_/fk_/uk_/idx_`）。`pass_redemptions` 双唯一 `uk_pass_redemptions_pass_user(pass_id,user_id)` 与 `uk_pass_redemptions_user_idem(user_id,idempotency_key)`；`entitlements` 索引 `idx_entitlements_user_exp(user_id,expires_at)`。
- `backend/alembic/versions/20261227_0003_release_series_models.py`（MUSE-M4-04）：新增 `mirror-rivus`、`mind-rivus`、`sense-rivus`、`world-rivus`（0.1.0，`status=released`，`access_type=free`，`is_guest_allowed=true`，`is_download_allowed=false`，`is_mock=true`，`adapter_type=mock`）；将 `muse-rivus` 升为 `released`（保持 `is_mock=false`、`adapter_type=video_mp4`）；为 5 个系列设置 `featured_version_id`。
- 5.7 CHECK 不生效：所有枚举/范围/跨字段约束由 `app/core/validation.py` + Pydantic 强制（`validate_allowed_targets`、`validate_pass_duration_hours` 潮汐票 1..8760 必填、`validate_quota_config` 三键、`validate_output_config` 等，均有单元测试）。
- 迁移实测：`alembic upgrade head` 创建全部表并发布 5 个模型；`alembic downgrade 20261227_0001` 与重新 `upgrade head` 通过；`SHOW` 核对 5 模型均 `released/free`、Muse `is_mock=0/adapter_type=video_mp4`、其余 4 个 `is_mock=1/adapter_type=mock`、5 系列 `featured_version_id` 指向对应模型。

## 3. 实现内容

### 3.1 通行票（PRD Ch8）

- 票号格式 `SL-MUSE-XXXX-XXXX-XXXX`，字符集排除 `0/O/1/I/L`；DB 仅存 `pass_hash`（SHA-256）与 `masked_pass`（`SL-MUSE-****-****-XXXX`），明文无落库路径（`test_pass_hash_storage_and_unique_constraints` 验证）。
- `POST /api/v1/admin/passes`：仅 admin；校验收支目标存在（`series:<slug>` / `model:<model_key>`）、`scope_type=restricted` 必填非空 / `unrestricted` 必须为空；潮汐票缺 `duration_hours` -> 400（1..8760），默认 `is_unlimited_quota=true`、`max_concurrency=3`、`quota_config=None`；涌浪票默认 `duration_hours=168`、`is_unlimited_quota=false`、`max_concurrency=1`、默认 `quota_config={daily_turns:20,daily_video_seconds:120,max_concurrency}`；`is_unlimited_quota=false` 的潮汐票必须提供 `quota_config`；明文 `pass_plain` 与 `invite_url`（`PUBLIC_WEB_BASE_URL + /redeem?pass=...`）仅创建响应返回一次；写 `audit_logs`（action `pass_batch.create`，audit JSON 不含明文）。
- `POST /api/v1/passes/preview`：登录用户；未登录/无效 token -> 401 `PASS_LOGIN_REQUIRED`；只返回 `ticket_type/duration_hours/is_unlimited_quota/max_concurrency/quota_config/scope_type/allowed_targets/applicable_models`；不返回批次名/备注/人数/上限/他人信息；`applicable_models` 与 `allowed_targets` 对 `draft/internal` 模型不泄露名称/存在性（缺失目标整体过滤）；错误：404 `PASS_NOT_FOUND`、403 `PASS_REVOKED`、410 `PASS_EXPIRED`、409 `PASS_ALREADY_REDEEMED`/`PASS_EXHAUSTED`。
- `POST /api/v1/passes/redeem`：必需 `Idempotency-Key`（UUID，缺失/非法 422）；同用户+同 key 先查幂等记录，命中直接原样返回 `is_replayed=true`；单事务固定锁序：`SELECT passes ... FOR UPDATE`（InnoDB REPEATABLE READ 下所有锁后复核均使用 locking read）-> 幂等复核 -> 状态/截止/已激活/名额校验 -> 插入 `pass_redemptions`（预生成 entitlement_id）-> 插入独立 `entitlements` 快照（`starts_at=now`、`expires_at=now+duration_hours`、`is_unlimited_quota/max_concurrency/scope/allowed_targets/quota_config` 快照）-> `activated_count+1`、status `partial`/`used` -> 提交；`IntegrityError` 回滚后按幂等/已激活兜底；Redis 失败计数与 10 次锁 30 分钟（`rate_limit_enabled` 时生效，失败 open 记日志）；`preview`/`redeem` 共用每账号 5 次/分钟限流。
- 并发实测（真实 MySQL，重启后的 8000）：同一用户同一通行票 5 并发不同 `Idempotency-Key` -> `[200, 409, 409, 409, 409]`（`OK` + 4×`PASS_ALREADY_REDEEMED`），无 500/死锁；同用户同票 5 并发相同 `Idempotency-Key` -> 5×200，同一 entitlement id，4 次 `is_replayed=true`，仅 1 条资格记录。
- 管理员列表：`GET /api/v1/admin/passes` 支持 `batch_id`/`ticket_type`/`status`/`limit`/`offset`，仅掩码（明文不在响应/DB 列表中）；`GET /api/v1/admin/passes/batches` 返回批次与激活计数。

### 3.2 权益与 canAccess（PRD §4.4 / §8.4）

- `app/services/entitlement_service.py`：覆盖判定（`restricted` 按 `series:<slug>`/`model:<model_key>`；`unrestricted` 仅覆盖 `trial`/`released` 已上线模型，不绕过 `draft/internal/maintenance/archived` 门禁）；有效条件 `status=active && starts_at <= now < expires_at`；选择规则：有效覆盖 `tide_pass` 直接胜出（取最晚到期）；否则取 `swell_pass` 中 `daily_turns` 最高者，平额取最早到期；**多条不叠加**。
- `POST /api/v1/sessions`：
  - 管理员：不限资格（维护/草稿 admin 可测，归档不可用）；
  - 非 admin：状态门禁（`draft/internal/maintenance/archived` -> 403 `MODEL_NOT_AVAILABLE`）；
  - `access_type=free`：放行，若存在覆盖的潮汐/涌浪资格用其配额方案，否则用 `free_user_quota`；
  - `access_type=pass_required`：需有效覆盖资格；否则仅存在已过期覆盖资格 -> 403 `ENTITLEMENT_EXPIRED`，无覆盖 -> 403 `PASS_REQUIRED`（已更新 M1 旧测试断言）；
  - 日额度：`quota_usage_daily.turns_used >= daily_turns` -> 429 `QUOTA_EXCEEDED`（潮汐 `is_unlimited_quota=true` 跳过）；`quota_usage_daily` 读取按 UTC 日期，本轮不写扣减（真实生成结算待 M2/M3，避免空会话误扣）。
  - 无可用 voice_direct 模型 -> 503 `MODEL_UNAVAILABLE`（不 500）；默认会话模型优先非 mock 的 `muse-rivus`。
- `GET /api/v1/models` 与 `GET /api/v1/account/summary` 共用评估：pass_required 用户持有覆盖有效资格 -> `can_use_now=true, required_action=none`；仅过期/无 -> false + `redeem_pass`。

### 3.3 账户摘要 / 系列订阅

- `GET /api/v1/account/summary`：`user`（含 role）、`entitlements`（独立资格卡，`status` 按 `expires_at <= now`/`revoked` 计算 active/expired/revoked，`source_masked_pass` 仅掩码）、`usage_today`（`usage_date`/`turns_used`/`video_seconds_used`）、`models`（`ModelSummary` 含 `can_use_now`/`required_action` 与 AI 字段）。
- `POST /api/v1/series/{slug}/subscribe`：公开；`email` + `locale`；系列不存在 404 `RESOURCE_NOT_FOUND`；重复订阅 200 并更新 locale（唯一约束 `(email, series_slug)` 兜底并发）；`unsubscribe_token` 不返回；IP 限流 `SUBSCRIBE_IP_LIMIT_PER_MINUTE`（默认 20/min）。

### 3.4 管理员模型管理 + 审计日志

- `GET /api/v1/admin/models`、`GET /api/v1/admin/models/{id}`、`PATCH /api/v1/admin/models/{id}`：仅 admin（未登录 401 `AUTH_REQUIRED`，普通用户 403 `AUTH_FORBIDDEN`）；`AdminModel` 继承 `ModelSummary` 的 AI 字段 + `engine_config/request_timeout_ms/created_at/updated_at`。
- PATCH 支持 `status`（全 7 状态枚举校验）、`access_type`、`is_guest_allowed`、`is_download_allowed`、`is_mock`、`engine_config`、`free_guest_quota/free_user_quota/default_quota_config`（QuotaConfig 三键校验 + `additionalProperties: false` Pydantic）、`reason`。
- 仅传 `reason`（无实际更新字段）-> 400 `VALIDATION_ERROR`，不写审计；字段值未变化 -> 200 no-op 不写审计；实际变更写 `audit_logs`（`action=model.update`、`target_type=model_version`、`before_json/after_json`、`reason`、`ip`、`admin_user_id`）。
- 未知模型 -> 404 `MODEL_NOT_FOUND`。

### 3.5 AI 标识 / 非商用 / 下载控制

- `ModelSummary`、`SessionCreated`、`AdminModel` 响应均包含 `is_ai_generated=true` 与 `non_commercial_notice="非商业科研预览 · Non-commercial research preview"`。
- 媒体播放响应头附 `X-AI-Generated: true`、`X-Non-Commercial: true`；`is_download_allowed` 默认 false、由管理员 PATCH 控制；无任何支付/充值端点或逻辑。
- `TurnMp4Response` 契约已含两字段（turn-mp4 实现属 M2，高算力暂缓）。

### 3.6 五个 Sentiluna 系列公开（MUSE-M4-04）

- 5 个系列（Mirror/Muse/Mind/Sense/World）全部 `featured_version_id` 指向各自 `*-rivus v0.1.0`；全部 `status=released`、`access_type=free`、`is_guest_allowed=true`、`is_download_allowed=false`；Muse `is_mock=false`，其余 4 个 `is_mock=true`（引擎接入后替换）。
- `GET /api/v1/models` 公开无鉴权返回 5 条，访客 `can_use_now=true`、`required_action=none`；实测输出见下。
- `POST /sessions` 模型不可用（无可路由模型）返回 503 `MODEL_UNAVAILABLE`，不 500（新增单测 `test_sessions_returns_503_model_unavailable_when_no_routable_model`）。

### 3.7 Bootstrap Admin

- `BOOTSTRAP_ADMIN_EMAIL` / `BOOTSTRAP_ADMIN_PASSWORD`（根/服务器 `.env`）：启动时若邮箱不存在则创建 `role=admin` 用户；使用 email-validator 校验格式（`.local` 等非法域名跳过并记 warning），密码要求 8+ 位含字母与数字；已存在不覆盖、不重置；DB 不可达/配置非法只记 warning，不阻塞启动（8s 超时保护）。
- 运维 CLI：`python -m app.cli create-admin --email ... --password ... [--nickname ...]`（创建或提升 admin）。
- 已在共享 DB 中提供前端联调 admin：`admin@sentiluna.dev`、`admin-demo@example.com`（role=admin，密码经 herdr 告知，未写入仓库/报告）；captain 已手工创建 `admin@linkling.cn`。

## 4. 自动化测试

```text
$ cd backend && .venv/Scripts/python.exe -m pytest -o addopts="" -q
106 passed in 62.92s
```

覆盖：
- 通行票：管理员生成（格式/掩码/邀请链接/默认值/潮汐票时长必填）、权限与参数校验、列表掩码、preview 最小字段与未登录/无效 token 401 `PASS_LOGIN_REQUIRED`、未上线模型不泄露、状态错误（撤销/过期/名额满/已激活）、redeem 成功/幂等重放/重复/名额耗尽/多激活/潮汐快照、限流 5/min 与 10 次失败锁 30 分钟、哈希存储与唯一约束。
- canAccess：pass_required 无资格 `PASS_REQUIRED`/过期 `ENTITLEMENT_EXPIRED`/撤销/非覆盖、unrestricted 潮汐不限量跳配额且不绕状态门禁、多资格取最优不叠加、免费用户配额与通行票升额、资格选择平额最早到期与排除 draft/maintenance 的单元测试、账户摘要结构、媒体 AI 响应头。
- 管理端：非 admin 403/未登录 401、AdminModel 字段与 AI 字段、PATCH 更新 + 审计日志（before/after/reason/ip）、仅 reason 400 不写审计、no-op 不写审计、非法枚举 422/未知模型 404、配额配置校验、批量生成审计不含明文。
- 订阅：公开/幂等/更新 locale/隐藏 token/未知系列 404/校验 422/IP 限流 429。
- 5 系列发布：单元测试断言 5 个系列 `featured_version_id` 均指向 released/free/guest-allowed/download-disabled 模型，Muse 非 mock 其余 mock。
- Bootstrap admin：创建/幂等不覆盖/非法邮箱/弱密码/可登录。
- M4 迁移：`alembic upgrade head` / `downgrade 0001` / 再 `upgrade head` 实测通过。
- 原有 M0/M1 测试（含 `aiomysql connect_args` 回归、IDOR、授权核验、契约 v0.2.0 校验）全部保持通过。

## 5. 真实联调冒烟（本地 8000 + 隧道 MySQL/Redis，2026-12-27）

- `GET /api/v1/health` -> `data.status=ok`（db ok、redis queue/cache ok）。
- `GET /api/v1/models`（公开）-> 5 条：`mirror-rivus/muse-rivus/mind-rivus/sense-rivus/world-rivus`，全部 `released/free`、`can_use_now=true`、`required_action=none`；Muse `is_mock=false`，其余 `is_mock=true`。
- admin 登录 200（role=admin）；`GET /admin/models` 5 条均含 `is_ai_generated`；`PATCH /admin/models/{muse}` 切换 `is_download_allowed` 成功并写审计；仅 `reason` -> 400 `VALIDATION_ERROR`。
- 管理员生成涌浪票 -> 用户 preview（仅最小字段，模型名 `Muse · Rivus`）-> redeem 200（`is_replayed=false`，`source_masked_pass` 匹配）-> 同 key 重放 `is_replayed=true`；`GET /account/summary` 200（role=user、1 张有效资格卡、5 个模型）。
- `GET /admin/passes?batch_id=...` 响应不含明文；`POST /series/muse/subscribe` 200 幂等。
- 并发兑换（真实 MySQL）：同用户同票 5 并发不同 key -> `[200, 409, 409, 409, 409]`（4×`PASS_ALREADY_REDEEMED`）；同用户同票 5 并发相同 key -> 5×200，1 个 entitlement id，4 次 `is_replayed=true`。

## 6. 部署说明（服务器 18100）

1. 服务器侧拉取/同步最新 `backend/`（不含 `.venv`）；创建/复用独立 Python 3.12 venv 并安装 `requirements.txt`（新增依赖无；已有 aiomysql/cryptography/email-validator）。
2. 服务器 `.env` 必填（示例，真实密码不入 git）：`BACKEND_DATABASE_URL=mysql+aiomysql://muse:***@127.0.0.1:3306/muse?charset=utf8mb4`、`REDIS_Q_URL/REDIS_C_URL`（本机 6380/6381）、`JWT_SECRET_KEY`、`UPLOAD_DIR/OUTPUT_DIR`、`PUBLIC_WEB_BASE_URL=https://sentiluna.linkling.cn`、`BOOTSTRAP_ADMIN_EMAIL=admin@linkling.cn`、`BOOTSTRAP_ADMIN_PASSWORD=<已在服务器 .env 的强密码>`、`TRUSTED_PROXY_IPS=127.0.0.1`、`MODEL_BRIDGE_BASE_URL=http://127.0.0.1:18091`。
3. 在服务器执行迁移（与本地共用同一 MySQL，执行一次即可）：`.venv/bin/python -m alembic upgrade head`（当前已应用到 `20261227_0003`）。
4. 单 worker 启动：`.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 18100`（8000 是既有 camera-service，禁止占用）。启动日志若出现 bootstrap admin 创建/跳过 warning 属正常；不会阻塞。
5. 服务器 18090/18091 模型服务未接入时，涉及推理的调用仍按契约返回 `MODEL_UNAVAILABLE` 优雅降级；`/models`、通行票、账户、订阅、管理员接口均不依赖模型服务。
6. 注意本地 8000 与线上 18100 共用同一服务器 MySQL：本地测试/联调请使用唯一前缀账号（如 `m4-*@example.com`），避免污染线上数据。

## 7. 目录纪律与未完成边界

- 仅修改 `backend/`（含 `backend/reports/M4-back.md`）；契约改动为 captain 批准的 `c7bcc63`（`contracts/`），未改 `frontend/`、`gpu_workers/`、`infra/`、`docs/`、根配置与根 `.env`。
- 未提交 `.env`/`.venv`/上传文件/真实密码或密钥；测试与报告仅出现测试占位凭据或账号标识。
- 未实现范围（按里程碑约定）：M2/M3 GPU 推理与实时 WS 流、真实支付/充值（明确禁止）、管理员用户/资格调整与最后 admin 保护（本轮范围外）、TurnMp4 实际生成。
