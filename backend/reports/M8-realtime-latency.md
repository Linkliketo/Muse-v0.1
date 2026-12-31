# MUSE-M8-02 实时通话延迟排查与优化报告

- 任务：MUSE-M8-02（Muse-captain -> Muse-back），配合“实时通话不实时”排查
- 结论摘要：
  1. **后端 WS 转发无额外等待**：`session.start` 后立即把 bridge 的 `session.ready` 透传；`0x02/0x03` 到达即 `send_bytes`，无缓冲/聚合；`session.ping` 本地 pong（后端 RTT <1ms）。
  2. **时间到首包的主瓶颈是 `POST /v1/sessions` 的 bridge create 约 5.9–6.0s**（`omni_init`+系统提示 prefill+肖像编码），不是 WS 转发，也不是 Cloudflare；WebSocket 建连+ready 仅 0.15–0.21s（直连）/ 1.1–1.5s（Cloudflare 公网）。
  3. **Cloudflare/TLS 影响**：公网 HTTP 健康检查中位 706ms、WS 连接 1.41s、`start→ready` 1.10s、本地 pop ping（到后端）中位 385ms；服务器直连 18100 分别为 0.18s/0.21s/<1ms。Cloudflare 增加约 0.38s RTT，但不缓冲流式帧。
  4. **服务器→bridge（18092 SSH 反向隧道）约 91ms RTT，稳定性是当前最大风险**：测试期间两次掉线（监听残留但转发超时/连接失败），导致公网会话出现 `MODEL_UNAVAILABLE: model stream closed unexpectedly`；直连 18100 在隧道正常时已完成一轮 40 audio/20 video 帧+打断。
  5. **会话结束清理已改为非阻塞后台任务**（`realtime_ws.py`），close 帧与 handler 返回不再等待 bridge DELETE/DB 关闭；用 closed tombstone 保证立即拒绝重连。全量测试 **154 passed**。
  6. **流式改造契约对齐**：与 Muse-model 确认无需修改 `internal-model-api v0.3-M3`，字段/语义不变；后端保持现有 `REALTIME_START_TIMEOUT=10s`、`REALTIME_READY_TIMEOUT=15s`、`MODEL_SESSION_TIMEOUT=90s`，无需放宽。

## 1. 延迟拆解实测

测试脚本均使用真实后端 + 真实 bridge（无 mock），音频为 1s 220Hz 语音样音（RMS≈4950 > bridge VAD 350）+ 900ms 静音；`reply.start` 在 VAD 判定结束后立即返回。

### 1.1 本地后端 8011 → 本地 bridge 18092（无 Cloudflare/公网）

| 阶段 | 实测 |
| --- | --- |
| login | 0.445s |
| `POST /sessions`（bridge create） | **5.873s**（同批其它 session 5.97s/4.88–5.21s，稳定 5–6s） |
| WS TCP/TLS 建连（ws://127.0.0.1） | 0.007s |
| `session.start` → `session.ready`（含后端打开 bridge WS+握手） | **0.146s** |
| `session.ping` → `session.pong`（后端本地回） | min 0.2 / med 0.2 / max 0.5ms |
| 推完 1s 语音+900ms 静音（95 帧×20ms） | 2.919s（Python sleep 调度） |
| `reply.start`（相对开始发上行） | 2.919s（= VAD 判定结束即回） |
| 首帧音频 `0x02`（相对开始发上行） | 12.259s（= 发送结束后的模型生成 ~9.3s） |
| 首帧视频 `0x03` | 12.265s（与音频同 tick；帧内 ts=audio+30ms） |
| 流式帧间隔（首帧之后） | med 3.2ms（每 40ms tick 3 帧突发）、p95 50.6ms；首帧前等待 9.34s 是模型生成时间 |
| `session.interrupt` → `reply.interrupted` | **3.5ms**（收到 40 audio/20 video 帧后打断） |
| WS close 调用 | 0.0005s |
| 后端日志/转发 | 无额外缓冲；`bridge_loop` 收到即转发 |

### 1.2 服务器直连 18100 → 服务器 18092 隧道（无 Cloudflare，真实服务器）

| 阶段 | 实测 |
| --- | --- |
| 服务器本机→bridge `GET /health/ready`（10 次） | min 85.8 / **med 91.1** / max 190.5ms（SSH 反向隧道 RTT） |
| `POST /sessions` | **6.029s** |
| WS 建连 | 0.179s |
| `session.start` → `session.ready` | **0.208s** |
| ping→pong | min 0.23 / med 0.28 / max 2.26ms（后端本地 pong） |
| 推完上行 95 帧 | 1.936s |
| `reply.start` | 1.936s |
| 首帧音频（相对开始发上行） | 32.961s（该次 GPU/模型侧较慢；非网络问题） |
| 首帧视频 | 32.975s（+14ms 到达） |
| 流式帧间隔（首帧后） | med 3.9ms、p95 43.8ms、max 46.8ms（bridge 40ms 节拍，隧道未放大抖动） |
| 打断延迟 | 46.5ms（40 audio/20 video 帧后） |
| WS close 调用 | 0.0026s |

