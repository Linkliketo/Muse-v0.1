# MUSE-M1-01 Muse-back 交付报告

- 任务：MUSE-M1-01（认证、门户模型列表、角色底档 CRUD、授权核验、会话权限闸 + internal-model-api 草案）
- 负责人：Muse-back
- 完成时间：2026-12-27
- 数据库：用户阿里云 MySQL 5.7.44（经 SSH 隧道 `127.0.0.1:13306`，库 `muse`，真实连接串只读根 `.env`、不入 git）
- 状态：[DONE] 待 Muse-PR 审查 + Muse-captain 验收

## 1. 交付物

### 1.1 数据库迁移（MySQL 5.7 适配）

- 文件：`backend/alembic/versions/20261227_0001_m1_core.py`
- 建表：`users`、`auth_sessions`、`model_series`、`model_versions`、`persona_profiles`、`media_assets`、`voice_consent_challenges`、`sessions`。
- 命名遵循 PRD Ch15：复数 snake_case 表名；`id` CHAR(36)（ascii_bin，应用侧 `uuid4()`）；外键 `<单数>_id`；布尔 `is_*`；时间 `_at` DATETIME(6) 存 UTC；枚举 `*_type` VARCHAR(32)；`status`；约束全部显式命名 `pk_/fk_/uk_/ck_/idx_`；InnoDB + utf8mb4。
- 5.57 CHECK 不生效：应用层 `app/core/validation.py` + Pydantic 强制校验所有枚举、范围、配额一致性（`tests/test_validation.py` 覆盖），CHECK 保留为显式 schema 声明。
- 种子：5 个系列（Mirror/Muse/Mind/Sense/World，tagline 与渐变色按 PRD §2.2 定稿）与 Muse 模型 `muse-rivus` v0.1.0（`status=trial`、`access_type=free`、`interaction_mode=voice_direct`、`delivery_types=[realtime_stream,turn_mp4]`、2D video/mp4、`is_mock=false`、`is_download_allowed=false`），`model_series.featured_version_id` 指向该模型。
- 迁移实测：

```text
$ cd backend && .venv/Scripts/python.exe -m alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade  -> 20261227_0001, M1 core schema: ...
$ SHOW TABLES
['alembic_version','auth_sessions','media_assets','model_series','model_versions',
 'persona_profiles','sessions','users','voice_consent_challenges']
series: 5 rows (mirror,muse,mind,sense,world); model_versions: 1 row (muse-rivus 0.1.0 trial free); FKs: 11
# 回滚与重放
$ alembic downgrade base && alembic upgrade head
series count: 5; model count: 1; featured: 1232aafd-84aa-5a11-8eb6-15560a00fcbb
```

### 1.2 认证

- `POST /api/v1/auth/register`（201）、`POST /api/v1/auth/login`（200）、`POST /api/v1/auth/refresh`（200，refresh 轮换并吊销旧 `auth_sessions` 行）、`GET /api/v1/me`（契约路径；任务书写的 `/users/me` 与实际契约 `/me` 不一致，按已冻结 openapi 实现 `/me`）。
- 密码 Argon2（`argon2-cffi`，`asyncio.to_thread` 避免阻塞事件循环）；注册要求 8–128 位且含字母与数字；邮箱统一小写并唯一（`uk_users_email`，冲突返回 409 `AUTH_EMAIL_TAKEN`）。
- JWT HS256：access 30 分钟 / refresh 7 天（`.env` 可调）；refresh token 仅存 SHA-256 哈希于 `auth_sessions.refresh_token_hash`；使用类型校验（refresh 不能当 access）。
- 限流：Redis-C 固定窗口计数（登录 IP 10/min、账号 5/min、注册 IP 10/min、授权核验用户 10/min），超限 429 `AUTH_RATE_LIMITED` + `Retry-After`；Redis 不可达时 fail-open 并记日志；`RATE_LIMIT_ENABLED=false` 可关闭（测试环境）。
- 错误码：`AUTH_REQUIRED` / `AUTH_TOKEN_INVALID` / `AUTH_TOKEN_EXPIRED` / `AUTH_INVALID_CREDENTIALS` / `AUTH_EMAIL_TAKEN` / `AUTH_FORBIDDEN` / `AUTH_RATE_LIMITED`。

### 1.3 模型列表

- `GET /api/v1/models`：公开；带有效 Bearer 时按用户计算 `can_use_now` / `required_action`（非法 token 返回 401）。
- 可见性：非 admin 隐藏 `draft`/`internal`；`maintenance` -> `required_action=maintenance`；`archived` -> `coming_soon`；`free` + `is_guest_allowed=false` 访客 -> `login`；`pass_required` 登录用户 -> `redeem_pass`（资格表在 M4 落地）；admin 短路放行。
- 响应字段严格匹配 `contracts/openapi.yaml` 的 `ModelSummary`（含 `access_type`、`status`、`interaction_mode`、`delivery_types`、`can_use_now`、`required_action`）。

