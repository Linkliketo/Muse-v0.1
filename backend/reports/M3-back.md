# MUSE-M3-01 Muse-back 交付报告（实时流式 voice_direct WS + bridge 内部流转发 + 打断/清理）

- 任务：MUSE-M3-01（公开 WS 端点 `/ws/v1/sessions/{session_id}`、内部 bridge WS 转发、打断、关闭清理、配额结算）
- 负责人：Muse-back
- 完成时间：2026-12-28
- 状态：[DONE] 契约 v0.3-M3 冻结、实现与 stub 测试完成；真实浏览器↔bridge 流式联调待 Muse-model 的 node-3 WS 端点上线（其按冻结契约并行实现中）

## 1. 内部契约 v0.3-M3（contracts/internal-model-api.md §5）

- 草案 `fecaecf` -> 与 Muse-model 提议对齐 `4ccc15a` -> 预审 `reviews/M3-01-contract-preview.md` APPROVE -> captain 批准冻结 `53e9a7f`（`contracts/CHANGELOG.md` 记录 `internal-model-api v0.3-M3` FROZEN）。
- 冻结要点：`WS /v1/sessions/{worker_session_id}/stream`；握手 `session.start{sample_rate:16000}` -> `session.ready{session_id(backend sessions.id), worker_session_id?}`（ready 超时 15s）；12 字节大端头 `>B3xQ`（`0x01` 上行 PCM / `0x02` 下行 PCM 16k mono s16le 20ms=640B / `0x03` JPEG 512×512@25fps 含 AI 水印）；`timestamp_ms` 相对 `session.ready` 单调递增；回合边界 bridge VAD（RMS ~350，检测到说话后静音 ≥700ms），生成中忽略 `0x01`；事件 `session.ready/pong/reply.start/reply.text_delta/reply.interrupted/reply.done/error`；打断立即 `reply.interrupted` 且 1s 内停发、清队列、不发 `reply.done`；`QUEUE_BUSY` 与 `turn-mp4` 共享单路 `op_lock`（握手前 HTTP 503 或 WS error 均可）；WS 关闭取消在途生成并释放 `op_lock`/临时文件（会话保留到 DELETE）。
- 浏览器公开契约 `contracts/ws-protocol.md` / `ws-messages.schema.json` 未变（v0.1.0）。

## 2. 后端实现

### 2.1 ModelBridge WS 客户端（`backend/app/services/model_bridge.py`）

- 新增 `open_stream(worker_session_id)`：使用 `websockets.asyncio.client.connect` 连接 `ws(s)://{MODEL_BRIDGE_BASE_URL}/v1/sessions/{worker_session_id}/stream`（`trust_env=False`，连接超时 5s，close 超时 2s，`max_size=4MiB`，`ping_interval=None`）；连接失败统一 `AppError 503 MODEL_UNAVAILABLE`。
- `BridgeStream` 抽象（`send_text/send_bytes/recv/close`）+ `WebsocketBridgeStream` 实现（`ConnectionClosed` 统一转 `BridgeStreamClosed`）。
- `_check_status` 解析 bridge 错误体：HTTP 503 且 `code=QUEUE_BUSY` -> `503 QUEUE_BUSY`，其余非 2xx -> `503 MODEL_UNAVAILABLE`（保持 M2 行为）。

### 2.2 公开 WS 处理器（`backend/app/api/v1/realtime_ws.py`，挂载 `GET /ws/v1/sessions/{session_id}`）

