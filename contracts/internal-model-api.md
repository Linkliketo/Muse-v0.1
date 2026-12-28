# 内部模型服务接口契约（ASR 18091 / Bridge 18092，后端 → 模型服务）

> 状态：v0.1-M1 已冻结（§2/§3）；**M2 扩展 v0.2-M2 已由 Muse-captain 批准冻结（2026-12-28，Muse-model 已确认字段，§4）**；M3 流式（§5）仍为占位
> 范围：仅后端调用；ASR 使用 `MODEL_ASR_BASE_URL`（未设置时默认等于 `MODEL_BRIDGE_BASE_URL`；部署时 ASR=`127.0.0.1:18091`，Bridge 经隧道=`127.0.0.1:18092`）；前端绝不直连。
> 说明：本文件是内部网络契约，不改变已冻结的 `contracts/openapi.yaml` / `ws-protocol.md` / `ws-messages.schema.json`（面向浏览器的公开契约）。

## 1. 通用约定

- 监听：本机回环/隧道地址，由根 `.env` 配置：`MODEL_ASR_BASE_URL`（授权核验 CPU ASR，默认 18091）与 `MODEL_BRIDGE_BASE_URL`（M2 会话桥接，经隧道 18092）。
- 编码：UTF-8 JSON；错误统一返回 `{"code": "...", "message": "..."}`（错误码沿用 `MODEL_UNAVAILABLE` / `MODEL_UNSUPPORTED_MODE` / `VALIDATION_ERROR` 等）。
- 后端调用必须使用 `httpx.AsyncClient`，配置超时（`CONSENT_ASR_TIMEOUT_SECONDS` 默认 30s），不得阻塞事件循环。
- 服务未就绪（`/health/ready` 非 200 或连接失败/超时）：后端对前端返回 `503` + `MODEL_UNAVAILABLE`（`POST /sessions`、`verify-consent` 均不崩溃、不长时间挂起）。
- M1 只实现 `GET /health/ready` 与 `POST /v1/verify-consent`（Muse-model 的独立 CPU ASR 进程，与 M2 bridge 复用 18091 端口、按路由区分）。
- M2/M3 的 `/v1/sessions` 与 `WS /v1/sessions/{worker_session_id}/stream` 本文档先占位，待高算力服务恢复后细化并经 captain 批准。

## 2. GET /health/ready

ASR 进程加载模型（warmup）完成前返回 `503`，完成后返回 `200`。

加载中 `503`：

```json
{"status": "loading", "service": "consent-asr", "ready": false}
```

就绪 `200`：

```json
{
  "status": "ready",
  "service": "consent-asr",
  "ready": true,
  "asr_backend": "faster-whisper",
  "asr_model": "small",
  "asr_version": "...",
  "device": "cpu",
  "compute_type": "int8"
}
```

- 后端健康检查不因 18091 未就绪而失败；仅在用户调用授权核验时按 `MODEL_UNAVAILABLE` 优雅降级。
- 备用/后续拆分端口时，须在本文件更新并由 captain 批准。

## 3. POST /v1/verify-consent（M1 授权核验 CPU ASR）

后端调用方式：`multipart/form-data`（方案 a）。同时支持 `application/json`（方案 b）供调试/其他客户端使用。

### 3.1 请求（方案 a，multipart/form-data，后端实际使用）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `audio` | file | 是 | 用户朗读音频，支持 wav/mp3/ogg/webm 等；后端已先用魔术字节校验并限制大小 |
| `challenge_text` | string | 是 | 系统下发的授权挑战句（含随机 4 位数字） |
| `language` | string | 否 | 默认 `zh` |
| `threshold` | number | 否 | 可选相似度阈值（0–1）；后端不传时由服务端使用默认配置 |

### 3.2 请求（方案 b，application/json，可选）

```json
{
  "audio_base64": "<base64>",
  "challenge_text": "我确认授权使用本录音进行音色克隆，本次随机校验码为 4821。",
  "language": "zh",
  "threshold": 0.8
}
```

### 3.3 成功响应 `200`

```json
{
  "transcript": "我确认授权使用本录音进行音色克隆，本次随机校验码为四八二一。",
  "similarity": 0.94,
  "matched": true,
  "challenge_text": "我确认授权使用本录音进行音色克隆，本次随机校验码为 4821。",
  "threshold": 0.8,
  "digits_expected": "4821",
  "digits_found": "4821",
  "model": "faster-whisper-small",
  "language": "zh",
  "duration_ms": 1234,
  "latency_ms": 456
}
```

