# MUSE-M0-01 Muse-back 交付报告

- 任务：MUSE-M0-01（M0 契约草案 + 后端骨架）
- 负责人：Muse-back
- 完成时间：2026-12-27
- 状态：[DONE] 待 Muse-captain 审阅并交 Muse-PR 做三方一致性检查后冻结

## 1. 交付物清单

### 1.1 contracts/（v0.1.0-draft，待批准冻结）

| 文件 | 内容 |
| --- | --- |
| `contracts/openapi.yaml` | OpenAPI 3.1，16 条路径覆盖任务要求全部端点：`GET /api/v1/health`、`GET /api/v1/models`、`POST /api/v1/auth/register|login|refresh`、`GET/POST /api/v1/persona-profiles`、`GET/DELETE /api/v1/persona-profiles/{id}`、`POST /api/v1/persona-profiles/{id}/voice-consent/start|verify`、`POST /api/v1/sessions`、`POST /api/v1/sessions/{id}/turn-mp4`、`GET /api/v1/admin/models`、`PATCH /api/v1/admin/models/{id}`；另含 PRD §16.2/§11.7 所需的 `GET /api/v1/me` 与 `GET /api/v1/media/{asset_id}/play`（归属权鉴权 + Range），以及 `/ws/v1/sessions/{session_id}` 握手说明条目 |
| `contracts/ws-protocol.md` | WS 握手 `?token=<access_token>`、close code（4401/4403/4400/1000/1009/1011）、12 字节大端头 `struct('>B3xQ')`、`0x01/0x02/0x03` 负载、JSON 事件时序、打断/只读字幕/关闭释放资源规则、测试向量 |
| `contracts/ws-messages.schema.json` | JSON Schema 2020-12，覆盖全部 9 种文本帧消息：`session.start`、`session.interrupt`、`session.ping`、`session.ready`、`reply.start`、`reply.text_delta`、`reply.interrupted`、`reply.done`、`error` |
| `contracts/CHANGELOG.md` | 记录 v0.1.0-draft 起草时间与内容摘要 |

契约要点确认：

- 统一信封 `{code, message, data, trace_id}`；错误码业务域前缀 `AUTH_/CONSENT_/MODEL_/PASS_/ENTITLEMENT_/QUEUE_/QUOTA_/FILE_`。
- `interaction_mode` 枚举 `voice_direct`（P0 实现）与 `cascade`（预留，P0 返回 400 `MODEL_UNSUPPORTED_MODE`）。
- `delivery_type` 枚举 `realtime_stream`、`turn_mp4`。
- `access_type` 枚举 `free`、`pass_required`；模型状态 `draft/internal/canary/trial/released/maintenance/archived`。
- 命名遵守 PRD Ch15：布尔 `is_*`、时间 `_at`、时长带 `_ms/_seconds/_hours`、枚举 `*_type`、状态 `status`。
- 全文无 CTEG / 53 维 FLAME 字段（已由模型覆盖说明作废）。
- 错误语义：未过授权核验创建克隆会话 403 `CONSENT_NOT_VERIFIED`；越权访问角色底档/会话/媒体返回 404（防 IDOR 枚举）；通行票 `ENTITLEMENT_REQUIRED` / `ENTITLEMENT_EXPIRED` / `PASS_*`。

### 1.2 backend/（可启动骨架）

