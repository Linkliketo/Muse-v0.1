# Muse-v0.1 Backend（Muse-back 独占目录）

FastAPI 业务后端（控制面）：认证与权限、模型门户、角色底档与音色授权核验、会话与配额、模型服务桥接、实时 WS 流式转发。
技术栈：Python 3.12 + FastAPI + SQLAlchemy 2.0 async + aiomysql + Alembic + httpx + redis.asyncio + MySQL 5.7+（服务器实测 5.7.44）+ Redis-Q/Redis-C（用户环境端口经隧道为 16380/16381，默认 6380/6381）。（MUSE-M0-01 起数据库由 PostgreSQL 切换为 MySQL，见 `contracts/CHANGELOG.md`。）
**本目录的 venv 不安装 PyTorch / CUDA，不直接加载模型。**

## 目录结构

```text
backend/
├─ app/
│  ├─ main.py            # FastAPI 入口、trace_id 中间件、统一错误信封
│  ├─ resources.py       # MySQL (aiomysql) engine / Redis-Q / Redis-C 长连接资源
│  ├─ db.py              # SQLAlchemy DeclarativeBase（M1 起放 ORM 模型）
│  ├─ core/config.py     # pydantic-settings 读取环境变量与根 .env（UTF-8）
│  ├─ core/errors.py     # 错误码注册表与信封
│  ├─ api/v1/health.py   # GET /api/v1/health
│  ├─ api/v1/router.py   # /api/v1 路由聚合
│  └─ schemas/           # Pydantic 响应模型
├─ alembic/              # Alembic 异步迁移（M1 起新增 versions/*.py）
├─ tests/                # pytest 自动化测试（含契约校验）
├─ reports/              # 交付报告
├─ requirements.txt      # 运行时依赖（无 torch）
├─ requirements-dev.txt  # 测试与契约校验依赖
└─ .venv/                # 本地独立虚拟环境（gitignore）
```

## 环境准备（Windows / Git Bash）

要求本机 Python 3.12（示例路径 `C:/Users/lings/AppData/Local/Programs/Python/Python312/python.exe`）。

```bash
cd /d/Sentiluna/Muse/Muse-v0.1/backend

# 1. 创建独立 venv（已创建可跳过）
"C:/Users/lings/AppData/Local/Programs/Python/Python312/python.exe" -m venv .venv

# 2. 安装依赖
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt

# 3. 准备根 .env（从模板复制后按需修改，.env 不入 git）
cp ../.env.example ../.env
```

所有配置读取根目录 `.env`（编码 UTF-8），字段名与 `.env.example` 一致：
`BACKEND_DATABASE_URL`、`REDIS_Q_URL`、`REDIS_C_URL`、`BACKEND_HOST`、`BACKEND_PORT`、
`BACKEND_DATABASE_URL`（格式 `mysql+aiomysql://user:password@host:3306/db?charset=utf8mb4`，真实地址/账号待 captain 确认）、`REDIS_Q_URL`、`REDIS_C_URL`、`STORAGE_ROOT`、`UPLOAD_DIR`、`OUTPUT_DIR`、`JWT_SECRET_KEY` 等。
**任何密钥都不得写进代码或提交到 git。**

## 启动服务

```bash
cd /d/Sentiluna/Muse/Muse-v0.1/backend
export PYTHONIOENCODING=utf-8
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# 或：.venv/Scripts/python.exe -m app
```

监听 `127.0.0.1:8000`，REST 前缀 `/api/v1`，WS 路径 `/ws/v1/sessions/{session_id}`（M3 实现）。
Swagger UI：`http://127.0.0.1:8000/docs`。

## 健康检查

```bash
curl -i http://127.0.0.1:8000/api/v1/health
```

- 进程存活即返回 HTTP 200；`data.status` 在 MySQL、Redis-Q、Redis-C 全部可达时为 `ok`，否则为 `degraded`。
- `data.db` / `data.redis.{queue,cache}` 给出 `status` 与 `latency_ms`；不返回连接串、主机、密码。
- 数据库与 Redis 连接信息由根 `.env` 提供；真实服务器地址与账号待 captain 确认，不写进代码或 git。

## 测试

```bash
cd /d/Sentiluna/Muse/Muse-v0.1/backend
export PYTHONIOENCODING=utf-8
.venv/Scripts/python.exe -m pytest
```

当前 M0 测试覆盖：health 200 / degraded / ok 注入、无凭据泄露、trace_id、统一错误信封，
以及 `contracts/openapi.yaml` OpenAPI 3.1 校验、`contracts/ws-messages.schema.json` 校验与二进制帧头测试向量。