### 1.4 角色底档 CRUD + 受控媒体访问

- `GET/POST /api/v1/persona-profiles`、`GET/DELETE /api/v1/persona-profiles/{id}`。
- multipart：`name`、`portrait_file`（JPG/PNG/WebP）、`ref_audio_file`（WAV/MP3/OGG）；不信任客户端 MIME，按魔术字节识别类型并决定安全扩展名；单文件大小限制 `MAX_UPLOAD_SIZE_MB`（超限 413 `FILE_TOO_LARGE`；类型非法 400 `FILE_INVALID_TYPE`）。
- 存储：`UPLOAD_DIR/persona_profiles/{user_id}/{profile_id}_portrait.ext`、`..._ref_audio.ext`（仓库外，随机 UUID 文件名）；读取路径 resolve 后强制位于 upload root 内，防路径遍历（单测覆盖）；`portrait_file_key`/`ref_audio_file_key` 为相对 key，不存绝对路径。
- `media_assets` 表记录归属与 MIME/size；响应返回 `portrait_url`/`ref_audio_url = /api/v1/media/{asset_id}/play`。
- `GET /api/v1/media/{asset_id}/play`：归属权校验（非所有者返回 404 防 IDOR；admin 可看），支持 `Authorization: Bearer` 或 `?token=<access_token>`，支持 HTTP Range（206/416）。
- 删除底档：显式删除关联 `voice_consent_challenges`、`media_assets` 与 `persona_profiles` 行（并保留数据库 ON DELETE CASCADE），同时删除磁盘肖像与参考录音文件。
- 所有他人访问（GET/DELETE/媒体/授权核验/会话引用）均返回 404 `RESOURCE_NOT_FOUND`（防存在性泄露）。

### 1.5 音色授权核验（P0 最小闭环）

- `POST /api/v1/persona-profiles/{id}/voice-consent/start`：随机生成 3 套模板之一 + 随机 4 位数字（`secrets`），写入 `voice_consent_challenges`（DB 留痕）并镜像到 Redis-C TTL 600s（Redis 不可达 fail-open）；重复 start 会将旧 pending 挑战置为 `expired`；返回 `challenge_id`、`challenge_text`、`expires_at`。
- `POST .../voice-consent/verify`：multipart `challenge_id` + `audio_file`（WAV/MP3/OGG/WebM）；所有权校验（404）；挑战校验（一次性/过期/最大失败 5 次，非法或已用返回 400 `CONSENT_CHALLENGE_INVALID`）；通过可插拔 `ConsentAsrClient` 调 `POST {MODEL_BRIDGE_BASE_URL}/v1/verify-consent` 取 `transcript`；后端再次计算归一化相似度（difflib，转换中文数字如“四八二一”）并要求“4 位数字命中 && similarity >= CONSENT_MATCH_THRESHOLD(0.80)”；失败 422 `CONSENT_VERIFICATION_FAILED` 且累计失败次数；通过后事务内 `with_for_update()` 置挑战 `verified`、底档 `is_voice_consent_verified=true` + `voice_consent_at`；ASR 不可用/超时返回 503 `MODEL_UNAVAILABLE` 且不消耗挑战（可重试）。
- 测试通过依赖注入替换 stub ASR，不依赖真实模型/GPU。

### 1.6 `POST /api/v1/sessions` 权限闸（M1 最小版本）

- 需要登录；校验 `persona_profile_id` 归属（否则 404）。
- `interaction_mode = cascade` 返回 400 `MODEL_UNSUPPORTED_MODE`；`delivery_type` 非法 422；模型 `delivery_types` 不支持 400。
- 模型准入：默认 `muse-rivus`；`maintenance`/`draft`/`internal`/`archived` 非 admin 返回 403 `MODEL_NOT_AVAILABLE`；`pass_required` 暂返回 403 `ENTITLEMENT_REQUIRED`（M4 接资格表）。
- 底档 `is_voice_consent_verified=false` -> 403 `CONSENT_NOT_VERIFIED`（v0.1 默认开启参考录音克隆）。
- 通过后写入 `sessions` 行（`status=created`、`worker_session_id=null`），返回 `SessionCreated`；`realtime_stream` 返回 `ws_path=/ws/v1/sessions/{id}`，`turn_mp4` 为 `null`（M2/M3 接 worker 与流）。

### 1.7 `contracts/internal-model-api.md`（草案，待 captain 批准 + Muse-model 确认）