- `transcript`：必填，ASR 识别文本（空/纯噪音时返回空字符串，后端按不通过处理）。
- `similarity`：归一化中文文本相似度（difflib SequenceMatcher，0–1）。
- `matched`：`4 位数字命中 && similarity >= threshold`。
- `digits_expected` / `digits_found`：期望的数字与转写中抽取到的数字串（含中文数字转换后的结果）。
- 后端**不信任客户端输入**：拿到 `transcript` 后仍会用自身 `CONSENT_MATCH_THRESHOLD` 再次计算相似度与数字命中作为最终闸门（防御性双校验）；模型返回的 `matched` 可用于日志/调试。

### 3.4 错误响应

| HTTP | 场景 | 响应体示例 |
| --- | --- | --- |
| `400` | 参数缺失/非法、音频无法解码 | `{"code": "VALIDATION_ERROR", "message": "..."}` |
| `413` | 音频超过服务端大小限制 | `{"code": "FILE_TOO_LARGE", "message": "..."}` |
| `503` | 模型加载中/未就绪 | `{"code": "MODEL_UNAVAILABLE", "message": "..."}` |
| `500` | 推理内部错误 | `{"code": "INTERNAL_ERROR", "message": "..."}` |

- 后端对 `503` 与连接失败/超时统一映射为前端 `503 MODEL_UNAVAILABLE`；`400`/`413` 也映射为 `MODEL_UNAVAILABLE`（不向用户暴露内部细节）。
- 后端请求超时默认 30s（`CONSENT_ASR_TIMEOUT_SECONDS`，可在根 `.env` 调整）。

## 4. M2：会话桥接与 turn-mp4 保底链路（v0.2-M2，FROZEN 2026-12-28）

> 部署：Muse-model 在 2×3090 主机启动 `session_bridge`（FastAPI），经 SSH 隧道映射到后端主机 `127.0.0.1:18092`（`MODEL_BRIDGE_BASE_URL=http://127.0.0.1:18092`）。所有请求必须走 `httpx.AsyncClient(trust_env=False)`，后端连接超时默认 5s，建会话超时 90s，turn 生成超时 180s（可在 `.env` 调整；首轮/长回复可设 180–300s）。

### 4.1 GET /health/ready

- 就绪 `200`：`{"status":"ready","service":"session_bridge","ready":true,"model":"SoulX-FlashHead-Lite","model_version":"...","gpu_index":1,"warmup_done":true,"vram_used_mb":1234,"vram_total_mb":24576}`（附加字段允许，后端只要求 `status=="ready"` 且 HTTP 200）。
- 加载/预热中 `503`：`{"status":"loading","service":"session_bridge","ready":false}`（或 `{"status":"not_ready"}`）。
- 后端未就绪/连接失败/超时时，对浏览器返回 `503 MODEL_UNAVAILABLE`，不得 500。

### 4.2 POST /v1/sessions（创建 worker 会话）

请求 `multipart/form-data`（后端从 `UPLOAD_DIR` 读取角色底档文件后上传）：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `session_id` | string(form, UUID) | 是 | 后端 `sessions.id`，幂等键：重复提交同一 `session_id` 返回同一 `worker_session_id` 与 `status=ready` |
| `persona_profile_id` | string(form, UUID) | 是 | 角色底档 id（用于日志/缓存键） |
| `locale` | string(form) | 否 | `zh-CN`（默认）或 `en-US` |
| `interaction_mode` | string(form) | 否 | 固定 `voice_direct`（cascade 拒绝） |
| `portrait_file` | file | 是 | 角色参考肖像 JPG/PNG/WebP（512×512 由 worker 预处理/预编码 LTX-VAE 潜变量并缓存） |
| `ref_audio_file` | file | 是 | 参考录音 WAV/MP3/OGG（worker 重采样为 16kHz 单声道，用于 ⑤ 音色系统提示） |

成功响应 `200`（或 `201`）：

```json
{"session_id": "<backend session uuid>", "worker_session_id": "<opaque worker id>", "status": "ready"}
```