## M1 已实现接口（与 contracts/openapi.yaml v0.1.0 对齐）

- `POST /api/v1/auth/register`、`POST /api/v1/auth/login`、`POST /api/v1/auth/refresh`、`GET /api/v1/me`
- `GET /api/v1/models`（公开；带 Bearer 时按用户计算 `can_use_now` / `required_action`）
- `GET/POST /api/v1/persona-profiles`、`GET/DELETE /api/v1/persona-profiles/{id}`（multipart：`name` + `portrait_file` JPG/PNG/WebP + `ref_audio_file` WAV/MP3/OGG；魔术字节校验、大小限制、随机文件名、防路径遍历）
- `POST /api/v1/persona-profiles/{id}/voice-consent/start`、`POST .../voice-consent/verify`（挑战句含随机 4 位数字，Redis-C TTL 10min + DB 留痕；ASR 通过 `MODEL_BRIDGE_BASE_URL/v1/verify-consent` 调用，可插拔）
- `POST /api/v1/sessions`（M1 权限闸：登录 + 底档归属 + `interaction_mode` 仅 `voice_direct` + 模型准入 + `CONSENT_NOT_VERIFIED` 403；`ws_path` 预留，M2/M3 补 worker 路由）
- `GET /api/v1/media/{asset_id}/play`（归属权校验 + 支持 `Authorization: Bearer` 或 `?token=`，HTTP Range 206）

认证细节：Argon2 密码哈希（`asyncio.to_thread`）、JWT HS256（access 30 分钟 / refresh 7 天，均可由 `.env` 调整）、`auth_sessions` 存 refresh token SHA-256 哈希并轮换；登录/注册/授权核验通过 Redis-C 固定窗口限流（`RATE_LIMIT_ENABLED=false` 可关闭，Redis 不可达时 fail-open 并记录日志）。
授权核验：`POST {MODEL_BRIDGE_BASE_URL}/v1/verify-consent`（见 `contracts/internal-model-api.md`）；18091 未就绪或超时返回 `503 MODEL_UNAVAILABLE`，不阻塞页面、不消耗/作废挑战（可重试）。
会话闸门：当前种子模型 `muse-rivus` 默认 `free`；`pass_required` 在 M4 资格表落地前返回 `403 ENTITLEMENT_REQUIRED`（预留）。

## M4 已实现接口（contract v0.2.0）

- 通行票（PRD Ch8）：
  - `POST /api/v1/passes/preview`（仅登录用户；未登录/无效 token -> 401 `PASS_LOGIN_REQUIRED`；只返回适用模型、时长、每日额度等最小字段，绝不返回批次/备注/人数；隐藏 draft/internal 模型名）。
  - `POST /api/v1/passes/redeem`（必需请求头 `Idempotency-Key`；单事务固定锁序 `passes ... FOR UPDATE` -> 校验 -> 插入 `pass_redemptions`/`entitlements` -> `activated_count+1`；同用户+同 key 幂等重放 `is_replayed=true`；双唯一约束兜底）。
  - 限流：preview/redeem 共用每账号 5 次/分钟（Redis-C），连续失败 10 次锁 30 分钟（`PASS_*` 错误码：404/409/410/403）。
- 账户：`GET /api/v1/account/summary`（用户与角色、独立资格卡列表含计算状态 active/expired/revoked、当日用量、模型可达性）。
- 系列订阅：`POST /api/v1/series/{slug}/subscribe`（公开、幂等、按 IP 限流，不返回 `unsubscribe_token`）。
- 管理员（仅 `role=admin`，非 admin 403 `AUTH_FORBIDDEN`）：
  - `GET /api/v1/admin/models`、`GET/PATCH /api/v1/admin/models/{id}`（上下线状态、`access_type`、`is_download_allowed`、`engine_config`、免费配额；仅传 `reason` 返回 400 `VALIDATION_ERROR`；无实际变更不写审计；每次实际变更写 `audit_logs`）。
  - `POST /api/v1/admin/passes`（生成批次与通行票：潮汐票 `duration_hours` 1..8760 必填；默认潮汐 unlimited=true/并发3、涌浪时长168/并发1；明文与 `invite_url` 仅创建响应返回一次，列表只返回 `masked_pass`；写 `audit_logs`）。
  - `GET /api/v1/admin/passes`（按批次/票种/状态过滤 + 分页，仅掩码）、`GET /api/v1/admin/passes/batches`（含激活计数）。