- 已按 Muse-model 2026-12-27 消息中的字段落盘：
  - `GET /health/ready`：加载中 503 `{"status":"loading","service":"consent-asr","ready":false}`；就绪 200 `{"status":"ready","service":"consent-asr","ready":true,"asr_backend":"faster-whisper","asr_model":"small","asr_version":"...","device":"cpu","compute_type":"int8"}`。
  - `POST /v1/verify-consent`：方案 a multipart（`audio` 文件、`challenge_text`、可选 `language` 默认 zh、可选 `threshold`）；方案 b JSON（`audio_base64` 等）；200 响应字段 `transcript/similarity/matched/challenge_text/threshold/digits_expected/digits_found/model/language/duration_ms/latency_ms`；400/413/503/500；后端实际使用方案 a 字段 `audio` + `challenge_text`。
  - M2/M3 占位：`POST /v1/sessions`、`WS /v1/sessions/{worker_session_id}/stream`、`POST /v1/sessions/{worker_session_id}/interrupt`（本轮不实现）。
- 未改动已冻结的 `contracts/openapi.yaml`、`ws-protocol.md`、`ws-messages.schema.json`；新增文件需 captain 审批。

## 2. 自动化测试

```text
$ cd backend && .venv/Scripts/python.exe -m pytest -o addopts="" -q
69 passed in 33.03s
```

覆盖：
- 认证：注册/重复邮箱/弱密码/登录/refresh 轮换与旧 token 失效/refresh 不能当 access/非法 token/需鉴权。
- 模型列表：公开字段、访客禁用、`pass_required`、draft 隐藏、maintenance、非法 Bearer 401。
- 角色底档：创建/列表/详情、魔术字节拒绝伪造 MIME、WebM 不能用于参考录音、超限 413、空白名称 422、删除级联 DB+文件、Range 206/416、`?token=` 播放。
- 越权（IDOR）：B 访问 A 的底档 GET/DELETE、媒体、授权 start/verify、会话引用全部 404。
- 授权核验：完整通过、错误文本 422、数字错误 422、失败 5 次作废挑战、过期挑战、挑战一次性、重复 start 作废旧挑战、非法 challenge_id、非法音频、WebM 支持、ASR 503 后挑战仍可重试、缺 multipart 字段 422。
- 会话闸：未授权底档 403 `CONSENT_NOT_VERIFIED`、已验证创建 realtime/turn_mp4、cascade 400、他人底档 404、`pass_required` 403 `ENTITLEMENT_REQUIRED`、maintenance 403 `MODEL_NOT_AVAILABLE`、未登录 401、非法 payload 422。
- MySQL 5.7 应用层校验：所有枚举/配额/输出模式、种子数据、Pydantic 拒绝非法值、中文数字相似度、存储路径遍历。
- 限流：固定窗口超限 429 + Retry-After、关闭开关、登录接口真实 429。
- 原有 M0：health 200/降级/不泄露凭据、契约 OpenAPI/WS Schema 校验、aiomysql connect_args 回归。

## 3. 联调启动（本地）

```bash
cd /d/Sentiluna/Muse/Muse-v0.1/backend
export PYTHONIOENCODING=utf-8
.venv/Scripts/python.exe -m alembic upgrade head   # 已执行，幂等
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- 根 `.env` 提供 `BACKEND_DATABASE_URL`（隧道 13306）与 `REDIS_Q_URL`/`REDIS_C_URL`（16380/16381）、`JWT_SECRET_KEY`、`UPLOAD_DIR`。
- 种子模型随迁移写入：`GET /api/v1/models` 返回 `muse-rivus`（`access_type=free`）。
- 授权核验依赖 18091 CPU ASR：未就绪时返回 503 `MODEL_UNAVAILABLE`（不阻塞登录/底档/模型页），Muse-model 启动 `POST /v1/verify-consent` 后即可完整联调授权闭环；测试/联调也可由前端提示稍后重试。

## 4. 契约差异/说明

1. 任务书写 `GET /users/me`；已冻结 openapi 定义的是 `GET /api/v1/me`，本实现遵循冻结契约。
2. 额外新增 `contracts/internal-model-api.md`（内部接口草案，未改公开契约）；需 captain 批准并通知 Muse-model。
3. M1 未实现 `GET/PATCH /api/v1/admin/models`（M4 范围），契约中保留。
4. `POST /sessions` 暂不扣配额/不连 worker（M2/M4 范围），仅落库 `sessions` 并返回 `worker_session_id=null`。
5. 公开契约仍为 v0.1.0，无破坏性改动。

## 4.1 Captain 批准与 PR 随访项（已完成）

- `contracts/internal-model-api.md` M1 范围（§2 `/health/ready`、§3 `/v1/verify-consent`）已获 Muse-captain 批准冻结为 **v0.1-M1**，并在 `contracts/CHANGELOG.md` 记录；Muse-model 已确认字段一致（gpu_workers commit 6153442）；§4 M2/M3 占位仍需后续审批。
- 授权核验 4 位随机数字改为 **1000–9999**（`str(1000 + secrets.randbelow(9000))`），避免前导零被 ASR 吞掉；新增 300 次生成断言测试。
- `HttpConsentAsrClient` 的 `httpx.AsyncClient` 增加 `trust_env=False`，确保回环 18091 不被本机 `HTTP_PROXY=127.0.0.1:10090` 代理转发；新增对应测试。
- 复测：`pytest -o addopts="" -q` -> **71 passed**。
- 联调服务已启动：`127.0.0.1:8000`（uvicorn，读取根 `.env` 指向隧道 13306/16380/16381），实测 `GET /api/v1/health` 返回 `data.status=ok`、`db.status=ok`、`redis.queue/cache=ok`；`GET http://127.0.0.1:18091/health/ready` 返回 200 `ready=true`（faster-whisper small cpu int8）。
- 供前端联调测试账号：`front-demo@example.com`（密码通过 herdr 单独告知，未写入报告/代码/git；role=user，已可登录 `/api/v1/me` 200）。
- 隧道若掉线：`powershell -ExecutionPolicy Bypass -File infra/start_tunnel.ps1`（重启后确认 13306/16380/16381 可达）。

