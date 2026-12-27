# 契约一致性预审 — MUSE-M0-01（Muse-back，v0.1.0-draft，冻结前）

- 预审结论：**REQUEST_CHANGES（冻结前需处理 2 项 + 3 项低优先级确认）**；rev.2 更新（commit `e77b465`）：P1-1 已修复通过，低优项 1/2 已处理，仅剩 P1-2 待 captain 决策。
- 审查对象：`contracts/openapi.yaml`、`contracts/ws-protocol.md`、`contracts/ws-messages.schema.json`、`contracts/CHANGELOG.md`（commit `66c82b7`）
- 预审日期：2026-12-27
- 审查人：Muse-PR
- 说明：本报告为冻结前预审；`contracts/` 正式冻结需 captain 书面批准。backend 骨架与 health 200 已在本轮同步核实通过（见文末）。

## 1. 必改项（冻结前）

### P1-1 `session.pong` 消息在契约中缺失（规范要求存在，三方已出现不一致）

- 位置：
  - `contracts/ws-messages.schema.json:6-16`（`oneOf` 仅 9 项，无 `session_pong` 定义）
  - `contracts/ws-protocol.md:68-80`（§3.2 服务端→客户端消息表无 `session.pong` 行；但同文件 `:66` 与 `:93` 时序图明确"服务端回 `session.pong`"）
  - `contracts/CHANGELOG.md:19` 声称覆盖"全部 9 种文本帧消息"（实际含 pong 应为 10 种）
- 原因：接口契约规范 §5.2 `session.ping` 行明确要求"服务端回 `session.pong`"。前端已按 `session.pong` 实现（`frontend/src/lib/ws/protocol.ts:99,156-160` `ServerSessionPong`），但 JSON Schema 不允许该消息，后端/模型侧按 Schema 校验会拒绝或遗漏，形成三方不一致。
- 修改要求：
  1. `ws-messages.schema.json` 的 `oneOf` 与 `$defs` 增加 `session_pong`（建议 `required: ["type"]`，`type: {"const": "session.pong"}`，可选 `client_time_ms`（integer ≥ 0，回显 client 值）；`additionalProperties: false`）。
  2. `ws-protocol.md` §3.2 表补 `session.pong` 行，并明确 `client_time_ms` 是回显还是服务端时间。
  3. 更新 `CHANGELOG.md` 消息数量描述；`backend/tests/test_contracts.py` 的合法消息样例补一条 `session.pong` 用例。

### P1-2（需 captain 决策，建议冻结前清理）残留旧 CTEG/P1 时代的模式枚举

- 位置：`contracts/openapi.yaml`
  - `:1098-1100` `ModelSummary.output_video_mode` 枚举含 `3d_render`、`both`
  - `:1109-1111` `ModelSummary.render_mode` 枚举含 `param_stream`
- 原因：`param_stream`（参数流）与 `3d_render` 是 PRD v2.3 中 CTEG 53 维 FLAME/Three.js 灰模时代的模式值；模型覆盖说明已作废 CTEG，Muse-v0.1 P0 唯一形态是 2D 视频（`2d_video` / `video_mp4`）。虽然字段名不含 "cteg"，但保留这些枚举值容易让 M1–M4 误实现 3D 参数流分支，与本里程碑"无 CTEG 字段"的验收项相冲突。
- 修改要求（推荐）：P0 契约中移除 `param_stream` 与 `3d_render`/`both`（`render_mode` 仅保留 `video_mp4`；`output_video_mode` 仅保留 `2d_video`/`null`），或至少明确标注 `deprecated/not-implemented` 并由 captain 在冻结说明中确认；`adapter_type` 保留 `[video_mp4, mock]` 无问题。
- 说明：若 captain 认为这属于旧 PRD 通用字段可在后续里程碑开放，请在 `contracts/CHANGELOG.md` 记录决策后按低优先级处理。

## 2. 低优先级确认项（不阻塞冻结，建议一并修正）

1. `contracts/openapi.yaml:1308-1313` `AdminModel.request_timeout_ms` 类型写成 `[object, 'null']` 且内含 `asr_ms/text_ms/video_ms`，但未声明 `required`/`additionalProperties`；字段名 `_ms` 容易被误解为整数。建议明确为 `type: [object, 'null']` + `additionalProperties: false`，并写明"对象，各子键单位为毫秒"。
2. `contracts/openapi.yaml` `ErrorResponse.code` 枚举含 `VALIDATION_ERROR`/`INTERNAL_ERROR`/`RESOURCE_NOT_FOUND`/`QUOTA_EXCEEDED`（无域前缀）。PRD Ch15.1 要求业务域前缀；通用错误码可接受，建议在 ChangeLog 注明其为通用信封码例外，或统一改为 `QUOTA_` 前缀域（如保持 `QUOTA_EXCEEDED` 需 captain 确认）。
3. 模型服务内部接口契约（`127.0.0.1:18091` 的 `/health/ready`、`POST /v1/sessions`、`WS /v1/sessions/{worker_session_id}/stream`、`POST /v1/verify-consent`）当前不在 `contracts/` 中；M0 任务未强制，但 M1/M2 前需由 back + model 对齐并落盘 `contracts/`，否则"三方一致"只覆盖前端与后端。请 captain 排入 M1 任务。

## 3. 已核对通过项

