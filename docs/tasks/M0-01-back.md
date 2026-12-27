# MUSE-M0-01 Muse-back：契约草案 + 后端骨架

- 优先级：P0
- 里程碑：M0
- 独占目录：`backend/`、`contracts/`（契约首次起草已获 captain 授权）
- 依据：接口契约规范 §4、§5、§6 M0 行；模型覆盖说明 §2、§4

## 交付物

1. `contracts/openapi.yaml`（OpenAPI 3.1）
   - 必须覆盖契约 §5.1 全部端点与 §5.2 的 WS 握手鉴权说明：
     - `GET /api/v1/health`
     - `GET /api/v1/models`
     - `POST /api/v1/auth/register`、`/auth/login`、`/auth/refresh`
     - `GET/POST /api/v1/persona-profiles`、`GET/DELETE /api/v1/persona-profiles/{id}`
     - `POST /api/v1/persona-profiles/{id}/voice-consent/start`、`/verify`
     - `POST /api/v1/sessions`
     - `POST /api/v1/sessions/{id}/turn-mp4`
     - `GET /api/v1/admin/models`、`PATCH /api/v1/admin/models/{id}`
   - 字段命名遵守 PRD Ch15：布尔 `is_`、时间 `_at`、枚举 `*_type`、时长带单位；错误码业务域前缀（`AUTH_/PASS_/MODEL_/QUEUE_/CONSENT_`）。
   - `interaction_mode` 枚举包含 `voice_direct`（P0 实现）与 `cascade`（仅预留，标注未实现）。
   - `delivery_type` 枚举：`realtime_stream`、`turn_mp4`。
   - 不得出现 CTEG / 53 维 FLAME 相关字段。
2. `contracts/ws-protocol.md` + `contracts/ws-messages.schema.json`
   - 严格按契约 §5.2：连接 `?token=<access_token>`，非所有者 close `4403`；二进制 12 字节 Big-Endian 头（`frame_type` 0x01/0x02/0x03，`timestamp_ms` uint64）；JSON 事件 `session.start/session.interrupt/session.ping` 与 `session.ready/reply.start/reply.text_delta/reply.interrupted/reply.done/error`。
3. `contracts/CHANGELOG.md`：记录 v0.1.0-draft 起草时间与内容摘要。
4. `backend/` 可启动 FastAPI 骨架：
   - 独立 `.venv`（Python 3.12，不安装 torch/CUDA）。
   - `GET /api/v1/health` 返回 200，含 `status`、`version`、`db`/`redis` 可达性字段（不泄露连接串/密码）。
   - 读取根 `.env`（用 `python-dotenv` 或 pydantic-settings，`encoding='utf-8'`），不得写死密钥。
   - `backend/README.md` 写明启动命令与依赖安装。
5. `backend/reports/M0-back.md`：交付报告（改了哪些文件、启动命令实测输出、health 200 证据）。

## 约束

- 只在 `backend/` 与 `contracts/` 写文件；不得提交 `.env`、`.venv`（已在 `.gitignore`）。
- 提交前用 `.git/muse-git.lock` 互斥；只 `git add backend/ contracts/`。
- 契约草案完成后立即 `[DONE]` 通知 captain，由 captain 交 Muse-PR 做三方一致性检查后书面冻结；冻结前可改草案，冻结后任何改动需走审批。