- `POST /api/v1/sessions` 已接入 `canAccess`：免费/通行票模式、资格快照、范围覆盖、多资格取最优（潮汐直达/不限量跳过日配额；涌浪按 `daily_turns` 最高、平额最早到期；不叠加）、`PASS_REQUIRED`/`ENTITLEMENT_EXPIRED`/`QUOTA_EXCEEDED`；`maintenance/draft/internal/archived` 状态门禁优先且 `unrestricted` 不能绕过；模型不可用返回 503 `MODEL_UNAVAILABLE`。
- 合规/AI 标识：`ModelSummary`、`SessionCreated`、`AdminModel` 均返回 `is_ai_generated=true` 与 `non_commercial_notice`；媒体播放响应头附 `X-AI-Generated: true`、`X-Non-Commercial: true`；默认 `is_download_allowed=false`；无任何支付/充值逻辑。
- 五个 Sentiluna 系列（Mirror/Muse/Mind/Sense/World）均为 `status=released`、`access_type=free`、`is_guest_allowed=true`、`is_download_allowed=false`，各绑定一个 `*-rivus v0.1.0` 模型（`featured_version_id` 指向）；Muse 为 `is_mock=false`（真实引擎接入位），其余四个为 `is_mock=true`/`adapter_type=mock` 占位；`GET /models` 公开可访问，访客对五个模型均 `can_use_now=true`。

### M3 实时流式 voice_direct（WS 公开端点 + bridge 内部流转发）

- 公开 WebSocket：`GET /ws/v1/sessions/{session_id}?token=<access_token>`（`ws://` 本地 / `wss://sentiluna.linkling.cn/ws/...` 线上）。`?token` 为 JWT access token；缺失/无效/过期 close `4401`，会话不存在/非所有者 close `4403`，非 `realtime_stream` 会话返回 `error{MODEL_UNSUPPORTED_MODE}` 后 close `4400`。
- 首条消息须在 10s 内发送 `{"type":"session.start","sample_rate":16000}`（`persona_profile_id` 若传须与会话一致）；非法/超时 close `4400`；随后后端打开 bridge 内部 WS（`MODEL_BRIDGE_BASE_URL` 主机 `/v1/sessions/{worker_session_id}/stream`，`ws(s)://`，`trust_env=False`），握手 `session.start -> session.ready`（ready 超时 `REALTIME_READY_TIMEOUT_SECONDS` 默认 15s），成功后向浏览器回 `{"type":"session.ready","session_id":"<会话id>"}`。
- 转发：浏览器二进制 `0x01` 上行 PCM（12 字节大端头 `>B3xQ`，保留字节必须为 0，负载必须为偶数且 ≤640 字节，timestamp_ms ≤24h）原样转发 bridge；bridge 下行 `0x02` PCM / `0x03` JPEG 原样转发浏览器（不重打包头与 timestamp）；bridge JSON `reply.start`/`reply.text_delta`（只读字幕，仅转发不落内容日志）/`reply.interrupted`/`reply.done` 过滤为公开字段后转发；bridge `error` 映射到公开错误码（未知/`NOT_FOUND` 映射 `MODEL_UNAVAILABLE`、`QUEUE_BUSY` 保留）。
- `session.ping` 本地回 `session.pong{client_time_ms}`（不透传）；`session.interrupt` 透传 bridge 并在本地标记当前 `reply_id` 为中断，bridge 回 `reply.interrupted`；同一 `reply_id` 的 `reply.interrupted` 与 `reply.done` 以先到为终态，被中断的 reply 即使迟到 `reply.done` 也不结算配额。
- 配额结算：仅对未被中断的 `reply.done{reply_id,audio_duration_ms}` 结算：`quota_usage_daily.turns_used +1`、`video_seconds_used += ceil(audio_duration_ms/1000)`；同一连接内按 `reply_id` 去重；配额行更新先锁用户行串行化，避免并发插入/超扣。
- 关闭与清理：客户端断开/异常/bridge 断开时取消转发任务、关闭 bridge WS（2s 超时）、best-effort `DELETE /v1/sessions/{worker_session_id}`（2s 超时）并将 `sessions.status=closed`、`closed_at` 写入；bridge 握手失败/ready 超时/异常断开向浏览器发 `error{MODEL_UNAVAILABLE}` 后 close `1011`。
- 帧/消息尺寸：文本帧 >16KiB close `1009`；二进制非法头/保留字节/type/timestamp/奇数长度 close `4400`；payload >640 字节 close `1009`。
- 配置：`REALTIME_START_TIMEOUT_SECONDS=10`、`REALTIME_READY_TIMEOUT_SECONDS=15`；依赖新增 `websockets==17.4`（`uvicorn[standard]` 已带）。内部契约见 `contracts/internal-model-api.md` §5（v0.3-M3 已冻结）。

