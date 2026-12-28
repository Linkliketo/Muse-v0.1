# MUSE-M3-03 Muse-model：bridge 内部实时流 WS + 打断（GPU 节点 node-3）

- 里程碑：M3（实时流式 voice_direct），优先级 P0
- 独占目录：`gpu_workers/`；GPU：node-3（2×3090，omni 18090 / bridge 18091 已常驻），遵守 `C:\Users\lings\gpu-agent-context.md` 规约
- 依据：`contracts/internal-model-api.md` §5 占位需先细化并经 captain 批准；公开契约 `contracts/ws-protocol.md`（12 字节大端头、0x01/0x02/0x03、session.*/reply.*/error 事件）

## 交付物

1. **内部契约 §5 细化（先交草案给 captain 审批 + Muse-back 确认）**：
   - `WS /v1/sessions/{worker_session_id}/stream`：帧与 JSON 消息对齐公开 `ws-protocol.md`（0x01 用户 PCM 上行 / 0x02 回复语音 PCM 下行 / 0x03 JPEG 帧下行；`reply.start`/`reply.text_delta`/`reply.done`/`reply.interrupted`/`error`）。
   - 回合边界：由于公开协议没有显式 turn-end，约定 bridge 侧基于 0x01 音频能量/静音检测（例如检测到语音后静音 ≥700ms 视为本轮结束）或与 back 约定的内部事件（仅内部用，不改变浏览器公开契约）；`session.interrupt` 立即停止当前生成与下发并回 `reply.interrupted`。
2. **bridge 实现**：新增 §5 WS 端点（基于现有 HTTP bridge 同一进程/端口 18091，aiohttp/websockets 等；不改 18090 omni 端口）。
   - 收到 0x01 PCM（16kHz mono s16le，20ms=640B）累积并 VAD/静音判停；调用 omni 生成回复文本/语音 + FlashHead 生成帧（可复用现有多轮流程，性能不够时先保证正确性并记录延迟）；下发：`reply.start` -> 0x02 音频按 20ms 分块（或 40ms 对齐帧）、0x03 JPEG 512×512@25fps 每帧对应 640 采样（40ms），时间戳 `timestamp_ms` 相对会话开始；逐 token/文本回 `reply.text_delta`（只读旁路）、结束 `reply.done{audio_duration_ms}`；含 AI 生成标识水印（若 FlashHead 输出未带，在帧上叠加可见水印）。
   - 打断：收到 `session.interrupt` 停止当前回合、清空队列并回 `reply.interrupted{reply_id}`。
   - 并发：沿用现有 `max_concurrency=1` 锁/会话状态；WS 断开后释放会话资源（清理临时文件、释放锁）。
3. **测试/实测**：脚本（本地/Windows 或 node-3 上）用合成/真实 16k PCM 发起 WS 会话，收到 `reply.start` + 音频帧 + JPEG 帧 + `reply.done`；打断测试收到 `reply.interrupted` 且 1 秒内停止；记录端到端首包延迟与吞吐；报告 `gpu_workers/reports/M3-model.md`（含 commit、实测输出摘要、延迟数据）。
4. 部署：代码同步 node-3，重启 bridge（screen/nohup 双保险），18092 隧道 ready 复核；不改 omni。

## 约束

- 不 sudo、不 kill 他人进程、不动 node-1；权重/密钥/连接信息不入公开仓库；日志节制。
- 先交契约草案（`contracts/internal-model-api.md` §5 由 back 主笔或你提议、报 captain 批准）再实现；改动只在 `gpu_workers/`。
