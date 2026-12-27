# Muse-v0.1 WebSocket 实时流式协议（/ws/v1/sessions/{session_id}）

> 状态：v0.1.0（已由 Muse-captain 批准冻结，2026-12-27）
> 依据：《Muse-v0.1 多 Agent 协作与接口契约规范》§5.2
> 机器可读 Schema：`contracts/ws-messages.schema.json`（文本帧），本文档同时定义二进制帧。
> 变更规则：冻结后任何修改须经 herdr 向 Muse-captain 申请批准，并同步 Muse-front 与 Muse-model。

## 1. 连接与鉴权

- 地址：`ws://127.0.0.1:8000/ws/v1/sessions/{session_id}?token=<access_token>`（生产为 `wss://`）。
- 鉴权统一采用**查询参数 `token`**（JWT access token，校验签名、过期时间与 `type=access`）。
- 会话必须已通过 `POST /api/v1/sessions` 创建，且当前用户是会话所有者；访客会话（如后续开放）按 `guest_session_id` 归属校验。
- 失败一律在握手后立即以 WebSocket close code 关闭（不向无权者泄露会话是否存在）：

| Close code | 含义 |
| --- | --- |
| `4401` | 缺少 token、token 无效或已过期 |
| `4403` | 已登录但不是会话所有者，或会话不存在（防 IDOR 枚举） |
| `4400` | 协议错误（首条消息不是 `session.start`、超时、JSON 非法、帧头非法） |
| `1000` | 正常关闭 |
| `1009` | 帧超过大小限制 |
| `1011` | 服务端内部错误 |

- 连接建立后，客户端须在 **10 秒内**发送首条文本帧 `session.start`；服务端完成会话校验/Worker 桥接后回复 `session.ready`，之后才允许发送 PCM 二进制帧。
- 后端只连接模型桥接服务（默认 `127.0.0.1:18091`），前端**绝不**直连 `18090/18091`。
- 关闭连接（正常关闭、断线、超时）时后端必须：透传取消在途轮次、关闭内部桥接会话、释放该会话的 GPU 槽位与内存状态；不得依赖前端再次发送取消消息。

## 2. 帧格式

### 2.1 文本帧（UTF-8 JSON）

必含 `"type"` 字段，消息结构以 `contracts/ws-messages.schema.json` 为准。单条文本帧上限 16 KiB。

### 2.2 二进制帧（12 字节大端头 + 负载）

```text
偏移 0      (1 byte)  frame_type: 0x01 上行用户语音 PCM | 0x02 下行回复语音 PCM | 0x03 下行 JPEG
偏移 1..3   (3 bytes) reserved，固定 0x00 0x00 0x00
偏移 4..11  (8 bytes) timestamp_ms: uint64 大端，相对会话开始（session.ready 时刻）的毫秒数
偏移 12..   (N bytes) payload
```

- Python 打包/解包：`struct.pack('>B3xQ', frame_type, timestamp_ms)` / `struct.unpack('>B3xQ', header)`。
- JS 读取：`frameType = view.getUint8(0)`，`timestampMs = Number(view.getBigUint64(4, false))`（注意 BigInt 转 Number 的范围）。
- 示例（`frame_type=0x02`, `timestamp_ms=1234567890`）：
  `02 00 00 00 00 00 00 00 49 96 02 D2` + payload。
- 负载约定：

| frame_type | 方向 | payload | 说明 |
| --- | --- | --- | --- |
| `0x01` | C → S | `pcm_s16le`，16kHz 单声道，20ms = 320 采样 = **640 字节** | 客户端上行用户语音；单帧负载上限 64 KiB，推荐恒为 640 字节 |
| `0x02` | S → C | `pcm_s16le`，16kHz 单声道，20ms = 640 字节 | 服务端下行回复语音；单帧负载上限 64 KiB |
| `0x03` | S → C | JPEG 字节，512×512 | 服务端下行视频帧；25fps 下每帧对应 640 个 16kHz 采样点（40ms）；单帧负载上限 2 MiB |

- `timestamp_ms` 语义：该帧相对会话开始的时间戳（毫秒），用于前端音视频对齐播放。服务端 `0x02` 与 `0x03` 使用同一音频主时钟（回复开始时刻 + 已下行音频采样数 / 16）。
- 前端以回复音频 `timestamp_ms` / 播放时钟为主时钟，把 `0x03` 帧绘制到 `<canvas>`；收到 `reply.interrupted` 或新的 `reply.start` 时清空未播音频 buffer 与待渲染帧队列。