| 文件 | 说明 |
| --- | --- |
| `backend/app/main.py` | FastAPI 入口、lifespan 资源管理、trace_id 中间件、CORS、统一错误信封（HTTPException/校验错误/未捕获异常） |
| `backend/app/core/config.py` | pydantic-settings 读取根 `.env` + `backend/.env`（`encoding='utf-8'`），字段名对齐根 `.env.example`（`BACKEND_DATABASE_URL`、`REDIS_Q_URL`、`REDIS_C_URL`、`STORAGE_ROOT` 等），无硬编码密钥 |
| `backend/app/resources.py` | 懒连接 SQLAlchemy 2.0 async engine + `redis.asyncio` Redis-Q/Redis-C 客户端，带连接/读取超时，关闭时统一 dispose/aclose |
| `backend/app/api/v1/health.py` | `GET /api/v1/health` 返回 `code/message/data/trace_id`，`data` 含 `status`、`version`、`db`（status/latency_ms）、`redis`（queue/cache 分项），不返回连接串/主机/密码 |
| `backend/app/core/errors.py` | 错误码注册表、信封工具、`AppError` |
| `backend/app/db.py` | SQLAlchemy `DeclarativeBase`（M1 ORM 基类） |
| `backend/alembic.ini`、`backend/alembic/env.py` | Alembic 异步迁移配置，连接串从 `.env` 注入，ini 无真实密码 |
| `backend/requirements.txt`、`requirements-dev.txt` | Python 3.12 轻量依赖（FastAPI/uvicorn/sqlalchemy/asyncpg/alembic/redis/httpx/PyJWT/argon2-cffi/python-multipart）；**无 torch/CUDA** |
| `backend/pytest.ini`、`backend/tests/` | 10 条测试：health、错误信封、trace_id、契约合法性与 WS 消息样例、二进制帧头向量 |
| `backend/README.md` | 依赖安装、venv、启动命令、健康检查、测试、Alembic、契约与边界说明 |
| `backend/.venv/` | Python 3.12.4 独立虚拟环境（gitignore） |

## 2. 实测证据

### 2.1 依赖与 Python 版本

```text
$ backend/.venv/Scripts/python.exe --version
Python 3.12.4
$ backend/.venv/Scripts/python.exe -c "import fastapi, sqlalchemy, asyncpg, redis, httpx, alembic; print('deps ok', fastapi.__version__)"
deps ok 0.115.6
```

### 2.2 自动化测试

```text
$ cd backend && .venv/Scripts/python.exe -m pytest
..........                                                               [100%]
10 passed in 1.97s
```

覆盖：health 依赖不可达返回 200 + `degraded`；不泄露密码/DSN/主机；注入探针返回 `ok`；trace_id 生成与回显；404 错误信封；OpenAPI 3.1 校验；WS JSON Schema 校验（9 种合法消息 + 4 种非法消息拒绝）；`struct.pack('>B3xQ', 0x02, 1234567890).hex() == '0200000000000000499602d2'`。

### 2.3 服务真实启动 + health 200

当前本机未启动 Docker（PG/Redis 端口未开），因此实测为 `degraded`，HTTP 状态码 200：

```text
$ cd backend && .venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)

$ curl -s -i http://127.0.0.1:8000/api/v1/health
HTTP/1.1 200 OK
Content-Type: application/json
X-Request-Id: f0b24a58a9314851bb3ca3a2db8b71c1

{"code":"OK","message":"","data":{"status":"degraded","version":"0.1.0","db":{"status":"down","latency_ms":1517.42},"redis":{"status":"down","latency_ms":1514.76,"queue":{"status":"down","latency_ms":1514.76},"cache":{"status":"down","latency_ms":1514.11}}},"trace_id":"f0b24a58a9314851bb3ca3a2db8b71c1"}
```

测试后已关闭 uvicorn，8000 端口确认释放。启动基础设施后，同一接口将返回 `"status":"ok"` 且三项 `latency_ms` 为真实探测值（已由注入探针单测覆盖）。

### 2.4 Alembic 配置自检

```text
$ .venv/Scripts/python.exe -m alembic upgrade head --sql
INFO  [alembic.runtime.migration] Generating static SQL
...
（配置加载成功；M0 尚无业务迁移，M1 起新增 versions/*.py）
```

## 3. Docker Compose 需求清单核对（根 `docker-compose.yml` 为 captain 所有，此处仅核对）

| 需求 | 期望 | 现有 `docker-compose.yml` 核对结果 |
| --- | --- | --- |
| PostgreSQL 16 | `postgres:16-alpine`，`127.0.0.1:5432:5432`，库/用户/密码来自环境变量，持久卷，健康检查 | 符合 |
| Redis-Q | `redis:7-alpine`，`127.0.0.1:6380:6380`，`maxmemory-policy noeviction`，`appendonly yes`，持久卷，健康检查 | 符合 |
| Redis-C | `redis:7-alpine`，`127.0.0.1:6381:6381`，`maxmemory 512mb`，`maxmemory-policy allkeys-lru`，健康检查 | 符合 |
| 端口避让 | 不使用 6379，不暴露到 0.0.0.0 | 符合（均绑定 127.0.0.1） |