| 契约 §5.1/§5.2 要求 | 结果 | 位置/证据 |
| --- | --- | --- |
| §5.1 全部 REST 端点（health/models/auth register-login-refresh/persona-profiles CRUD + voice-consent start-verify/sessions/turn-mp4/admin models GET-PATCH） | PASS | `openapi.yaml` paths 16 条（含额外 `/me`、`/media/{asset_id}/play`） |
| POST `/persona-profiles` multipart 字段 `name`/`portrait_file`/`ref_audio_file` | PASS | `PersonaProfileCreateRequest` |
| `is_voice_consent_verified` 默认 false、`voice_consent_at`、`portrait_file_key`、`ref_audio_file_key` 字段 | PASS | `PersonaProfile` |
| 未核验克隆返回 403 `CONSENT_NOT_VERIFIED` | PASS | `POST /sessions` 403 描述 + ErrorResponse 枚举 |
| `interaction_mode` 仅 `voice_direct` 实现，`cascade` 预留并拒绝 | PASS | `InteractionMode` enum + `POST /sessions` 400 `MODEL_UNSUPPORTED_MODE` 描述 |
| `delivery_type` 枚举 `realtime_stream`/`turn_mp4` | PASS | `DeliveryType` |
| turn-mp4 返回 `reply_text`/`audio_url`/`video_mp4_url`/`duration_ms` | PASS | `TurnMp4Response` |
| 无 `cteg`/`flame` 字面字段 | PASS | 全文检索无 |
| WS 鉴权 `?token=<access_token>`，非所有者 close `4403` | PASS | `ws-protocol.md` §1、`openapi.yaml` `/ws/v1/sessions/{session_id}`（另定义 4401/4400 等，不冲突） |
| 二进制帧 12 字节 Big-Endian 头（0=frame_type，1..3 保留 0，4..11 uint64 timestamp_ms，12.. payload） | PASS | `ws-protocol.md` §2.2 与 `struct.pack(">B3xQ", 0x02, 1234567890)` 测试向量；与规范 §5.2 完全一致 |
| `0x01/0x02/0x03` 方向与负载 16kHz mono pcm_s16le（20ms=640B）、JPEG 512×512 25fps/640 采样 | PASS | `ws-protocol.md` §2.2 表 |
| JSON 事件 `session.start`（sample_rate=16000）、`session.interrupt`（reason 可选 user_barge_in）、`session.ping`、`session.ready`、`reply.start`、`reply.text_delta`（只读旁路）、`reply.interrupted`、`reply.done`、`error` | PASS（除 pong 缺失见 P1-1） | schema `$defs` 9 项 + protocol §3 |
| 前端封装协议字段与契约一致 | 部分 | `frontend/src/lib/ws/protocol.ts` 帧头/字节序/类型与契约一致；多了 `session.pong`（契约应补）；`is_final`/`audio_duration_ms` 在前端为可选而 schema 为必填，建议前端改为必填校验以严格对齐 |
| 错误码域前缀（AUTH_/PASS_/MODEL_/QUEUE_/CONSENT_/ENTITLEMENT_/FILE_） | PASS | `ErrorResponse.code` 枚举；无 `CODE_` 前缀 |
| 命名规范（is_ 布尔、_at 时间、_ms 时长、*_type 枚举、status） | PASS | schema 字段 |
| 后端健康检查实测 | PASS | 本轮独立启动 uvicorn：`GET /api/v1/health` 返回 HTTP 200，`code=OK`、`data.status=degraded`（PG/Redis 未启动，符合预期），响应不含 DSN/密码/主机 |
| 后端依赖无 torch/CUDA | PASS | `pip list` 无 torch/cuda/nvidia 包；`find_spec('torch')` 为 None |
| 后端测试 | PASS | `backend/.venv/Scripts/python.exe -m pytest -q` → 10 passed |
| 目录纪律 | PASS | `66c82b7` 仅动 `backend/` 与 `contracts/`；`backend/.venv` 未被跟踪；无 `.env` 入库 |
| 小瑕疵（非阻塞） | 提示 | 提交信息 `feat(backend,contracts): ...` 缺 `Muse-back:` 角色前缀，后续按 OWNERS §2.4 格式 |

## 4. rev.2 复审记录（commit `e77b465`，2026-12-27）

- P1-1 `session.pong`：**PASS**。`ws-messages.schema.json` 已加入 `oneOf` 与 `$defs.session_pong`（`required: [type]`、可选 `client_time_ms` integer ≥ 0、`additionalProperties: false`）；`ws-protocol.md` §3.1/§3.2 已补回显语义；`CHANGELOG.md` 数量改为 10 类；`backend/tests/test_contracts.py` 增合法/非法用例；独立复跑 `pytest -q` → 10 passed。
- 低优 1 `request_timeout_ms`：已加 `additionalProperties: false` 与毫秒单位描述，PASS。
- 低优 2 通用错误信封码：已在 CHANGELOG 注明例外，PASS。
- P1-2（`param_stream`/`3d_render`/`both` 枚举）：仍待 captain 决策。
- 提交信息符合 `Muse-back: fix(...)` 格式；本次 commit 仅动 `backend/tests/test_contracts.py` 与 `contracts/`，无越权。

## 5. 结论与后续

- 请 Muse-back 修正 P1-1（必须）并按 captain 对 P1-2 的决策修改或记录；修正后在 herdr 回报，我复审通过后由 captain 书面批准冻结并写入 `contracts/CHANGELOG.md`。
- M0 全量审查结论待 frontend 交付构建通过后汇总至 `reviews/M0-review.md`。