## M6 多系列路由（contract v0.4.0）

- `POST /api/v1/sessions` 新增可选 `model_version_id`（UUID，可省略/null；缺省沿用默认非 mock Muse `voice_direct` 模型 `muse-rivus`，兼容旧客户端）；`SessionCreated` 必填回显 `model_version_id`。
- 校验顺序：底档归属 -> interaction_mode/参数校验 -> 底档授权核验（未核验 403 `CONSENT_NOT_VERIFIED`）-> 模型查找（不存在 404 `MODEL_NOT_FOUND`）-> 上下线状态（非 admin 仅 `trial`/`released` 可用；`draft/internal/canary/maintenance/archived` 返回 403 `MODEL_NOT_AVAILABLE`；admin 可预览 draft/internal/canary/maintenance，归档不可）-> mock/无引擎检查（`is_mock=true` 或 `adapter_type=mock`，当前非 Muse 四系列占位 -> 503 `MODEL_UNAVAILABLE`，清晰 message，**不落库会话、不调用 bridge、不扣配额**）-> 通行票资格/日配额 -> delivery_type 兼容 -> bridge 创建 worker 会话。
- Canary 策略统一：未实现灰度规则前，非管理员 canary 模型不可直接使用——`POST /sessions` 返回 403 `MODEL_NOT_AVAILABLE`，`GET /models` 返回 `can_use_now=false`、`required_action=coming_soon`（状态仍可见）；admin 可预览。
- `GET /api/v1/models` 返回 5 个系列准确的 `series_slug` / `model_key`（mirror/muse/mind/sense/world -> `*-rivus`，0.1.0，released/free/guest 可用）。
- `PUBLIC_WEB_BASE_URL` 默认与服务器 `.env` 均为 `https://sentiluna.linkling.cn`；管理员生成通行票的 `invite_url` 使用该域名（`https://sentiluna.linkling.cn/redeem?pass=...`）。

## M5 已实现接口（contract v0.3.0）

- 邮箱验证码与找回密码：
  - `POST /api/v1/auth/email-code`（`email` + `purpose=register|password_reset`）发送 4 位数字（1000-9999）验证码；Redis-C 仅存 **HMAC-SHA256 哈希**（服务端密钥），TTL 600s、一次性、最多 5 次尝试（删除式原子消费，并发只成功一次），Redis 故障时 fail-closed；发送限流 1 次/邮箱/60s、5 次/邮箱/小时、每 IP 20 次/小时（`Retry-After`）；统一 200 响应防枚举；SMTP 失败返回 503 `EMAIL_SEND_FAILED` 且不残留验证码。
  - `POST /api/v1/auth/register` **现在必须携带 `email_code`**（4 位数字；已消费/过期返回 400 `AUTH_CODE_INVALID`/`AUTH_CODE_EXPIRED`；旧客户端需先请求验证码）。
  - `POST /api/v1/auth/password-reset/request`（统一 200，防枚举）、`POST /api/v1/auth/password-reset/confirm`（强密码 8-128 含字母数字，成功后撤销该用户全部 `auth_sessions` refresh token）。
- 通行票申请与审核：
  - `POST /api/v1/pass-applications`（登录用户；教育资格字段；`requested_series` 仅 `mirror/muse/mind/sense/world` 白名单并去重；单 pending 由用户行锁串行化，重复 409 `PASS_APPLICATION_PENDING`）、`GET /api/v1/pass-applications/me`。
  - 管理员：`GET /api/v1/admin/pass-applications?status=...`；`POST .../{id}/approve`（固定锁序 application -> pass；pass 必须 unused/未过期/未发放且存在加密明文；`delivery_mode=email` 在事务内通过 SMTP 发送明文，硬超时 ≤10s，失败整体回滚（application 仍 pending、pass 仍 unused、无 grant/audit 残留）返回 503 `EMAIL_SEND_FAILED`；`account` 模式不发信；approve 响应不回显明文；写 `audit_logs`）；`POST .../{id}/reject`（必填 reason）。
  - `GET /api/v1/account/pass-grants` 与 `GET /api/v1/account/summary` 的 `granted_passes`：仅本人；`pass_plain` 仅 `delivery_mode=account` 且 `status=unclaimed` 时返回，email 模式/已激活/过期/撤销均为 null。
