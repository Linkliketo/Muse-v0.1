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
MySQL 5.7 不强制执行 CHECK：所有枚举/范围/一致性由 `backend/app/core/validation.py` + Pydantic 校验（`tests/test_validation.py` 覆盖），CHECK 仅保留显式命名作为文档与升级 8.x 兼容。

## 契约

- REST：`../contracts/openapi.yaml`
- WS 协议：`../contracts/ws-protocol.md`、`../contracts/ws-messages.schema.json`
- 变更记录：`../contracts/CHANGELOG.md`（冻结后改动须先获 Muse-captain 批准）

## 边界

- 只写 `backend/`；`contracts/` 首次起草已获授权，后续修改需 captain 批准。
- 不改 `gpu_workers/`、`frontend/`、`infra/`、`docs/`；不安装 torch/CUDA；不直连模型端口以外的越权操作。
- 上传与输出文件保存到仓库外 `STORAGE_ROOT`，通过后端鉴权接口受控访问（M1/M2 实现）。