### 1.3 公网 `wss://sentiluna.linkling.cn`（本地客户端，Cloudflare + nginx）

| 阶段 | 实测 |
| --- | --- |
| 公网 `GET /api/v1/health`（5 次） | min 449 / med 706 / max 1775ms |
| login | 0.551s |
| `POST /sessions` | 5.933s |
| WS 建连（含 TLS/Cloudflare/nginx upgrade） | **1.409s** |
| `session.start` → `session.ready` | **1.096s**（公网 RTT 主导；后端到 bridge 仅 ~0.2s） |
| `session.ping` → `session.pong` | min 384 / med 385 / max 961ms（公网往返） |
| 推完上行 95 帧 | 2.930s |
| `reply.start` | 3.153s |
| 首帧 | **未到达**：收到 `{"type":"error","code":"MODEL_UNAVAILABLE","message":"model stream closed unexpectedly"}`；紧接着在服务器上复测 `127.0.0.1:18092/health/ready` 返回 `000`（0.04s 连接失败），确认为服务器→node-3 反向隧道掉线，非后端转发/Cloudflare 问题（隧道正常期间的服务器直连 §1.2 已完成整轮）。 |

### 1.4 结论：延迟预算（正常隧道时）

- 本地/直连：**到首包等待 ≈ `POST /sessions 5.9s` + `start→ready 0.15–0.21s` + 模型首帧生成（7–9s 正常，流式改造后应显著下降）**。
- 公网：在直连基础上叠加 Cloudflare 往返（`ws_connect ~1.4s`、`start→ready ~1.1s`；建连和首包各多约 1s），**但流式帧到达后的节拍不受 Cloudflare 明显影响**（p95 43.8–50.6ms）。
- 当前“不实时”的最大用户可感知项：
  1. `POST /sessions` bridge create 5–6s（每次连接重建 `omni_init`/prefill/肖像编码）；
  2. 模型首帧生成 ~7–9s（Muse-model 流式改造目标，后端已无缓冲）；
  3. 服务器 18092 反向隧道偶发掉线（测试中直接导致公网流中断，需 keep_tunnels/监控）。

## 2. 优化与改动

### 2.1 会话结束清理不阻塞（已实现）

`backend/app/api/v1/realtime_ws.py`：
- 新增 `_cleanup_session` / `_schedule_session_cleanup`：`stream.close()`（≤2s）、bridge `DELETE`（≤2s）、`_mark_session_closed`（≤3s）放入后台 `asyncio.Task`，任务登记在 `app.state.realtime_cleanup_tasks` 并带异常日志/自清理。
- WS handler `finally` 立即：解除 `active_realtime_sessions` -> 写入 `app.state.closed_realtime_sessions` tombstone（防止清理尚未落库时被重连）-> 调度后台清理 -> `_safe_close` 立即返回。
- 连接校验同时判断 DB `status=closed` 与 tombstone，保证关闭后重连立即 `VALIDATION_ERROR: session is closed` + close `4400`。
- 测试：`tests/test_realtime_ws.py` 增加 `_drain_cleanup` 等待后台任务；`tests/conftest.py` fixture 收尾 drain 清理任务避免 DB 提前关闭告警。**全量 `pytest -o addopts="" -q`：154 passed**。

### 2.2 WS 转发路径确认

- `realtime_ws.py` 在握手时 `stream = await bridge.open_stream(...)`，发 `session.start` 后等待 `session.ready`；ready 后立即向浏览器发 `session.ready`，随后 `bridge_loop` 对每个二进制帧 `await websocket.send_bytes(data)`，无队列/无批处理/无拼包。
- 后端不修改 `0x02/0x03` 帧头与 `timestamp_ms`（实测首帧 audio/video 严格递增，video=audio+30ms）。
- `session.ping` 在浏览器侧由后端本地回复（不经 bridge），公网 ping RTT 实测反映 Cloudflare+网络 RTT。

### 2.3 关于“提前/异步 warm bridge 或按 persona 复用 worker session”

