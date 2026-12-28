# MUSE-M3-01 Muse-back：公开 WS 实时流 `/ws/v1/sessions/{session_id}` + bridge 内部流转发 + 打断/清理

- 里程碑：M3，优先级 P0
- 独占目录：`backend/`、`contracts/`（改动须 captain 批准）
- 依据：`contracts/ws-protocol.md`（已冻结 v0.1.0）、`contracts/internal-model-api.md`（§5 M3 草案待与 Muse-model 对齐并报 captain 批准后冻结 v0.3-M3）

## 交付物

1. **内部契约 v0.3-M3**：与 Muse-model 对齐 §5 `WS /v1/sessions/{worker_session_id}/stream`（帧类型/事件/回合边界静音检测/打断/关闭）并提交草案，PR 预审 + captain 批准后实现。
2. **公开 WS 端点** `GET /ws/v1/sessions/{session_id}?token=<access_token>`（FastAPI WebSocket）：
   - 连接鉴权：校验 access token（过期返回错误后关闭），会话存在且属于当前用户，否则 close `4403`；会话 `delivery_type` 必须支持 realtime_stream（或按会话记录）。
   - `session.start`（含 sample_rate=16000）-> 向 bridge 建立 worker 会话（复用 M2 `/v1/sessions`，传 persona 肖像/参考录音）-> bridge WS 连接建立后回 `session.ready{session_id}`；初始化失败回 `error{MODEL_UNAVAILABLE}` 并优雅关闭。
   - **双向转发**：客户端二进制 0x01 PCM -> bridge WS 0x01；bridge 0x02/0x03 -> 客户端原样（保留 12 字节头与 timestamp_ms）；bridge JSON `reply.start/reply.text_delta/reply.interrupted/reply.done` -> 客户端；`error` 映射；`session.ping` 由后端回 `session.pong{client_time_ms}` 本地处理（同时可透传）；`session.interrupt` -> 透传 bridge（并在本地标记）；客户端断开/正常关闭 -> 关闭 bridge WS、调用 DELETE `/v1/sessions/{worker_session_id}` 尽力清理并释放资源。
   - 只读字幕：`reply.text_delta` 仅转发（不参与主生成），不落敏感日志。
   - 配额/权限：会话创建时已扣/校验；流式会话结束时结算（usage_today turns/video_seconds 按 reply.done 计 1 轮 + audio_duration_ms），失败/中断不扣。
   - bri
dge 不可用/超时：发 `error{MODEL_UNAVAILABLE}` 后关闭，不阻塞。
3. 测试：WebSocket 集成测试（用 stub/fake bridge WS，覆盖正常 1 轮、打断、非所有者 4403、无效 token、bridge down、关闭清理调用 DELETE、ping/pong）→ pytest 全通过。
4. 部署：服务器 18100 更新并确认 `wss://sentiluna.linkling.cn/ws/v1/sessions/{id}`（nginx `/ws/` -> 18100）可握手；报告 `backend/reports/M3-back.md`。
