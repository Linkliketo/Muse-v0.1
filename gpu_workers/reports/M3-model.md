# MUSE-M3-03 交付报告（Muse-model）

- 任务：M3 bridge 内部实时流 WS + 打断（`docs/tasks/M3-03-model.md`）
- 状态：**WS `GET/WS /v1/sessions/{worker_session_id}/stream` 已实现、同步 node-3 并重启 bridge；正常一轮 + 打断实测通过**
- 修改范围：仅 `gpu_workers/`
- 契约：`contracts/internal-model-api.md` §5 v0.3-M3（Muse-back 落盘 `4ccc15a`，captain 批准；本实现按该草案）
- Commit：`7110698`（WS 实现）+ `96052e5`（路径脱敏修正）+ `a2e4af7`（报告回填）
- 连接信息：不写入仓库；远端路径用 `$HOME` / `$DATA`（`$HOME/data` 为共享数据软链）。

## 1. 实现概要

- 端点：`WS /v1/sessions/{worker_session_id}/stream`，与 HTTP bridge 同进程、同端口 `127.0.0.1:18091`（node-3），不影响 `18090` omni。
- 握手：连接后 10s 内要求首条 JSON `{"type":"session.start","sample_rate":16000}`；非法/超时回 `error{VALIDATION_ERROR}` 并 close `4400`；未知会话回 `error{NOT_FOUND}` + close `4404`；引擎未就绪回 `error{MODEL_UNAVAILABLE}`。成功后立即回 `{"type":"session.ready","session_id":<backend sessions.id>,"worker_session_id":...}`（实测 < 30ms）。
- 二进制帧：完全对齐公开 `ws-protocol.md`，12 字节大端头 `struct '>B3xQ'`，`timestamp_ms` 相对 `session.ready` 单调递增：
  - `0x01` 上行 PCM（16k mono s16le，20ms=640B；支持任意分片，内部按 640B 分帧；单帧上限 64KiB）。
  - `0x02` 下行 PCM（16k mono s16le，20ms=640B，每 40ms tick 下 2 帧）。
  - `0x03` 下行 JPEG（512×512，每 40ms tick 1 帧，对应 640 采样点；PIL 编码 quality=85；帧已叠加 `AI GENERATED` 可见水印）。
- 回合边界（VAD）：对 `0x01` 计算 20ms 帧 RMS（int16 阈值 350）；检测到语音后连续静音 ≥700ms 结束本轮（带 300ms pre-roll）；生成期间到达的 `0x01` 忽略；支持可选内部 `turn.end` 强制触发本轮（不影响浏览器公开契约）；`session.ping` 回 `session.pong{client_time_ms}`。
- 事件时序：VAD 触发即回 `reply.start{reply_id}`；生成完成后 `reply.text_delta{reply_id,delta,is_final}` 按 16 字分片（仅只读旁路，不送入 ④）；随后 40ms tick 下发 `0x02 + 0x02 + 0x03`；结束 `reply.done{reply_id,audio_duration_ms}`。同一连接 `reply.done` 后可继续下一轮。
- 时间戳对齐：`ts_audio(i) = base_ms + i*40`，两个音频帧为 `ts` 与 `ts+20`，视频帧为 `ts+30`（保证全局严格递增：ts, ts+20, ts+30, 下一 tick ts+40…）；视频帧 i 对应采样点 `[i*640,(i+1)*640)`；`audio_duration_ms = frames*40`（与下发音频总采样数一致）。
- 打断：`session.interrupt` → 设置 `threading.Event`、立即回 `reply.interrupted{reply_id}`、此后不再发该 reply 的 `0x02/0x03` 与 `reply.done`（发送以 40ms tick 原子持锁，interrupt 事件不会插入 tick 中间）；omni 上下文尽量完成当前轮以保持共享上下文一致，若在 TTS/生成阶段打断则跳过后续 FlashHead 生成；`reply_interrupted` 实测 5.6ms。
- 并发：沿用全局 `op_lock`（单路）；忙时回 `error{QUEUE_BUSY}`；WS 断开时在 `finally` 中取消在途生成（3s 等待）、释放 `op_lock`、删除本次 WS 的临时目录（worker 会话保留，由后端 `DELETE /v1/sessions/{id}` 清理）。
- 复用：HTTP `turn-mp4` 与 WS 共用 `_generate_core`（omni prefill/decode/wait TTS → 16k 重采样 → FlashHead 流式分块 24 帧/块 → 水印 → 640 采样点/帧对齐）。

## 2. 部署与状态（node-3）

- 同步代码后重启 bridge（screen `muse-bridge`，python PID 11472，`$DATA/Muse/logs/bridge.pid`；omni 未改仍 PID 58197，GPU0 ~11.95GB）。
- `GET /health/ready` 200（`service_version=0.3.0`, `warmup_done=true`, `warmup_ms≈1002`, `omni_ready=true`, GPU1 6264/24259 MiB）。
- 本地 Windows 隧道 `127.0.0.1:18092 -> node-3 18091` 仍在线，本地 `http://127.0.0.1:18092/health/ready` = 200；bridge 日志可见后端已通过隧道成功调用 `POST /v1/sessions/.../turn-mp4` 200。
- 依赖补充：flashhead env 增加 `websockets==14.2`（uvicorn WS 运行时）；其余环境未变（torch 2.6.0+cu118、xfuser 0.4.3、av 14.2.0）。