- **鉴权/归属**：`accept` 后校验 `?token` access JWT（缺失/无效/过期 close `4401`）；会话不存在或非当前用户 close `4403`；会话 `delivery_type != realtime_stream` -> `error MODEL_UNSUPPORTED_MODE` + close `4400`。
- **首条消息**：等 `session.start` 10s（`REALTIME_START_TIMEOUT_SECONDS`）；超时 close `4400`；非 JSON/非 `session.start`/`sample_rate!=16000`/`persona_profile_id` 与会话不一致 -> `error VALIDATION_ERROR` + close `4400`；文本帧 >16KiB -> close `1009`。
- **worker 会话**：复用会话创建时的 `worker_session_id`；历史会话缺失时按角色底档文件懒创建（复用 M2 `POST /v1/sessions`）并写回 session；失败 `error MODEL_UNAVAILABLE` + close `1011`。
- **bridge 握手**：内部发送 `session.start`，等待 `session.ready`（`REALTIME_READY_TIMEOUT_SECONDS` 默认 15s）；bridge 握手 `error` 映射后转发并 close `1011`（`QUEUE_BUSY` 原样保留）；超时/异常断开同理；成功后向浏览器发公开 `session.ready{session_id}`。
- **双向转发**：
  - 客户端二进制校验：长度≥12、保留字节必须 `0x00`、仅允许 `frame_type=0x01`、payload 非空偶数且 ≤640 字节、`timestamp_ms ≤24h`；非法帧 `error VALIDATION_ERROR` + close `4400`，超限 close `1009`；合法 `0x01` 原样转发 bridge。
  - bridge 二进制：仅 `0x02`/`0x03` 原样转发浏览器（含 12 字节头与 `timestamp_ms`）。
  - bridge JSON：`reply.start`、`reply.text_delta`（只转发 `type/reply_id/delta/is_final`，丢弃内部附加字段，不记录字幕内容）、`reply.interrupted`、`reply.done` 过滤为公开字段后转发；`error` 映射到公开错误码（`NOT_FOUND`/未知 -> `MODEL_UNAVAILABLE`，`QUEUE_BUSY`/`VALIDATION_ERROR`/`INTERNAL_ERROR` 保留）；`session.ready/session.pong` 不重复转发。
  - 客户端文本：`session.ping{client_time_ms}` 本地回 `session.pong{client_time_ms}`（不透传）；`session.interrupt` 透传 bridge，并将当前 `reply_id` 标记为 interrupted；重复 `session.start`/未知类型/非法 reason -> `error VALIDATION_ERROR` + close `4400`。
- **打断与终态竞态**：本地 `interrupted` 集合记录客户端打断的当前 `reply_id`，也记录 bridge 主动 `reply.interrupted`；同一 `reply_id` 若 `reply.done` 先到则结算一次并在 `settled` 去重，迟到的 `reply.interrupted` 不再扣；若中断先到，迟到的 `reply.done` 仍转发但不结算（网络语义由 bridge 保证不发，双保险）。
- **配额结算**：仅非中断 `reply.done` 结算 1 轮 + `ceil(audio_duration_ms/1000)` 秒；`turn_service.increment_usage` 增加先 `SELECT users ... FOR UPDATE` 用户行串行化，避免并发首次插入 `quota_usage_daily` 唯一键冲突/超扣（turn-mp4 共用）。
- **清理**：`finally` 中 2s 超时关闭 bridge stream、2s 超时 best-effort `bridge.close_session`（HTTP DELETE），3s 超时更新 `sessions.status=closed`/`closed_at`/`updated_at`，最后关闭浏览器连接（默认 1000；协议/模型异常对应 4400/1009/1011）；清理步骤超时/异常不会阻塞或向上抛。
- **配置**：新增 `REALTIME_START_TIMEOUT_SECONDS=10`、`REALTIME_READY_TIMEOUT_SECONDS=15`；`requirements.txt` 显式声明 `websockets==17.4`（已随 `uvicorn[standard]` 安装）。

## 3. 测试

```text
$ cd backend && .venv/Scripts/python.exe -m pytest -o addopts="" -q
153 passed in 139.61s
```

