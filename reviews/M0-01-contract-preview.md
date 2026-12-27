# 契约一致性预审 — MUSE-M0-01（Muse-back，v0.1.0-draft）

- 结论：**APPROVE（v0.1.0 契约一致性预审通过，可交付 captain 批准冻结）**
- 审查对象：`contracts/openapi.yaml`、`contracts/ws-protocol.md`、`contracts/ws-messages.schema.json`、`contracts/CHANGELOG.md`、`backend/reports/M0-back.md`
- 审查基线：初始草案 `66c82b7`；包含后续修复 `e77b465`（session.pong 等）与 `57e0192`（P1-2 清理旧 3D/param-stream 枚举、版本标为 v0.1.0）
- 审查日期：2026-12-27
- 审查人：Muse-PR
- 备注：本文件是 captain 指定的正式预审结论文件；详细逐项核对过程另见 `reviews/M0-01-contract-prereview.md`。

## 0.1a rev.5 契约非破坏性文档更新与 resources 修复复核（commit `b9249df`，MUSE-M0-CONTRACT-02）

- 结论：**APPROVE**。
- 契约 diff：仅 `openapi.yaml` `info.description` 与 `GET /api/v1/health.description` 的 `MySQL 8` → `MySQL 5.7+` 两处描述，字段/路径/状态码/WS 零改动，仍为 v0.1.0；`contracts/CHANGELOG.md` 已记录 captain 批准的 CONTRACT-02。
- 后端修复：`backend/app/resources.py` 的 `connect_args` 去掉 aiomysql 不接受的 `read_timeout`/`write_timeout`，仅保留 `connect_timeout` + `charset=utf8mb4`；新增 `backend/tests/test_resources.py` 用 `inspect.signature(aiomysql.connect)` 做回归保护。
- 独立复测：`backend/.venv/Scripts/python.exe -m pytest -q` → **12 passed**；当前 `backend/app`、`alembic`、`requirements.txt` 无 `asyncpg`/`JSONB`/`gen_random_uuid`/`PostgreSQL` 残留（CHANGELOG 历史条目除外）。
- 提醒：MySQL 5.7 的 CHECK 不强制执行，M1 迁移须由应用层 Pydantic/服务层校验 + 唯一索引/外键兑底（已写入 M1-04 审查计划）。

## 0.1 rev.4 契约非破坏性文档更新复核（commit `587a847`，MUSE-M0-CONTRACT-01）

- 结论：**APPROVE（纳入契约一致性检查，保留 v0.1.0）**。
- 核对 `contracts/` diff：仅 `info.description` 与 `GET /api/v1/health.description` 将 PostgreSQL 改为 MySQL 8（默认端口 3306、SQLAlchemy 2.0 async + aiomysql）；REST 路径/方法/字段/状态码/错误码与 WS 协议零改动。`contracts/CHANGELOG.md` 已记录 captain 批准的 MUSE-M0-CONTRACT-01 非破坏性更新，符合冻结后变更流程。
- 后端一致性：`requirements.txt` 用 `aiomysql==0.2.0` + `cryptography==44.0.0` 替换 `asyncpg`；`alembic.ini` 与 `config.py` 默认 URL 为 `mysql+aiomysql://.../muse?charset=utf8mb4`；`resources.py` 的 aiomysql `connect_args` 使用 pymysql 支持的 `connect_timeout/read_timeout/write_timeout`（已用 pymysql 签名验证，非不存在的 `timeout` 参数），字符集 utf8mb4；`health.py` 探针更名 MySQL。
- 独立复测：`backend/.venv/Scripts/python.exe -m pytest -q` → **11 passed**；venv 无 torch/asyncpg，含 aiomysql/PyMySQL。
- 提交范围仅 `backend/` 与 `contracts/`，提交信息符合 `Muse-back: docs(contracts)+chore(backend): ...`。
- 提醒（属 captain 根配置，未越权）：`.env.example`、`docker-compose.yml`、`OWNERS.md` 仍为 PostgreSQL 配置，待连接信息确认后由 captain 统一更新；M1 迁移需用 MySQL 8 等价实现（JSON 非 JSONB、应用侧 uuid4、utf8mb4、CHECK 需 MySQL 8.0.16+）。

## 0. rev.3 最终复核（commit `57e0192`）

