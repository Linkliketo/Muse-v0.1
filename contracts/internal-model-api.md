# 内部模型服务接口契约（ASR 18091 / Bridge 18092，后端 → 模型服务）

> 状态：v0.1-M1（§2/§3）、v0.2-M2（§4）与 **v0.3-M3（§5，2026-12-28 由 Muse-captain 批准冻结，Muse-model 已确认字段）** 均已冻结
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

## 5. M3：实时流式内部接口（v0.3-M3，FROZEN 2026-12-28）

### 5.1 WS /v1/sessions/{worker_session_id}/stream

- **连接**：后端作为 WebSocket 客户端连接 `ws://{MODEL_BRIDGE_BASE_URL主机}/v1/sessions/{worker_session_id}/stream`（`https` 时为 `wss`；`trust_env=False`；连接超时 5s）。worker 会话必须已通过 `POST /v1/sessions` 创建（同一 `worker_session_id`）。
- **握手**：连接后后端立即发送首条文本帧 `{"type":"session.start","sample_rate":16000}`（必填）；bridge 准备就绪后回 `{"type":"session.ready","session_id":"<backend sessions.id>","worker_session_id":"<可选>"}`（`session_id` 固定返回创建会话时 `POST /v1/sessions` 传入的 backend `sessions.id`；后端不依赖该值以兼容返回 `worker_session_id` 的实现）。ready 超时默认 15s（`REALTIME_READY_TIMEOUT_SECONDS`，可在 `.env` 调整）。首条非 `session.start` 时 bridge 返回 `error{VALIDATION_ERROR}`。
- **帧格式**：与公开 `contracts/ws-protocol.md` 完全一致：
  - 二进制帧固定 12 字节大端头（Python `struct '>B3xQ'`）：偏移 0 `frame_type`，1..3 保留 0x00，4..11 `timestamp_ms`（uint64 大端，相对 `session.ready` 时刻的毫秒、单调递增），12.. 负载。
  - `0x01` 上行用户语音 PCM（16kHz 单声道 s16le，20ms = 320 采样 = 640 字节）；`0x02` 下行回复语音 PCM（同格式 640 字节/20ms）；`0x03` 下行 JPEG 视频帧（512×512，25fps 下每帧对应 640 个 16kHz 采样 = 40ms；画面含 `AI GENERATED` 可见水印）。
  - 后端对 `0x02`/`0x03` **原样转发**到浏览器（保留 12 字节头与 `timestamp_ms`），不重新编码；`0x01` 原样转发到 bridge。
- **回合边界（内部约定，不改变浏览器公开契约）**：公开协议没有显式 turn-end 文本消息；bridge 对上行 `0x01` PCM 做能量/静音检测（VAD，语音 RMS 阈值约 350 int16）：检测到用户语音后，连续静音 ≥700ms 视为本轮说话结束并开始生成回复（`reply.start`）。前端没有额外 turn-end 消息。可选的内部事件 `turn.end`（后端 → bridge，仅内部使用、不暴露给浏览器）可由后端在需要时强制触发本轮（当前后端不发送，依赖 VAD）；生成期间到达的 `0x01` 忽略。**并发与 QUEUE_BUSY**：单路 `max_concurrency=1`，op_lock 与 `turn-mp4` 共享；忙时 bridge 可在 `POST /v1/sessions` 返回 `503 {"code":"QUEUE_BUSY"}`，或在 WS 握手/流中发送 `{"type":"error","code":"QUEUE_BUSY","message":"..."}`；后端透传/映射 `QUEUE_BUSY` 错误码（握手阶段则 `error` 后关闭 1011）。
- **JSON 事件（与公开 `ws-protocol.md` 同名同字段）**：
  - bridge → 后端：`session.ready{session_id, worker_session_id?}`、`session.pong{client_time_ms}`（回显 ping 值）、`reply.start{reply_id}`、`reply.text_delta{reply_id,delta,is_final}`（只读字幕旁路）、`reply.interrupted{reply_id}`、`reply.done{reply_id,audio_duration_ms}`、`error{code,message}`。
  - 后端 → bridge：`session.start{sample_rate:16000}`、`session.interrupt{reason?:"user_barge_in"}`、`session.ping{client_time_ms}`（可选；后端对浏览器侧的 `session.ping` 已在本地回 `session.pong{client_time_ms}`，不依赖 bridge）、可选内部 `turn.end`。
  - 下发时序：触发即 `reply.start`；回复生成/流式输出后 `reply.text_delta` 分片（`is_final=true` 为最后一片）；`0x02`/`0x03` 共用回复音频主时钟 `timestamp_ms = base_ms + 已下行采样数/16`，按 40ms tick 交替下发（2×20ms PCM + 1 JPEG）；结束后 `reply.done{audio_duration_ms}`。