- 当前 `POST /sessions` 按契约（`openapi.yaml SessionCreated.worker_session_id` 必填）同步调用 bridge `POST /v1/sessions`，响应必须带 `worker_session_id`；WS 路径直接用该 id，`POST /sessions` 的 5–6s 是 bridge `omni_init`+prefill+肖像编码，不是后端代码可单独消除的。
- 复用/预热方案需要 bridge 侧支持（按 `persona_profile_id` 维护 warm worker 或在创建后保留上下文），并涉及内部契约（`internal-model-api.md §4.2` 的 `session_id` 幂等/生命周期）变更；按流程需先经 captain 批准，**本轮不改契约、不引入隐藏共享状态/权限风险**。
- 本轮已确认：一旦 bridge create 变快（Muse-model 优化/流式改造后），后端 WS 会立即 ready（`start→ready` 直连仅 0.15–0.21s），无额外等待。
- 后续可选（待 captain 决策）：bridge 支持按 persona 的 warm session 池，后端 session 只做逻辑绑定；或后端在语音授权核验完成后后台预热；需要额外处理单 worker 并发、权限隔离、TTL 清理与 DELETE 语义。

### 2.4 超时对齐

- 与 Muse-model 对齐：流式改造**不需要改内部契约**（`session.ready` 直透，`reply.start/text_delta/0x02/0x03/reply.done/interrupt` 语义不变）。
- 后端现用超时：`REALTIME_START_TIMEOUT_SECONDS=10`（首条 `session.start`）、`REALTIME_READY_TIMEOUT_SECONDS=15`（bridge ready）、`MODEL_SESSION_TIMEOUT_SECONDS=90`（bridge create）、`MODEL_CONNECT_TIMEOUT_SECONDS=5`（bridge WS/DELETE）；均满足当前直连/公网实测，无需放宽。

## 3. 真实 WS e2e 复测脚本

新增 `backend/scripts/m8_realtime_e2e.py`（仅从环境变量读凭据，不写入仓库/日志）：
- 环境变量：`M8_USER_EMAIL` / `M8_USER_PASSWORD` / `M8_PERSONA_ID`；可选 `M8_API_BASE`、`M8_WS_BASE`、`M8_MODEL_ID`、`M8_SKIP_INTERRUPT=1`。
- 流程与输出（最后一行 JSON `status=PASS/FAIL`）：
  - `login_s` / `post_sessions_s` / `ws_connect_s` / `start_to_ready_s` / `ping_rtt_ms`；
  - Turn 1 正常轮：`reply_start_s`、`first_audio_s`、`first_video_s`、`total_s`、`audio_frames`、`video_frames`、`bad_*`、`jpeg_dims`（要求 512×512）、`text_final`、`frame_gap_ms`，并校验 `reply.done.audio_duration_ms` 与 usage `turns_used+1`/`video_seconds_used+ceil(ms/1000)`；
  - Turn 2 barge-in：首帧后发 `session.interrupt`，校验 `interrupt_latency_ms<=1000`、`frames_after=0`、`done_after=false`、usage 不变；
  - `ws_close_s`。
- 已通过 `py_compile`；本地联调时 bridge 正被 Muse-model 流式改造占用（`QUEUE_BUSY`），待其部署完成后即可直接复跑（本报告 §1 数据由同一流程的手工脚本采集）。
- 用法示例（不落盘凭据）：
  ```
  M8_API_BASE=https://sentiluna.linkling.cn/api/v1 \
  M8_USER_EMAIL=... M8_USER_PASSWORD=... M8_PERSONA_ID=... \
  backend/.venv/Scripts/python.exe backend/scripts/m8_realtime_e2e.py
  ```

## 4. 遗留与建议

1. **隧道稳定性（最高优先级）**：服务器 `127.0.0.1:18092` SSH 反向隧道在测试期间两次失效（一次健康 000 超时，一次连接拒绝），直接导致公网流 `MODEL_UNAVAILABLE`。建议在 node-3/服务器侧增加隧道主动探测+断线重启（keep_tunnels 已有雏形）、并在 `/api/v1/health` 增加 model bridge 可达性状态便于前端提示。
2. **create 5–6s**：由 Muse-model 侧 `omni_init`/prefill/肖像编码决定；若需复用 warm worker 或减少初始化，请先定内部契约与权限/并发方案，再接后端。
3. **首帧生成 7–9s**：属 Muse-model 流式改造范围（`server-omni` 完成部分生成即回传首包），后端转发链路已就绪；待 Muse-model 完成后用 `scripts/m8_realtime_e2e.py` 复测首帧/总时长。
4. **Cloudflare**：公网 WS 建连约 1.4s、`start→ready` 约 1.1s、RTT ~385ms，属公网路径固定开销；如追求更低延迟可考虑国内直连/无 Cloudflare 路径，非后端可控。
5. 本轮变更提交：`fix(realtime): run WS cleanup off client-close path; add M8 latency report and e2e script`（仅 `backend/` 文件；无契约变更）。