结论：无需额外交付 compose 需求清单，现有根配置已满足后端 M0/M1 需要。当前环境未安装 docker CLI，故本机未能实际 `docker compose up` 验证连接串；后端探测逻辑已按 `BACKEND_DATABASE_URL`、`REDIS_Q_URL`、`REDIS_C_URL` 对接。

## 4. 需 captain / PR 确认的契约决策点

1. **health 状态语义**：进程存活即 HTTP 200，依赖不可达用 `data.status="degraded"` 表达，便于 M0 在无 Docker 环境通过验收；如需 readiness 503 可后续加 `/api/v1/health/ready`（当前未加）。
2. **补充端点**：在 §5.1 端点外新增 `GET /api/v1/me`（PRD §16.2）与 `GET /api/v1/media/{asset_id}/play`（PRD §11.7 归属权鉴权 + Range，支持 `?token=` 供 `<video>`/`<audio>` 使用）；角色底档肖像/参考录音也复用该媒体端点。
3. **WS close code 扩展**：除契约指定的 `4403` 外，明确 `4401`（token 缺失/无效/过期）、`4400`（协议错误/首条非 `session.start`/10 秒超时）、`1000`、`1009`、`1011`。
4. **cascade 预留**：`interaction_mode` 枚举含 `cascade`，P0 请求该值返回 400 `MODEL_UNSUPPORTED_MODE`；`SessionCreateRequest` 必填 `interaction_mode` 与 `delivery_type`，`locale` 默认 `zh-CN`。
5. **token 过期字段命名**：使用 `access_token_expires_in_seconds` / `refresh_token_expires_in_seconds`，以符合 PRD Ch15 时长单位后缀规范。
6. **模型列表可见性**：`GET /api/v1/models` 返回 `draft/internal/canary` 之外的可见项；管理员在 `/admin/models` 可见全部。

## 5. 目录与提交纪律

- 仅写入 `backend/` 与 `contracts/`；未改 `article/`、`gpu_workers/`、`frontend/`、`infra/`、`docs/`、根配置。
- 未提交 `.env`、`.venv`、缓存或任何密钥；`.gitignore` 已覆盖。
- `contracts/` 当前为草案，等待 captain 批准 + Muse-PR 三方一致性检查后冻结；冻结前可继续按反馈修订。
- 提交使用 `.git/muse-git.lock` 互斥，仅 `git add backend/ contracts/`。

## 6. MUSE-M0-CONTRACT-01 非破坏性变更（数据库切换 PostgreSQL -> MySQL）

Captain 批准后执行（用户指示以 MySQL 替代 PostgreSQL；不改任何 REST/WS 字段与路径）：