- 明文通行票加密存储：Fernet（`PASS_ENCRYPTION_KEY` 为种子经 SHA-256 派生；未设置时由 `JWT_SECRET_KEY` 派生并记录 warning），`passes.pass_plain_encrypted` 与 `pass_grants.pass_plain_encrypted` 均为密文，列表/审计/响应不回显明文（account 模式本人未激活场景除外）。
- 邮件发送：`EMAIL_SENDER=stub|smtp`、`SMTP_HOST`、`SMTP_PORT`、`SMTP_USE_SSL`、`SMTP_USERNAME`、`SMTP_AUTH_CODE`、`SMTP_FROM`、`SMTP_FROM_NAME` 仅从环境变量/.env 读取；生产 `smtp` 使用 `aiosmtplib` 异步发送并带硬超时（≤10s）；`stub` 仅日志记录收件人/主题，不打印验证码/正文；测试使用可录制的 stub（不发送真实邮件，日志/响应不输出验证码、明文与 SMTP 凭据）。**真实 `SMTP_AUTH_CODE` 严禁写入代码、测试、报告、CHANGELOG 或提交文件。**

## M2 已实现接口（turn-mp4 保底链路，contract v0.2.0 + internal-model-api v0.2-M2-draft）

- `POST /api/v1/sessions`：权限/配额/底档核验通过后，从 `UPLOAD_DIR` 读取角色肖像与参考录音，通过 `ModelBridgeClient`（`httpx.AsyncClient(trust_env=False)`）调用 `MODEL_BRIDGE_BASE_URL` 的 `POST /v1/sessions` 创建 worker 会话并保存 `worker_session_id`；bridge 不可用/失败返回 503 `MODEL_UNAVAILABLE` 且不落库会话。
- `POST /api/v1/sessions/{id}/turn-mp4`：校验会话归属（他人 404）、`delivery_type=turn_mp4`、底档归属与授权、模型准入/日配额、音频魔术字节/大小；调用 bridge `POST /v1/sessions/{worker_session_id}/turn-mp4`（`audio_file` + `turn_id`）；返回 `reply_text/audio_base64(WAV)/video_base64(MP4)/duration_ms` 后由后端写入 `OUTPUT_DIR/sessions/{session_id}/turns/{turn_id}/audio.{wav,mp3,ogg}` 与 `video.mp4`，创建 `media_assets`（`turn_audio`/`turn_video`），事务内递增 `quota_usage_daily`（turns_used+1、ceil(duration_ms/1000) 秒），返回 `TurnMp4Response{reply_text,audio_url,video_mp4_url,duration_ms,is_ai_generated,non_commercial_notice}`；失败的 turn 不扣配额、不产生文件/资产。
- 配置：`MODEL_ASR_BASE_URL`（授权核验 ASR，默认回退为 `MODEL_BRIDGE_BASE_URL`；部署时 18091）、`MODEL_BRIDGE_BASE_URL`（M2 会话桥接，经隧道 18092）、`MODEL_CONNECT_TIMEOUT_SECONDS`(5)、`MODEL_SESSION_TIMEOUT_SECONDS`(90)、`MODEL_TURN_TIMEOUT_SECONDS`(180)；内部字段见 `contracts/internal-model-api.md`（v0.2-M2-draft 已与 Muse-model 对齐，待 captain 批准冻结）。
- 生成的媒体文件通过既有 `GET /api/v1/media/{asset_id}/play` 鉴权播放（支持 Range 与 `?token=`，响应头含 `X-AI-Generated: true` / `X-Non-Commercial: true`）。

## 管理员账号

- 启动引导：设置根 `.env` 的 `BOOTSTRAP_ADMIN_EMAIL` / `BOOTSTRAP_ADMIN_PASSWORD`（有效邮箱格式；密码 8+ 位含字母数字）。启动时若该邮箱不存在则创建 `role=admin` 用户；已存在不覆盖；配置非法或 DB 不可达只记 warning，不阻塞启动。
- 运维 CLI：`.venv/Scripts/python.exe -m app.cli create-admin --email admin@sentiluna.dev --password '<strong-password>' --nickname Admin`（创建或提升为 admin，需有效邮箱格式与强密码；密码仅通过参数/环境提供，不入库明文/仓库）。
- 联调环境管理员账号（密码通过 herdr 告知）：`admin@sentiluna.dev`、`admin-demo@example.com`（均为 role=admin；共享服务器数据库，联调测试请使用唯一前缀账号避免污染）。

