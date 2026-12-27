# 内部模型服务接口契约（127.0.0.1:18091，后端 → 模型服务）

> 状态：v0.1-M1（§2 `GET /health/ready`、§3 `POST /v1/verify-consent` 已由 Muse-captain 批准冻结，2026-12-27，Muse-model 已确认并实现对齐；§4 M2/M3 占位仍需后续审批）
> 范围：仅后端（`MODEL_BRIDGE_BASE_URL`，默认 `http://127.0.0.1:18091`）调用；前端绝不直连。
> 说明：本文件是内部网络契约，不改变已冻结的 `contracts/openapi.yaml` / `ws-protocol.md` / `ws-messages.schema.json`（面向浏览器的公开契约）。

## 1. 通用约定

- 监听：`127.0.0.1:18091`（本机回环；M2 GPU 主机可改为内网/隧道地址，通过根 `.env` 的 `MODEL_BRIDGE_BASE_URL` 配置）。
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

## 4. M2/M3 占位接口（本轮不实现，高算力服务恢复后细化）

### 4.1 POST /v1/sessions（占位）

- 用途：创建 worker 会话，绑定 `persona_profile_id`／肖像与参考录音，预编码肖像潜变量与 ⑤ 音色系统提示。
- 提议请求（待 M2 最终确认）：`multipart/form-data` 或 JSON + 文件引用，字段 `session_id`（后端会话 UUID，用于幂等）、`persona_profile_id`、`interaction_mode`（仅 `voice_direct`）、`locale`、肖像与参考录音文件（或受控下载 URL）。
- 提议响应：`{"worker_session_id": "...", "status": "ready"}`；重复 `session_id` 幂等返回同一 worker 会话。

### 4.2 WS /v1/sessions/{worker_session_id}/stream（占位）

- 用途：后端 ↔ 模型桥接内部实时流；帧格式与 JSON 事件对齐冻结的 `contracts/ws-protocol.md`（12 字节大端头 `struct '>B3xQ'`，`0x01/0x02/0x03`，`session.start/ready/interrupt/ping/pong/reply.* /error`），由后端负责对浏览器侧的鉴权、只读字幕转发、打断透传与关闭释放。
- 打断：内部流接收 `session.interrupt` 或等价内部消息，停止当前回复并回 `reply.interrupted`。

### 4.3 POST /v1/sessions/{worker_session_id}/interrupt（占位）

- 备选非 WS 打断通道（若内部流不承载打断）；字段：`reason`（可选 `user_barge_in`）。最终以 M3 对齐结果为准。

## 5. 变更流程

- **v0.1-M1 已冻结（2026-12-27，Muse-captain 批准）**：§2 `/health/ready` 与 §3 `/v1/verify-consent` 字段与错误码以本文档为准；§4 M2/M3 占位仍需后续与 Muse-model 对齐并经 Muse-captain 批准。
- 冻结后的 M1 范围任何字段变更须先经 herdr 获 Muse-captain 批准。
- 任何字段变更须同步后端 `backend/app/services/consent_asr.py` 与 `backend/tests/`，并通知 Muse-model。