- `contracts/openapi.yaml`：`info.description` 与 `/api/v1/health` 描述由 PostgreSQL 改为 MySQL（后按 CONTRACT-02 统一为 MySQL 5.7+）；新增数据存储说明 bullet；`info.version` 保持 `0.1.0`；CRLF 换行保持，diff 仅 3 插入 1 删除。
- `contracts/CHANGELOG.md`：新增 `v0.1.0 — non-breaking doc update (MUSE-M0-CONTRACT-01)` 记录 captain 批准与变更范围。
- 后端驱动选定 **aiomysql**（纯 Python + PyMySQL，Windows 兼容稳妥），新增 `cryptography==44.0.0` 以支持 MySQL 默认 `caching_sha2_password` 认证；移除 `asyncpg`。
- `backend/app/core/config.py`：默认 DSN 改为 `mysql+aiomysql://muse@127.0.0.1:3306/muse?charset=utf8mb4`（不含密码；真实连接信息待用户提供）。
- `backend/app/resources.py`：aiomysql `connect_args` 使用整数秒 `connect_timeout`/`read_timeout`/`write_timeout` 与 `charset=utf8mb4`；健康探测仍由 `asyncio.timeout` 精确限时。
- `backend/app/api/v1/health.py`：`_probe_postgres` 重命名为 `_probe_mysql`（查询仍为 `SELECT 1`，响应字段 `db`/`redis` 不变）。
- `backend/alembic.ini`：占位 URL 改为 `mysql+aiomysql://muse@127.0.0.1:3306/muse?charset=utf8mb4`；M1 迁移将使用 MySQL 5.7+ 等价实现（`JSON` 代替 JSONB、应用生成 UUID 存 `CHAR(36)`；MySQL 5.7 不强制 CHECK，需应用层校验）。
- `backend/tests/`：conftest 测试 DSN 与探针名同步；新增断言确保 openapi 文档使用 MySQL 5.7+ 且不含 PostgreSQL。
- 实测：`pytest` -> **11 passed**；设置 `BACKEND_DATABASE_URL=mysql+aiomysql://muse@127.0.0.1:3306/muse?charset=utf8mb4` 启动 uvicorn，`GET /api/v1/health` 返回 HTTP 200（`status=degraded`，本机无 MySQL/Redis 实例）。
- 待 captain/用户：根 `.env` 与 `.env.example`（captain 所有）仍为旧 `postgresql+asyncpg://...:5432` 连接串，在连接信息确定后需同步替换为 `mysql+aiomysql://...:3306/...`，否则后端启动时读取旧 URL 会因缺少 asyncpg 驱动失败。

## 7. BUG 修复：aiomysql connect_args（MUSE-M0-01）

- 现象：用户阿里云 MySQL 已通过隧道 `127.0.0.1:13306` 可连通，但 `GET /api/v1/health` 返回 `db=down`。
- 根因复现：`backend/app/resources.py` 的 `connect_args` 传入 `read_timeout`/`write_timeout`，而 `aiomysql.connect` 签名无此二参数（仅 PyMySQL 支持），连接直接抛 `TypeError: connect() got an unexpected keyword argument 'read_timeout'`，健康探测吞异常返回 `down`。
- 修复：移除 `read_timeout`/`write_timeout`，仅保留 `connect_timeout`（整数秒）与 `charset=utf8mb4`；在 `resources.py` 注释标明限制。
- 回归测试：新增 `backend/tests/test_resources.py`，monkeypatch 捕获传给 `create_async_engine` 的 `connect_args`，断言所有键均属于 `inspect.signature(aiomysql.connect).parameters`，且不含 `read_timeout`/`write_timeout`。
- 数据库版本更正：用户服务器为 **MySQL 5.7.44（非 8.0）**，`CHECK` 约束不强制执行。README 已记录：M1 迁移保留显式约束命名与 `CheckConstraint` 声明作为文档/未来兼容，但枚举、范围、跨字段一致性必须在应用层强制校验。
- 契约同步：MUSE-M0-CONTRACT-02（captain 批准）已将 `contracts/openapi.yaml` 的 datastore 描述与 backend 文档统一为 `MySQL 5.7+`（服务器实测 5.7.44），CHANGELOG 已记录；字段/路径未变，版本仍 `0.1.0`。
- 实测：修复后 `pytest` 12 passed；读取根 `.env`（不提交）直连 `SELECT VERSION()` 返回 `5.7.44`；在 127.0.0.1:8010 启动服务后 `GET /api/v1/health` 返回 `200`，`data.status=ok`，`db.status=ok`，`redis.status=ok`（queue/cache 均 ok）。

## 8. 下一步（M1，待派单）

认证（Argon2 + JWT + refresh 轮换 + 限流）、模型种子与 `GET /models` 准入计算、`persona_profiles` CRUD（multipart 魔术字节校验、大小限制、路径遍历防护、STORAGE_ROOT 存储、IDOR 404）、voice-consent start/verify（独立 ASR 接口，不污染后端 venv）、`canAccess` 权限与通行票核心逻辑、用户隔离自动化测试。