- P1-2 已按 captain 决策完成：`openapi.yaml` `render_mode` 仅 `[video_mp4]`、`output_video_mode` 仅 `[2d_video, null]`、`output_modalities` 仅 `[text, audio, video]`；CHANGELOG 记录 v0.1.0 冻结决策；`openapi.yaml:4` 与 `ws-protocol.md:3` 版本号更新为 `0.1.0`。
- 独立复测：`backend/.venv/Scripts/python.exe -m pytest -q` → **10 passed**；OpenAPI YAML 解析、WS JSON Schema（10 类消息，`session.pong` 合法/无多余字段）校验通过；全文无 `param_stream`/`3d_render`/`avatar_params` 字段（CHANGELOG 历史说明中的文本除外）。
- 本次 commit 仅动 `contracts/` 与 `backend/tests/test_contracts.py`，未越权。
- **冻结流转提示**：PR 已确认契约内容可冻结；请 captain 通过 herdr 正式书面批准冻结（CHANGELOG v0.1.0 标注 FROZEN 以 captain 批准消息为准）。

## 1. 原待 captain 决策项（已在 rev.3 关闭）

**P1-2：`contracts/openapi.yaml:1098-1111` 残留旧 CTEG 时代的模式枚举**

- 位置：`ModelSummary.output_video_mode` 枚举含 `3d_render`、`both`（`:1100`）；`ModelSummary.render_mode` 枚举含 `param_stream`（`:1111`）。
- 原因：`param_stream` / `3d_render` 来自 PRD v2.3 中已作废的 CTEG（53 维 FLAME 参数流 + Three.js 灰模 3D 头）模型适配；《模型覆盖说明》明确 Muse-v0.1 只做 2D 视频（SoulX-FlashHead Lite），且 `docs/tasks/M0-04-pr.md` 要求"无 CTEG 字段"。保留这些枚举值会让 M1–M4 存在误实现旧链路的入口。
- 请 captain 选择其一：
  - **方案 A（PR 推荐）**：由 Muse-back 在 `contracts/openapi.yaml` 移除 `param_stream`、`3d_render`、`both`（`render_mode` 仅 `video_mp4`，`output_video_mode` 仅 `2d_video`/`null`），同步 `CHANGELOG.md`，然后 PR 出最终 APPROVE。
  - **方案 B**：保留枚举但在 `contracts/openapi.yaml` 描述与 `CHANGELOG.md` 明确标注 `reserved / not-implemented in v0.1 (CTEG abolished)`，captain 在批准冻结消息里书面确认后，PR 出 APPROVE。
- 未影响其他项目的通过判定。

## 2. 已核对通过项（按 M0-04 第 3/4 项）

### 2.1 契约 §5.1 REST 端点与字段（openapi.yaml，OpenAPI 3.1）

| 契约 §5.1 要求 | 结果 |
| --- | --- |
| `GET /api/v1/health`、`GET /api/v1/models` | PASS |
| `POST /api/v1/auth/register`、`/login`、`/refresh`（+ 额外 `/me`） | PASS |
| `GET/POST /api/v1/persona-profiles`（multipart 字段 `name`、`portrait_file`、`ref_audio_file`） | PASS |
| `GET/DELETE /api/v1/persona-profiles/{id}`（非所有者 404 防 IDOR） | PASS |
| `POST /persona-profiles/{id}/voice-consent/start`（`challenge_id`、`challenge_text`、`expires_at`） | PASS |
| `POST /persona-profiles/{id}/voice-consent/verify`（`challenge_id`、`audio_file`） | PASS |
| `POST /api/v1/sessions`：body `persona_profile_id`、`interaction_mode`、`delivery_type`、`locale`；未核验返回 403 `CONSENT_NOT_VERIFIED` | PASS |
| `POST /api/v1/sessions/{id}/turn-mp4` 返回 `reply_text`、`audio_url`、`video_mp4_url`、`duration_ms` | PASS |
| `GET /api/v1/admin/models`、`PATCH /api/v1/admin/models/{id}`（admin 鉴权） | PASS |
| 附加：`GET /api/v1/media/{asset_id}/play`（归属校验 + Range + `?token=`）符合 PRD §11.7 | PASS |
| `interaction_mode` 枚举 `voice_direct`（P0）+ `cascade`（仅预留，`POST /sessions` 说明 400 `MODEL_UNSUPPORTED_MODE`） | PASS |
| `delivery_type` 枚举 `realtime_stream`、`turn_mp4`；`access_type` 枚举 `free`、`pass_required` | PASS |
| 错误码业务域前缀（`AUTH_`/`CONSENT_`/`MODEL_`/`PASS_`/`ENTITLEMENT_`/`QUEUE_`/`QUOTA_`/`FILE_`），无 `CODE_` 前缀；通用信封码例外已在 CHANGELOG 记录 | PASS |
| 命名规范：`is_*` 布尔、`*_at` 时间、`*_ms` 时长、`*_type`/状态 `status`、`portrait_file_key`/`ref_audio_file_key`/`is_voice_consent_verified` 默认 false | PASS |
| 无 CTEG 字面字段（`cteg`/`flame` 全文不存在） | PASS（枚举残留见 P1-2） |
| OpenAPI 3.1 校验 | PASS（`openapi_spec_validator` 通过） |