## 3. JSON 控制/事件消息

### 3.1 客户端 → 服务端

| `type` | 必填字段 | 可选字段 | 说明 |
| --- | --- | --- | --- |
| `session.start` | `type`, `sample_rate` (const `16000`) | `persona_profile_id` (uuid，缺省沿用会话创建值) | 首条消息，初始化流式会话 |
| `session.interrupt` | `type` | `reason` (`"user_barge_in"`) | 用户点击打断或前端检测插话，要求停止当前回复 |
| `session.ping` | `type`, `client_time_ms` (int ≥ 0) | — | 心跳保活，服务端回 `session.pong`（回显同一个 `client_time_ms`） |

### 3.2 服务端 → 客户端

| `type` | 必填字段 | 可选字段 | 说明 |
| --- | --- | --- | --- |
| `session.ready` | `type`, `session_id` | — | 初始化完成，可开始推音频 |
| `session.pong` | `type` | `client_time_ms` (int ≥ 0) | 回应 `session.ping`：原样回显请求中的 `client_time_ms`（服务端不替换为自己的时钟；若请求缺失该字段则省略） |
| `reply.start` | `type`, `reply_id` | — | 新一轮数字人回复开始 |
| `reply.text_delta` | `type`, `reply_id`, `delta`, `is_final` | — | **只读旁路字幕**，不参与模型主链路；`is_final=true` 表示本轮文字结束 |
| `reply.interrupted` | `type`, `reply_id` | — | 确认已打断，停止当前音频与画面队列 |
| `reply.done` | `type`, `reply_id`, `audio_duration_ms` | — | 本轮回复完成 |
| `error` | `type`, `code`, `message` | — | 业务/模型错误，例如 `CONSENT_NOT_VERIFIED`、`QUEUE_BUSY`、`MODEL_UNAVAILABLE` |

### 3.3 时序

```text
Client                                   Server
  |-- session.start ----------------------->|
  |<-------------------------- session.ready |
  |== 0x01 PCM (20ms frames) ==============>|
  |<--------------------------- reply.start  |  (新回复)
  |<-------- reply.text_delta (只读字幕)     |
  |<----- 0x02 回复 PCM / 0x03 JPEG ---------|
  |-- session.interrupt ------------------->|
  |<------------------------ reply.interrupted | (停止该 reply_id 的后续帧)
  |<----------------------------- reply.done |
  |-- session.ping ------------------------>|
  |<---------------------------- session.pong |
```

- 打断：服务端收到 `session.interrupt` 后向模型桥接透传取消，停止该 `reply_id` 后续音频/视频帧，回 `reply.interrupted`（携带当前 `reply_id`）；若当前无进行中的回复，可不回或幂等忽略。前端收到后立即停止播放并清空队列。
- 只读字幕：`reply.text_delta` 仅用于前端可选展示与后端审计日志，绝不回传给模型作为输入。
- 同一连接内多个回复按 `reply_id` 区分；新 `reply.start` 之后旧 `reply_id` 不应再出现新帧。
- 模型侧异常：服务端发送 `error`（例如 `MODEL_UNAVAILABLE`），可继续等待下一轮或由客户端关闭；资源释放规则同 §1。

## 4. 错误码（WS `error.code`）

复用 REST 错误码枚举（`AUTH_*` / `CONSENT_*` / `MODEL_*` / `PASS_*` / `ENTITLEMENT_*` / `QUOTA_EXCEEDED` / `QUEUE_*` / `VALIDATION_ERROR` / `INTERNAL_ERROR`），映射见 `contracts/openapi.yaml` 的 `ErrorResponse.code`。

## 5. 兼容与测试要求

- 三方（Muse-back / Muse-front / Muse-model）联调前须用 `contracts/ws-messages.schema.json` 校验所有文本帧样例。
- 二进制头测试向量（Python）：

```python
import struct
struct.pack(">B3xQ", 0x02, 1234567890) == bytes.fromhex("0200000000000000499602d2")
```

- 任何对帧格式、`type` 枚举、字段名、close code 的改动都属于契约变更，须走 captain 审批并更新 `contracts/CHANGELOG.md`。