## 数据库迁移（Alembic）

```bash
cd /d/Sentiluna/Muse/Muse-v0.1/backend
.venv/Scripts/python.exe -m alembic upgrade head
```

- 连接串来自 `.env` 的 `BACKEND_DATABASE_URL`（`alembic/env.py` 注入），`alembic.ini` 不含真实密码。
- 目标数据库为 **MySQL 5.7+**（用户服务器实测 **5.7.44**；InnoDB / utf8mb4，驱动 `aiomysql` + `cryptography`；本地经隧道访问，真实连接串只从根 `.env` 的 `BACKEND_DATABASE_URL` 读取）。
- `aiomysql.connect` 仅接受 `connect_timeout`（整数秒）与 `charset` 等自身签名参数，**不得**传 PyMySQL 专属的 `read_timeout`/`write_timeout`（已修复并有 `tests/test_resources.py` 回归测试）。
- **MySQL 5.7 重要限制：`CHECK` 约束只解析不强制执行**（8.0.16+ 才强制）。因此 M1 迁移：
  - 仍显式命名所有约束（`pk_`/`fk_`/`uk_`/`ck_`/`idx_`），并在 ORM 模型/迁移保留 `VARCHAR(32)` + `CheckConstraint` 作为 schema 文档与未来升级 8.x 的兼容声明；
  - 所有枚举、范围、跨字段一致性（如潮汐票时长 1-8760 小时、scope 与 allowed_targets 一致性、最后一个 admin 保护）**必须在应用层（Pydantic + 业务校验/事务）强制校验**，不能依赖数据库 CHECK 拦截；
  - 不使用 PostgreSQL 专属语法：不用 JSONB（用 `JSON`）、不用 `gen_random_uuid()`（UUID 由后端生成 `str(uuid4())` 存 `CHAR(36)`）、不使用 PG 数组/部分索引。
- 保留命名规范：复数 snake_case 表名、`id` UUID 主键、`<单数>_id` 外键、`is_` 布尔（`TINYINT(1)`）、`_at` 时间、`*_type` 枚举、`status` 状态、`pk_/fk_/uk_/ck_/idx_` 约束前缀。
- 未写入任何真实连接串。
- 部署可移植性：数据库/Redis/存储/模型地址/JWT 密钥全部来自环境变量或 `.env`（同时支持 `backend/.env` 与仓库根 `.env`，根 `.env` 优先）；代码内无本地绝对路径、无隧道专用配置。服务器部署只需拷贝 `backend/`（不含 `.venv`），在服务器侧生成独立 `.env`（本机 MySQL `127.0.0.1:3306`、Redis `6380/6381`），单 worker 启动：`.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 18100`（服务器 8000 为既有 camera-service，禁止占用）。

M1 迁移 `alembic/versions/20261227_0001_m1_core.py` 创建 `users`、`auth_sessions`、`model_series`、`model_versions`、`persona_profiles`、`media_assets`、`voice_consent_challenges`、`sessions`，并预置 5 个系列（Mirror/Muse/Mind/Sense/World，tagline 按 PRD §2.2）与 Muse 模型 `muse-rivus v0.1.0`（voice_direct、free、trial、2D video）。
M4 迁移 `20261227_0002_m4_passes.py` 创建 `pass_batches`、`passes`、`pass_redemptions`、`entitlements`、`quota_usage_daily`、`email_subscriptions`、`audit_logs`；`20261227_0003_release_series_models.py` 发布 5 个系列模型并更新 `featured_version_id`。
MySQL 5.7 不强制执行 CHECK：所有枚举/范围/一致性由 `backend/app/core/validation.py` + Pydantic 校验（`tests/test_validation.py` 覆盖），CHECK 仅保留显式命名作为文档与升级 8.x 兼容。

## 契约

- REST：`../contracts/openapi.yaml`
- WS 协议：`../contracts/ws-protocol.md`、`../contracts/ws-messages.schema.json`
- 变更记录：`../contracts/CHANGELOG.md`（冻结后改动须先获 Muse-captain 批准）

## 边界

- 只写 `backend/`；`contracts/` 首次起草已获授权，后续修改需 captain 批准。
- 不改 `gpu_workers/`、`frontend/`、`infra/`、`docs/`；不安装 torch/CUDA；不直连模型端口以外的越权操作。
- 上传与输出文件保存到仓库外 `STORAGE_ROOT`，通过后端鉴权接口受控访问（M1/M2 实现）。
