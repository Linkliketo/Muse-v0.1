# MUSE-M3-01 真实 WS 端到端联调报告（backend ↔ Bridge WS v0.3.0）

- 任务：MUSE-M3-01（公开 `/ws/v1/sessions/{id}` 真实流式联调：正常轮次 + 打断 + 清理 + 配额）
- 负责人：Muse-back
- 联调时间：2026-12-28
- 结论：**PASS**（本地真实后端 uvicorn + 真实 MySQL/Redis + 真实 ASR 18091 + 真实 node-3 bridge 18092 全链路通过；后端代码无需再改）

## 1. 环境

- 本地 Windows 隧道：`MODEL_BRIDGE_BASE_URL=http://127.0.0.1:18092`（node-3 `session_bridge` v0.3.0，`/health/ready` 200：SoulX-FlashHead-Lite, GPU1, warmup_done=true, vram 6264/24259MB, omni_ready=true）；`MODEL_ASR_BASE_URL=http://127.0.0.1:18091`（faster-whisper small ready）。
- 真实基础设施：MySQL 5.7.44（SSH 隧道 13306）、Redis-Q/C（16380/16381）。临时真实后端 `uvicorn app.main:app --port 8011`（环境变量覆盖 `MODEL_BRIDGE_BASE_URL=18092`、`MODEL_ASR_BASE_URL=18091`，其余读根 `.env`），代码为最新 `56912f3`（含 M3 PR 复审修复）。
- 验收账号/底档（本地存储）：`m2-live-caf1d991@example.com`（role=user；密码不入库）；底档 `ebe0c79b-0178-43d5-b6db-253905054c90`（已通过真实 ASR 授权核验；512×512 肖像 + SAPI 参考录音位于本地 `UPLOAD_DIR`）。
- 测试音频：Windows SAPI 合成中文语音「你好，请简单介绍一下你自己。」→ 线性重采样为 16kHz 单声道 s16le，切成 205 帧 × 640B（20ms/帧），随后 45 帧静音（900ms，满足 bridge VAD：RMS350 + 静音 ≥700ms）。

## 2. 建会话与 WS 握手

- `POST /api/v1/sessions`（`model_version_id=muse-rivus`, `delivery_type=realtime_stream`）：**201**，耗时 **5.97s**；`session_id=f717bf18-355c-451f-bd05-7ee34e3a377b`、`worker_session_id=6ca6b59d5a7b4143`、`ws_path=/ws/v1/sessions/f717bf18-355c-451f-bd05-7ee34e3a377b`。
- 连接 `ws://127.0.0.1:8011/ws/v1/sessions/{id}?token=<access_token>`：
  - 发 `{"type":"session.start","sample_rate":16000}` -> **0.1s 内**收 `{"type":"session.ready","session_id":"f717bf18-..."}`。
  - `session.ping{client_time_ms:2026}` -> 本地 `session.pong{client_time_ms:2026}`（未透传 bridge）。

## 3. 正常一轮（Turn 1）

| 指标 | 实测值 |
| --- | --- |
| `reply.start`（相对发送完上行语音后的延迟） | **0.11s**（bridge 即时触发） |
| 首帧音频 `0x02` 延迟 | **9.78s**（当前 bridge 正确性优先版本：整轮生成后按 40ms tick 实时下发） |
| `reply.done` 总耗时（相对发送完上行） | **18.56s** |
| `reply.text_delta` | 3 片，最后一片 `is_final=true`（只读字幕，仅转发） |
| `reply.done` | `{"reply_id":"7eccf49d53744feb","audio_duration_ms":8640}` |
| `0x02` 音频帧 | **432 帧**（8640ms / 20ms），全部 payload=640 字节，异常 0 |
| `0x03` 视频帧 | **216 帧**（8640ms / 40ms），全部 `FF D8 FF` JPEG 头，异常 0 |
| `timestamp_ms` | 严格递增；首帧音频 `[9799, 9819, 9839]`，首帧视频 `[9829, 9869, 9909]`（桥按 40ms tick：`0x02(ts, ts+20)` + `0x03(ts+30)`；后端原样转发未改写，时间戳单调无偏移错误） |
| 媒体/字幕 | 未出现 `error` 事件 |