错误：`400/422` `{"code":"VALIDATION_ERROR","message":"..."}`；`503` `{"code":"MODEL_UNAVAILABLE"|"QUEUE_BUSY","message":"..."}`（预热未完成、单路并发已占用等）；`500` `INTERNAL_ERROR`。

### 4.3 POST /v1/sessions/{worker_session_id}/turn-mp4（一轮非流式生成）

请求 `multipart/form-data`：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `audio_file` | file | 是 | 用户本轮聊天音频（WAV/MP3/OGG/WebM；worker 重采样 16kHz 单声道送入 ⑤） |
| `turn_id` | string(form, UUID) | 否 | 后端生成的轮次 id（用于日志追踪/幂等提示） |

成功响应 `200` `application/json`（二进制大字段用 Base64，避免 multipart 响应解析歧义）：

```json
{
  "reply_text": "回复文字（只读字幕/日志用途）",
  "audio_base64": "<WAV bytes base64>",
  "audio_mime_type": "audio/wav",
  "video_base64": "<MP4 bytes base64>",
  "video_mime_type": "video/mp4",
  "duration_ms": 2345,
  "latency_ms": 8123
}
```

- `audio_base64`：回复语音 WAV（16kHz 单声道 PCM s16le，含 WAV 头）；`video_base64`：带音轨的 512×512@25fps MP4（H.264 + AAC，`-movflags +faststart`），画面含 AI 生成标识（由 worker 或后端合规标识保证；后端响应另带 `is_ai_generated=true` 与 `non_commercial_notice`）。
- 后端落盘到 `OUTPUT_DIR`（`outputs/sessions/{session_id}/turns/{turn_id}/audio.{wav|mp3|ogg}` 与 `video.mp4`），创建 `media_assets`（`turn_audio` / `turn_video`）并通过 `/api/v1/media/{asset_id}/play` 提供受控播放。
- 错误：`400/422` `VALIDATION_ERROR`；`413` `FILE_TOO_LARGE`；`503` `MODEL_UNAVAILABLE`（未就绪/并发占用/生成失败）/`QUEUE_BUSY`；`500` `INTERNAL_ERROR`。
- 后端将任何 4xx/5xx/连接失败/超时/响应格式错误统一映射为浏览器侧 `503 MODEL_UNAVAILABLE`（记录 trace 日志，不泄露内部细节）；失败的 turn 不扣减配额、不产生 media_assets。

### 4.4 DELETE /v1/sessions/{worker_session_id}（可选清理）

- 成功 `200`/`204`；不存在 `404`。后端可在会话关闭时尽力调用（失败仅记日志），用于释放肖像潜变量缓存等 worker 侧资源；M3 流式关闭时也复用它。

## 5. M3：流式接口占位（后续审批，不实现）

### 5.1 WS /v1/sessions/{worker_session_id}/stream

- 用途：后端 ↔ 模型桥接内部实时流；帧格式与 JSON 事件对齐冻结的 `contracts/ws-protocol.md`（12 字节大端头 `struct '>B3xQ'`，`0x01/0x02/0x03`，`session.start/ready/interrupt/ping/pong/reply.* /error`），由后端负责对浏览器侧的鉴权、只读字幕转发、打断透传与关闭释放。
- 打断：内部流接收 `session.interrupt` 或等价内部消息，停止当前回复并回 `reply.interrupted`。

### 5.2 POST /v1/sessions/{worker_session_id}/interrupt（占位）

- 备选非 WS 打断通道（若内部流不承载打断）；字段：`reason`（可选 `user_barge_in`）。最终以 M3 对齐结果为准。

## 6. 变更流程

- **v0.1-M1 已冻结（2026-12-27，Muse-captain 批准）**：§2 `/health/ready`（ASR）、§3 `/v1/verify-consent` 字段与错误码以本文档为准。
- **v0.2-M2 已冻结（2026-12-28，Muse-captain 批准）**：§4 `GET /health/ready`（bridge）、`POST /v1/sessions`、`POST /v1/sessions/{worker_session_id}/turn-mp4`、`DELETE /v1/sessions/{worker_session_id}`；Muse-model 已确认字段（turn 生成超时默认 180s，可在 `.env` 调整至 180–300s）。冻结后的 M2 字段变更须先经 herdr 获 Muse-captain 批准。
- 任何字段变更须同步后端 `backend/app/services/consent_asr.py` / `model_bridge.py` 与 `backend/tests/`，并通知 Muse-model。