M3 新增（`tests/test_realtime_ws.py` 6 个处理器级集成测试 + `tests/test_model_bridge.py` 扩展）：
- 完整一轮：`session.start -> session.ready`、本地 ping/pong（不转发 bridge）、`0x01` 原样上行、bridge `reply.start/text_delta(过滤内部字段)/0x02/0x03(原样)/reply.done` 转发、usage 结算 `(1 turn, 2s)`、重复 `reply.done` 不重复扣、interrupt 透传+`reply.interrupted` 转发+迟到 done 不扣、bridge error 映射（`NOT_FOUND -> MODEL_UNAVAILABLE` 且不泄露内部地址）、客户端断开 -> stream closed + DELETE 调用 + session `closed`/`closed_at`。
- 鉴权 close code：缺 token 4401、非法 token 4401、非所有者 4403、不存在会话 4403、turn_mp4 会话 `MODEL_UNSUPPORTED_MODE`+4400。
- 首条消息协议错误：超时 4400、非法 JSON、非 `session.start`、`sample_rate!=16000`、`persona_profile_id` 不一致、首条为二进制 -> `VALIDATION_ERROR`+4400；且不打开 bridge stream。
- bridge 失败：open_stream 失败 `MODEL_UNAVAILABLE`+1011 且清理；ready 超时 `MODEL_UNAVAILABLE`+1011 且 stream closed；握手 `QUEUE_BUSY` 透传+1011；ready 后桥异常断开 `MODEL_UNAVAILABLE`+1011+DELETE 清理。
- 帧校验：短头/保留字节非零/上行 type=0x02/奇数 payload/timestamp 超 24h -> `VALIDATION_ERROR`+4400；payload 642B -> 1009 且未转发；文本 >16KiB -> 1009。
- 旧会话缺 `worker_session_id` 时懒创建并写回；`ModelBridgeClient` 503 `QUEUE_BUSY` 保留、`ws/wss` 基址派生、`trust_env=False`。
- 既有 M0–M6 全部 153 tests 通过。

## 4. 真实传输冒烟

- 本地 8000 已用最新代码重启，`GET /api/v1/health` -> ok。
- 用 `websockets` 客户端真实连接 `ws://127.0.0.1:8000/ws/v1/sessions/{id}`：缺 token -> close `4401`；非法 token -> `4401`；有效 token + 不存在/非本人会话 -> `4403`（真实 FastAPI/uvicorn WebSocket 传输与 close code 生效）。
- 真实浏览器↔bridge 流式回合（0x01/0x02/0x03 + VAD）需等 Muse-model 的 node-3 bridge §5 WS 端点上线后联调；后端侧 stub 流已覆盖协议/打断/竞态/清理/配额。上线后建议验证：创建 `realtime_stream` 会话 -> `wss://sentiluna.linkling.cn/ws/v1/sessions/{id}?token=...` 握手 -> `session.start` -> `session.ready` -> 推 640B PCM -> 收 `reply.start`/`0x02`/`0x03`/`reply.done`；打断 -> `session.interrupt` -> `reply.interrupted` 1s 内停发。

## 5. 部署与联调

- 无数据库迁移（仍 `20261227_0004`）；服务器同步 `backend/`、安装依赖（`websockets==17.4` 已在 requirements）、重启 18100。
- 线上 Nginx 已对 `/ws/` 代理到 `127.0.0.1:18100`（见 `docs/decisions/M4-deploy-domain.md`）；需确认代理配置支持 WebSocket upgrade（`proxy_http_version 1.1`、`Upgrade`/`Connection` 头）——若未配置请 captain 在 nginx 侧补齐。
- 前端：`POST /api/v1/sessions`（`delivery_type=realtime_stream`，可选 `model_version_id`）返回 `ws_path=/ws/v1/sessions/{id}`；连接时拼 `?token=<access_token>`；先发 `session.start{sample_rate:16000}` 等 `session.ready`；20ms=640B PCM 上行；处理 `session.pong`；`session.interrupt{reason:'user_barge_in'}`；`error` 本地化；连接关闭释放麦克风/AudioContext；`reply.text_delta` 仅可读字幕。
- 报告与实现仅改 `backend/`、`contracts/`；未提交密钥/上传文件/真实凭据。