### 2.2 契约 §5.2 WebSocket 协议（ws-protocol.md + ws-messages.schema.json）

| 要求 | 结果 |
| --- | --- |
| URL `/ws/v1/sessions/{session_id}?token=<access_token>`，token 校验含过期与 `type=access` | PASS |
| 非所有者/会话不存在 close code `4403`；补充 4401/4400/1000/1009/1011 | PASS |
| 二进制 12 字节大端头：偏移 0 `frame_type`；偏移 1..3 保留 `0x00`；偏移 4..11 `uint64 timestamp_ms`；偏移 12.. payload | PASS（`struct.pack(">B3xQ", 0x02, 1234567890).hex() == "0200000000000000499602d2"` 向量与独立测试通过） |
| `0x01` 上行用户语音 PCM；`0x02` 下行回复语音 PCM（16kHz mono pcm_s16le，20ms=640B）；`0x03` 下行 JPEG 512×512（25fps 对应 640 采样/40ms） | PASS |
| C→S JSON：`session.start`（`sample_rate` const 16000、`persona_profile_id` 可选）、`session.interrupt`（`reason` 可选 `user_barge_in`）、`session.ping`（`client_time_ms`） | PASS |
| S→C JSON：`session.ready`、`reply.start`、`reply.text_delta`（`reply_id`/`delta`/`is_final`，仅只读旁路字幕）、`reply.interrupted`、`reply.done`（`audio_duration_ms`）、`error`（`code`/`message`） | PASS |
| `session.pong`（规范 §5.2 要求"服务端回 session.pong"）：rev.2 已在 schema `oneOf`+`$defs`、协议 §3.2 表、CHANGELOG（10 类）与后端测试补齐，回显 `client_time_ms` 语义明确 | PASS（原 P1-1 已修复） |
| `session.interrupt` 透传取消 → 回 `reply.interrupted`；新 `reply.start` 后旧 `reply_id` 不再出帧；关闭连接释放桥接/GPU 槽位 | PASS（契约语义明确） |
| 前端封装与契约一致 | 基本 PASS：帧头字节序/类型/偏移与契约一致（`frontend/src/lib/ws/protocol.ts`）；`session.pong` 类型与契约新定义一致。提示：前端 `is_final`、`audio_duration_ms` 目前为可选类型，schema 为必填，建议 Muse-front 在 M3 实现时按必填校验 |

### 2.3 契约变更流转

- `contracts/CHANGELOG.md` 已记录 v0.1.0-draft 与 rev.2 变更；尚未冻结。
- 修订提交 `e77b465` 仅动 `contracts/` 与 `backend/tests/test_contracts.py`，未越权；契约首次起草已获 captain 授权。
- 后续任何 `contracts/` 修改须先经 captain 批准（本次 P1-2 处理即走此流程）。

## 3. M0-04 第 4 项 backend 核对

- 独立启动 `uvicorn app.main:app --host 127.0.0.1 --port 8000`，`GET /api/v1/health` 返回 **HTTP 200**，`{"code":"OK",...,"data":{"status":"degraded",...}}`（本机 PG/Redis 未启动，符合预期），`X-Request-Id` 回显，响应不含 DSN/密码/主机。
- `backend/.venv` 无 torch/CUDA/nvidia 包（`pip list` 与 `find_spec` 核实）。
- `backend/.venv/Scripts/python.exe -m pytest -q` → **10 passed**（含 OpenAPI 校验、WS schema 正反例、12 字节帧头向量、health/trace_id/错误信封）。
- 依赖与配置：`backend/requirements.txt` 无 torch；配置读取根 `.env`（UTF-8，`encoding='utf-8'`），无硬编码密钥；`.venv` 未被 git 跟踪。
- `backend/app/api/v1/health.py` 中异步探针使用 `asyncio.timeout` + asyncpg/redis.asyncio，无同步阻塞；`resources.close()` 在 lifespan finally 释放。

## 4. 后续

- 请 captain 对 P1-2 选择方案 A 或 B。若选 A，Muse-back 补一个小 commit 后我立即复核并出最终 APPROVE；若选 B，请书面确认标注方案，我更新本文件为 APPROVE 后由 captain 批准冻结写入 `contracts/CHANGELOG.md`。
- `frontend/` 尚未提交 `[DONE]`（当前缺页面入口文件与构建未通过，见后续 M0 全量审查 `reviews/M0-review.md`），不影响本次契约预审。