- **打断**：bridge 收到 `session.interrupt` 后立即发送 `reply.interrupted{reply_id}`，停止当前回复生成、清空未下发音频/JPEG 队列，并在 1 秒内停止后续 `0x02/0x03` 下发；此后不再发送该 `reply_id` 的帧与 `reply.done`。若当前无进行中回复，可忽略（无需回 `reply.interrupted`）。同一连接支持多轮：`reply.done` 后继续等待下一轮 `0x01` 语音。
- **关闭与释放**：浏览器断开时后端关闭该内部 WS，随后调用 HTTP `DELETE /v1/sessions/{worker_session_id}`（best-effort）；bridge 在 WS 断开时立即取消在途生成并释放该会话的音频队列、`op_lock`/生成锁与临时文件（不依赖 DELETE 到达；worker 会话元数据保留到 DELETE）。
- **错误**：内部 `error` 事件沿用 `{type:"error",code,message}`。未知 `worker_session_id` -> bridge 返回 `error{NOT_FOUND}` 后 close `4404`；首条非 `session.start` -> `error{VALIDATION_ERROR}`；未就绪 -> `error{MODEL_UNAVAILABLE}`。bridge 不可用/握手失败/ready 超时/中途异常断开时，后端向浏览器发送 `{"type":"error","code":"MODEL_UNAVAILABLE","message":"..."}` 后关闭（close code `1011`）；客户端可重新创建会话重试。

### 5.2 POST /v1/sessions/{worker_session_id}/interrupt（保留占位，不要求实现）

- M3 打断统一走 §5.1 WS `session.interrupt` 消息；HTTP interrupt 端点保留为可选，最终以 WS 为主。

## 6. 变更流程

- **v0.1-M1 已冻结（2026-12-27）**：§2 `/health/ready`（ASR）、§3 `/v1/verify-consent`。
- **v0.2-M2 已冻结（2026-12-28）**：§4 `GET /health/ready`（bridge）、`POST /v1/sessions`、`POST /v1/sessions/{worker_session_id}/turn-mp4`、`DELETE /v1/sessions/{worker_session_id}`。
- **v0.3-M3 已冻结（2026-12-28，Muse-captain 批准；Muse-model 已确认字段）**：§5 `WS /v1/sessions/{worker_session_id}/stream`（握手、帧格式、回合边界静音检测 700ms、reply.*/error 事件、打断、QUEUE_BUSY、关闭释放）；后端对浏览器侧强制校验：上行二进制仅 `0x01`、保留字节为 0、payload 非空偶数且 ≤64KiB（公共 `ws-protocol.md` 单帧上限；bridge 内部按 640B 分片）、`timestamp_ms` ≤24h，非法帧关闭 `4400`、超限关闭 `1009`；同一 session 同时仅允许一个活动 WS，已关闭会话不可重连（均 `error VALIDATION_ERROR` + close `4400`）；bridge 的 `error.message` 不原样转发，后端按 code 映射公开通用文案，细节仅写服务端日志。冻结后的 M3 字段变更须先经 herdr 获 Muse-captain 批准。
- 任何字段变更须同步后端 `backend/app/services/model_bridge.py` / `realtime_ws.py` 与 `backend/tests/`，并通知 Muse-model。
