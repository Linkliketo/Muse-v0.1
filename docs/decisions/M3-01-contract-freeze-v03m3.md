# 决策记录：内部模型契约 v0.3-M3 冻结（实时流 WS 内部接口）

- 日期：2026-12-28
- 决策人：Muse-captain
- 预审：Muse-PR `reviews/M3-01-contract-preview.md` -> APPROVE（commit 4ccc15a）
- 范围：`contracts/internal-model-api.md` §5（`WS /v1/sessions/{worker_session_id}/stream`）；公开契约 `contracts/ws-protocol.md` 未改

## 批准内容

1. 握手：首条 `session.start`（必填）→ `session.ready{session_id(backend sessions.id), worker_session_id?}`；会话握手超时 15s。
2. 帧：复用公开 12 字节大端头 `>B3xQ`（`frame_type` 0x01/0x02/0x03，`timestamp_ms` 相对 `session.ready`）；0x02/0x03 后端原样转发并保留 `timestamp_ms`；0x03 帧含 `AI GENERATED` 水印。
3. 回合边界：bridge VAD（RMS≈350）/静音 ≥700ms 触发；生成中忽略 0x01；忙时 `QUEUE_BUSY`。
4. 事件：`session.ready/pong/reply.start/reply.text_delta/reply.interrupted/reply.done/error`（S→C），`session.start/session.interrupt/session.ping` + 可选内部 `turn.end`（C→S）；`reply.done{audio_duration_ms}`。
5. 下发：40ms tick 交替 2×20ms PCM + 1 JPEG（512×512@25fps，每帧 640 采样对齐）。
6. 打断：立即 `reply.interrupted`，≤1s 停发旧 reply 帧，清空队列。
7. 错误与关闭：未知 worker `NOT_FOUND` close `4404`；首条非 `session.start` `VALIDATION_ERROR`；未就绪 `MODEL_UNAVAILABLE`；bridge down -> 后端 `error{MODEL_UNAVAILABLE}` + close 1011；断开取消生成、释放 `op_lock`/临时文件，关闭时 `DELETE` best-effort。
8. 配额：`reply.done`（非中断）计 1 轮 + `audio_duration_ms`；中断不扣。
9. 后端本地回 `session.pong`；后端校验客户端帧（仅 0x01、保留字节 0、≤64KiB、合法关闭码）。

## 实现期对齐要点（PR 报告 §2）

- `QUEUE_BUSY` 语义明确（会话并发/会话未就绪时返回 error 还是握手拒绝）—由 Muse-back 与 Muse-model 在实现中统一并写入代码注释/测试。
- `timestamp_ms` 基准与 `session.ready.session_id` 含义清晰化。
- 后端校验客户端帧；配额结算幂等处理与 interrupt/done 竞态。

## 执行

- Muse-back / Muse-model / Muse-front 按冻结 v0.3-M3 并行实现；任何字段变更须重新预审+队长批准。