## 4.2 PR 复审修复（M1-01 REQUEST_CHANGES）

- **P1-1 删除底档存在关联 sessions 时 500**：根因是 `fk_sessions_persona_profile_id` 为 `ON DELETE RESTRICT`，`delete_persona_profile` 未先清理 `sessions` 行触发 MySQL 外键 IntegrityError。修复：在同一事务内按序删除该底档关联的 `sessions`、`voice_consent_challenges`、`media_assets`，再删 `persona_profiles` 并清理磁盘文件（M2/M3 若需保留历史会话可改为软删/解除强引用）。新增后端测试 `tests/test_persona_profiles.py::test_delete_profile_with_dependent_session_deletes_session_and_files`；Muse-PR 的 `tests/e2e/test_m1_api.py::test_delete_profile_after_session_is_clean` 已实测通过。
- **P2-1 verify 先鉴权再读文件**：`POST .../voice-consent/verify` 现在先执行 `get_owned_profile` 归属校验（非所有者一律 404），再做限流、读取/校验上传音频；新增「非所有者 + 非法音频 -> 404」测试。
- **P2-2 start 限流**：`POST .../voice-consent/start` 增加用户级固定窗口限流（`CONSENT_START_LIMIT_PER_MINUTE`，默认 10/min，429 `AUTH_RATE_LIMITED`）；新增限流测试。
- **P2-3 授权句模板 ASR 稳定性**：将模板 3 调整为与模板 1 接近的措辞（「我确认同意使用本录音进行角色音色克隆，本次校验码为 {code}。」），降低真实 ASR 相似度误拒概率；前端 422 后可重新 start 获取新授权句。
- 复测：`pytest -o addopts="" -q` -> **74 passed**；对运行中的 8000 后端执行 Muse-PR `tests/e2e/test_m1_api.py` -> **7 passed**（含删除关联会话底档场景）。
- **并发 start 500 修复（Muse-front 联调反馈）**：同底档并发 `voice-consent/start` 在 InnoDB 下可能出现 `UPDATE ... pending` 间隙锁 + 后续 `INSERT` 死锁返回 500。修复：`start_voice_consent` 在修改挑战前先 `SELECT persona_profiles ... FOR UPDATE` 串行化同一底档的 start；保持「新 start 使旧 pending 失效」语义（与 Muse-PR e2e 单 pending 断言一致）。实测 5 个并发 start 全部 200 无 500；`tests/e2e/test_m1_api.py` 7 passed 复跑通过。前端已加 ref 守卫避免 StrictMode 重复调用。
- 未处理项（低/跨团队，记录待后续）：`ModelSeries.featured_version_id` ORM 未声明 FK（M4 autogenerate 前补）；媒体 `?token=` access log 脱敏（部署层/M4）；`.env.example` 增加 `TRUSTED_PROXY_IPS` 由 captain 维护；启动时记录存储绝对路径可作运维增强。

## 5. 目录纪律

- 仅改 `backend/` 与新增 `contracts/internal-model-api.md`；未触碰 `article/`、`frontend/`、`gpu_workers/`、`infra/`、`docs/`、根配置与根 `.env`。
- 未提交 `.env`、`.venv`、上传文件或任何真实密码/密钥；测试 DSN 与 JWT key 均为测试占位值。