- 配额结算：`GET /api/v1/account/summary` 由 `{turns_used:2, video_seconds_used:47}` 变为 `{turns_used:3, video_seconds_used:56}`（+1 轮、+ceil(8640/1000)=9 秒），与 `reply.done.audio_duration_ms` 完全一致；`reply.done` 仅结算一次。

**关于 video `timestamp_ms` +30ms**：这是 bridge 为保证全局帧时间戳严格递增，在同一 40ms tick 内下发 `0x02(ts)`、`0x02(ts+20)`、`0x03(ts+30)` 的设计；后端原样透传，无偏移 bug。前端应按每帧自带 `timestamp_ms` 与回复音频主时钟对齐渲染（该视频帧落在 tick 起始后 30ms，即同一 40ms 帧周期内），不要按“每收到 2 个音频帧就立即画视频”假设固定 20ms 间隔。

## 4. 打断（Turn 2）

- 复用同一 WS/worker 会话，再次发送同一段中文语音 + 900ms 静音：
  - `reply.start` 于发送完上行后 **0.11s** 到达（`reply_id=869e1010d46f4978`）；
  - 收到首帧 `0x02/0x03` 后客户端发送 `{"type":"session.interrupt","reason":"user_barge_in"}`；
  - 收到 `{"type":"reply.interrupted","reply_id":"869e1010d46f4978"}` 延迟 **66.5ms**（< 1s）；
  - `reply.interrupted` 之后到达的 `0x02/0x03` 帧数 = **0**，`reply.done` 到达 = **false**；
  - `account/summary` 保持 `{turns_used:3, video_seconds_used:56}` 不变（中断不扣配额）。
- 结论：后端 interrupt 透传、bridge 原子 tick 停发、后端终态标记与不结算行为符合契约。

## 5. 关闭、清理与保护

- 客户端正常关闭 WS 后：
  - 数据库 `sessions.f717...`：`status=closed`、`closed_at=2026-12-28 14:36:24.343693`；
  - 后端已调用 bridge `DELETE /v1/sessions/{worker_session_id}`（best-effort，2s 超时保护）；
  - 使用同一 `session_id` 重连：立即收到 `{"type":"error","code":"VALIDATION_ERROR","message":"session is closed"}` 并 close `4400`（已关闭会话保护生效）。
- 同一会话并发第二个 WS 的保护由单测 `test_realtime_ws_rejects_duplicate_active_stream_and_closed_session` 覆盖（error `VALIDATION_ERROR` + close `4400`）。

## 6. 公网 `wss://sentiluna.linkling.cn` 核查与遗留

- 公网 `https://sentiluna.linkling.cn/api/v1/health` = 200 ok；公网 WS 鉴权校验正常（非法 token `wss://sentiluna.linkling.cn/ws/v1/sessions/{id}?token=bad` -> close `4401`）。
- 联调时阿里云 `127.0.0.1:18092/health/ready` 一度返回 000/超时（服务器侧到 node-3 隧道波动），导致公网 `POST /api/v1/sessions` 90s 后 `503 MODEL_UNAVAILABLE`；本地真实 18092 隧道正常，故完整真实链路在本地真实后端完成并通过。待服务器 18092 隧道稳定 + captain 部署最新 `56912f3` 后，可直接用公网 `wss://sentiluna.linkling.cn/ws/v1/sessions/{id}?token=` 复跑同一流程（脚本步骤见本报告 §2–§4）。
- 生产环境验收账号/底档：`front-demo@example.com`（密码经 herdr 告知）+ 线上底档 `4584df7d-c63d-4e77-a361-878995a9a814`（文件在服务器存储）。

## 7. 结论与建议

- 后端 `/ws/v1/sessions/{id}` 与 bridge v0.3.0 真实联调通过：握手、ping/pong、`reply.*`、`0x02/0x03` 原样转发、严格递增时间戳、JPEG 完整性、打断 ≤1s 且零后续帧/零 done、不扣配额、关闭清理与 closed 保护、配额结算均符合契约。
- 首包延迟约 9.8s 为 bridge 当前“整轮生成后 40ms 实时下发”策略；属模型侧优化项（流式生成/首句优先），后端转发链路无额外缓冲（`reply.start` 0.11s，首帧到达即转发）。
- 前端实现提示：以每帧 `timestamp_ms` 为音画同步依据（见 §3 +30ms 说明）；`session.interrupt` 后立即清本地队列并等待 `reply.interrupted`；`session.ping` 本地 pong 不依赖 bridge。