## 3. 实测（`gpu_workers/tests/ws_smoke.py`，node-3 直连 127.0.0.1:18091）

脚本：`tests/ws_smoke.py`（httpx 建会话 + websockets 客户端；真实 16k SAPI 中文用户音频，流式发送 0x01 帧 + 800ms 静音触发 VAD），本轮实测 `rc=0`，JSON 摘要保存在 `$DATA/Muse/logs/ws_smoke_result.json`，首帧 JPEG 保存 `$DATA/Muse/outputs/ws-frame1.jpg`。

### 3.1 正常一轮（VAD 触发）

| 指标 | 实测值 |
| --- | --- |
| create session | 200，4.87s（worker 会话 `7a257d9dc9134640` 等） |
| session.ready | type=session.ready，session_id 正确；ping/pong 回显 12345 通过 |
| reply_id | `c5870f5eca154394` |
| 回复文本 | “你好，我是一个人工智能助手，可以帮你回答问题、提供信息和进行对话…你一定行的，加油！”（`is_final=true`） |
| reply.start -> 首个 0x02 | 首帧到达 `first_audio_ms=13110`（相对 session.ready；音频以突发方式发送，真实实时推流还需加上用户说话时长） |
| first_video_ms | 13115 ms；JPEG 解析 512×512、format=JPEG（已叠加 AI GENERATED 水印） |
| 0x02 帧数 / 0x03 帧数 | 576 / 288（恰为 2:1） |
| audio_duration_ms | 11520 ms（= 288 帧 × 40ms） |
| 时间戳单调递增 | true（0 个逆序；audio ts, ts+20; video ts+30; next ts+40） |
| 整轮总耗时 total_ms | 24777 ms（约 13s 生成 + 11.5s 实时节拍下发） |
| DELETE session | 200 |

### 3.2 打断测试（第二轮）

- 发送第二段用户音频 + 800ms 静音 → 收到 `reply.start{reply_id=0a6b188a975b42ef}`；在收到 4 个二进制帧（含 1 个 0x03）后发送 `{"type":"session.interrupt","reason":"user_barge_in"}`。
- 结果：收到 `reply.interrupted{reply_id=0a6b188a975b42ef}`（同一 reply_id）；
  - `interrupt_to_interrupted_ms = 5.6 ms`（远小于 1s 要求）；
  - `frames_after_interrupt = 0`（reply.interrupted 之后无该 reply 任何 0x02/0x03 帧）；
  - `done_after_interrupt = false`（未发 reply.done）；
  - 之后关闭 WS 正常，DELETE session 200。

## 4. 已知限制与说明

1. **首包延迟**：当前 WS 复用完整 `_generate_core`（omni 生成回复文本/TTS→FlashHead 全量帧生成）完成后再按 40ms tick 实时下发；本轮 11.52s 视频首帧延迟约 13.1s（生成时间≈回复时长，FlashHead 3090 上 24 帧/块约 1.0–1.1s，接近实时）。`reply.start` 在 VAD 触发后即时发送，但 `reply.text_delta`/0x02/0x03 需等生成完成。按任务要求“性能不够时先保证正确性并记录延迟”，先保证正确与可打断；下一优化方向：omni TTS wav 分块出现即开始 FlashHead 逐块生成/下发，把首包压到 2–4s。
2. 视频帧时间戳相对音频 tick 偏移 +30ms（用于保证跨流全局严格递增），视频帧间隔仍为严格 40ms，每帧对应 640 采样点；若后端/前端要求 video ts 严格等于 tick 起点可再对齐（需后端确认其“单调递增”口径）。
3. 打断时 omni C++ 内部若正在 decode 无法安全硬停，bridge 先立即回 `reply.interrupted` 并停止下发；生成线程最多在 omni 当前轮结束后退出（实测回复在 ~5s 内结束/打断确认 <6ms）；之后回复不再出现。
4. 外部 `turn.end` 已支持但后端/浏览器不使用（浏览器仍靠静音 700ms）。
5. 单路 WS/HTTP 共用 `op_lock`；第二路并发会在下一轮触发时收到 `QUEUE_BUSY`。

## 5. 后续待联调

- 通知 Muse-back 用其内部 WS 客户端按 §5 连接 `18092` 联调正常轮次 + 中断；若需调整 video timestamp 偏移（+30ms）或首包延迟优化优先级，由 captain/back 确认后在下一迭代处理。
- P2 建议（M2 遗留）继续排期：sha256 强校验、bridge 离线单测、to_thread 文件写、id 白名单、DELETE 清理缓存等。
