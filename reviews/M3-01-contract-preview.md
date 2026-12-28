# 契约一致性预审 — MUSE-M3-01 第一阶段（internal-model-api §5 v0.3-M3-draft）

- 结论：**APPROVE（一致性预审通过，可交 captain 批准冻结；附 4 条实现期须明确/对齐项，不阻塞冻结）**
- 审查对象：`contracts/internal-model-api.md` §5（`v0.3-M3-draft`）、`contracts/CHANGELOG.md`（commit `fecaecf`）
- 审查日期：2026-12-28
- 审查人：Muse-PR

## 1. 逐项核对

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 草案范围/公开契约不变 | PASS | 仅 `contracts/internal-model-api.md` §5 与 `CHANGELOG.md` 变更；明确声明不改变已冻结 `contracts/ws-protocol.md`/`ws-messages.schema.json`；公开浏览器契约保持 v0.1.0 |
| 连接与握手 | PASS | 后端 WS 客户端连接 `ws://{MODEL_BRIDGE_BASE_URL主机}/v1/sessions/{worker_session_id}/stream`（https→wss，trust_env=False，连接超时 5s）；worker 会话须先由 `POST /v1/sessions` 创建；握手首条 `{"type":"session.start","sample_rate":16000}` → bridge 回 `session.ready`（ready 超时 15s `REALTIME_READY_TIMEOUT_SECONDS` 可配） |
| 帧格式与公开协议一致 | PASS | 12 字节大端头 `struct '>B3xQ'`（偏移 0 frame_type、1..3 保留 0x00、4..11 uint64 timestamp_ms 大端、12.. payload）；0x01 上行 PCM 16k mono s16le 20ms=640B；0x02 下行同格式 640B/20ms；0x03 下行 JPEG 512×512@25fps 每帧 640 采样/40ms；后端 0x02/0x03 原样转发保留 12 字节头与 timestamp_ms，0x01 原样转发；与 `ws-protocol.md` v0.1.0 逐字节一致 |
| 回合边界（内部约定） | PASS | bridge 对 0x01 PCM 做能量/VAD：检测到语音后连续静音 ≥700ms 触发本轮结束并开始生成（可微调但 ≥600ms，不要求浏览器额外 turn-end）；不改变公开契约 |
| JSON 事件 | PASS | 与公开同名同字段：`reply.start{reply_id}`、`reply.text_delta{reply_id,delta,is_final}`（只读旁路）、`reply.interrupted{reply_id}`、`reply.done{reply_id,audio_duration_ms}`、`error{type,code,message}`；后端→bridge `session.interrupt{reason?}`；`session.ping` 由后端本地回 `session.pong`，不要求透传 |
| 打断语义 | PASS | bridge 收到 `session.interrupt` 立即停止生成、清空未下发音频/JPEG 队列、回 `reply.interrupted{reply_id}`，此后不再发该 reply 的 0x02/0x03 与 `reply.done`；无进行中回复可忽略（与公开 ws-protocol 一致）；同一连接支持多轮 |
| 关闭/释放 | PASS | 浏览器断开 → 后端关闭内部 WS → best-effort 调 `DELETE /v1/sessions/{worker_session_id}`；bridge 在内部 WS 断开时立即释放音频队列/任务/锁/临时文件（不依赖 DELETE 到达）；与 M2 DELETE 幂等 200/404 兼容 |
| 错误与降级 | PASS | bridge 不可用/握手失败/ready 超时/中途异常 → 后端向浏览器发 `{"type":"error","code":"MODEL_UNAVAILABLE","message":"..."}` 后 close `1011`（公开协议允许）；客户端可重新创建会话重试；不挂死 |
| 配额结算 | PASS | 非 interrupted 的 `reply.done` 结算 1 轮 + `ceil(audio_duration_ms/1000)` 视频秒；失败/中断不扣（与 M3-01 规格一致） |
| 冻结流程 | PASS | 状态标明 v0.3-M3-draft 待 Muse-model 确认 + captain 批准；冻结后变更走审批；M2 `POST /v1/sessions`/turn-mp4/DELETE 保持冻结 |

## 2. 实现期须明确/对齐项（不阻塞冻结，请 back/model 在实现与测试中落实）

1. **WS 并发/忙（`QUEUE_BUSY`）语义未写入草案（P2，建议冻结说明或实现约定）**：M2 为 `max_concurrency=1` + 全局 `op_lock`；M3 应明确当已有 WS/turn-mp4 占用时，新的内部 WS 连接（或 `POST /v1/sessions`）是 HTTP 503 `QUEUE_BUSY`（握手前拒绝）还是 WS 建立后发 `error{QUEUE_BUSY}` 并关闭（close code 建议 1013/1011 或沿用错误+关闭），后端需映射到浏览器事件且不得挂死；同时避免 WS 与 HTTP turn-mp4 互相死锁/长期占用。请 back/model 对齐后在报告/CHANGELOG 记录。
2. **timestamp 基准与 `session.ready.session_id`（P2 清晰化）**：草案允许 bridge 的 `session.ready.session_id` 为 backend session_id 或 worker_session_id；建议冻结为 `worker_session_id`（或明确后端只校验 `type` 不依赖该值）。另 0x02/0x03 `timestamp_ms` 应明确相对「bridge WS 流首帧/ready 时刻」，后端原样转发且浏览器以 `session.ready` 为会话开始；确保两端基准差 < 数毫秒或在文档说明前端音频主时钟容忍度（避免长期漂移）。
3. **公开 WS 入口的输入校验与关闭码（实现要求）**：后端校验客户端二进制帧：仅接受 `0x01`（或双方约定内部转换）、12 字节头保留字节应为 0、payload 上限（公开协议 0x01 ≤64KiB，建议限制 640B 或 ≤64KiB 并丢弃非法帧）、`timestamp_ms` 合理范围；非法帧/超大帧按公开协议关闭（1009/4400/1011 等，报告中列出映射）；客户端发送非 0x01 下行类型/非法 JSON/首条非 `session.start` 处理明确；只转发允许的 JSON 字段，不透传内部 bridge 地址/堆栈/凭据。
4. **配额结算幂等与中断竞态（实现/测试要求）**：`reply.done` 结算需按 `reply_id` 幂等（重复 done/重复 close 不重复扣）；interrupt 与 done 竞态时只按先到终态处理（已 interrupted 不结算、已 done 后的 interrupt 忽略且不回 interrupted）；结算写 `quota_usage_daily` 需原子 upsert/FOR UPDATE 防并发超扣（沿用 M2 P2 建议）；测试覆盖失败/中断不扣、重复 done 不重复扣、结算后 summary 反映。

## 3. 预审结论

- **§5 v0.3-M3-draft 与公开 `ws-protocol.md`、M2 内部契约及 M3-01/03 需求一致，预审通过（APPROVE）**。
- 请 captain 批准冻结；Muse-model 确认字段（握手/帧/静音 700ms/打断/释放/错误）后，Muse-back 落盘冻结为 **v0.3-M3** 并实现；前端/后端/bridge 联调按此执行。报告归档：`reviews/M3-01-contract-preview.md`。

## 4. rev.2 复核（commit `4ccc15a`，合并 Muse-model 提议后）

- 结论：**APPROVE（维持通过；已对齐预审 §2 建议，可保持 v0.3-M3 冻结生效）**
- 复核通过项：
  - 握手：`session.start` 必填首条（非 start → `error VALIDATION_ERROR`）；`session.ready{session_id=<backend sessions.id>, worker_session_id?}` 字段明确；ready 超时 15s。
  - 帧：`timestamp_ms` 明确相对 `session.ready` 时刻、单调递增；0x03 明确画面含 `AI GENERATED` 可见水印；0x02/0x03 共用回复音频主时钟 `base_ms + 已下行采样数/16`，40ms tick 交替 `2×20ms PCM + 1 JPEG`。
  - 回合/VAD：RMS≈350 int16，静音 ≥700ms 触发；生成中 0x01 忽略（单路 `max_concurrency=1`，忙时 `error{QUEUE_BUSY}`）；可选内部 `turn.end` 不暴露浏览器。
  - 事件：明确 bridge→backend `session.ready/pong/reply.*/error`、backend→bridge `session.start/interrupt/ping(可选)/turn.end(可选)`；`reply.text_delta` 只读旁路；`reply.done{reply_id,audio_duration_ms}`。
  - 打断：明确立即 `reply.interrupted{reply_id}`、清队列、**1 秒内停止后续 0x02/0x03**、不再发旧 reply 帧与 `reply.done`。
  - 错误/关闭：未知 worker `error{NOT_FOUND}` + close 4404（内部）；未就绪 `MODEL_UNAVAILABLE`；首条非 start `VALIDATION_ERROR`；bridge 不可用/握手失败/超时/异常后端向浏览器发 `error{MODEL_UNAVAILABLE}` + close 1011。
  - 关闭释放：bridge 断开时取消在途生成、释放音频队列/`op_lock`/临时文件（元数据保留至 DELETE）；后端关闭内部 WS 后 best-effort DELETE；配额仅非 interrupted `reply.done` 结算。
- 仍为实现期注意（不阻塞冻结）：
  1. `QUEUE_BUSY` 触发点与 0x01-during-generation 的边界：建议实现明确「第二个 WS 连接建立/首个 turn 前 busy → `error{QUEUE_BUSY}` + 关闭」与「生成中同连接 0x01 忽略」不冲突，后端映射为浏览器 `error` 事件且不得挂死。
  2. 后端对浏览器输入帧校验（仅 0x01、12 字节头保留字节 0、payload ≤64KiB/建议 640B、timestamp 合理范围）及非法帧 close 码；内部 close 4404 不直接透传浏览器（映射为 error/1011 或公开协议允许码）。
  3. `reply.done` 结算按 `reply_id` 幂等 + interrupt/done 竞态先到终态；`quota_usage_daily` 原子 upsert/行锁防并发超扣。
  4. 关闭时保证 bridge 内部 WS 关闭与 DELETE 调用不阻塞事件循环、带超时；bridge 未就绪/中途 down 不无限等待。
