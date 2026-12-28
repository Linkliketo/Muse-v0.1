# REVIEW — MUSE-M3-03（Muse-model：bridge 内部实时流 WS + 打断）

- 结论：**APPROVE**（M3 模型服务交付通过；附 5 条 P2 建议，其中首包延迟与错误文案建议后续迭代；M3 最终结论待 front 交付与真实端到端联调后汇总）
- 审查范围：`7110698`（实现）+ `96052e5`（路径脱敏）+ `a2e4af7` / `b011acf`（报告回填），仅 `gpu_workers/`；报告 `gpu_workers/reports/M3-model.md`
- 审查日期：2026-12-28
- 审查人：Muse-PR
- 证据性质：node-3 真实 GPU 直连 `ws_smoke.py`（create 4.87s；turn1 `reply.done audio_duration_ms=11520`，576 audio + 288 video 帧，JPEG 512×512，timestamps 严格递增，`first_audio_ms=13110`，text `is_final=true`；turn2 interrupt：`reply.interrupted` 同 reply_id、5.6ms、interrupt 后 0 帧、无 done；DELETE 200）由报告提供；本机核查代码/契约/安全/脚本与路径脱敏。

## 1. 核对结果

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 契约 v0.3-M3 对齐 | PASS | `app.py` WS `/v1/sessions/{worker_session_id}/stream`：首条 `session.start{sample_rate:16000}`（10s 超时/非法 → `error VALIDATION_ERROR` + close 4400；未知会话 `error NOT_FOUND` + 4404；未就绪 `MODEL_UNAVAILABLE`）；回 `session.ready{session_id(backend id), worker_session_id}`；服务版本 `0.3.0`；与冻结 internal-model-api §5 一致 |
| 帧格式/时钟对齐 | PASS | `HEADER_PACK` `struct.pack(">B3xQ", type, ts)`；0x01 上行（12B 头、保留字节 0 校验、内部按 640B 分帧、payload ≤64KiB）；0x02 20ms/640B；0x03 JPEG 512×512@25fps，每 tick（40ms）`2×0x02(ts, ts+20) + 1×0x03(ts+30)`，下 tick `ts+40` → 全局 timestamp 严格递增；帧 i 对应采样 `[i*640,(i+1)*640)`；`audio_duration_ms=n_frames*40`；`reply_padded` 对齐到 `frames*640`；JPEG 由 `_encode_jpegs`（PIL q=85）编码且帧已带 `AI GENERATED` 水印（`apply_watermark` 默认开） |
| VAD/回合 | PASS | RMS int16 阈值 350（20ms 帧），检测到语音后静音 ≥700ms 触发；300ms pre-roll（15 帧）；生成期间 `0x01` 忽略；支持内部 `turn.end`；`session.ping` 回 `session.pong{client_time_ms}`；`turn.end` 不暴露浏览器（公开契约未改） |
| 事件与只读字幕 | PASS | VAD 触发即 `reply.start{reply_id}`；文本按 16 字分片 `reply.text_delta{reply_id,delta,is_final}`（仅旁路，不送 ④）；随后 40ms tick 下发音视频；`reply.done{reply_id,audio_duration_ms}`；单连接多轮（done 后继续等下一轮） |
| 打断 | PASS | `session.interrupt` 设置 `threading.Event`、清 `stream["reply_id"]`、立即发 `reply.interrupted{reply_id}`；发送以 `send_lock` 包住整个 40ms tick，interrupt 的 `reply.interrupted` 不会插入 tick 中间；`run_reply` 每帧/tick 检查 cancel/current id 即返回，不再发该 reply 帧与 done；实测 5.6ms 收到 interrupted、之后 0 帧、无 done，满足 ≤1s；无进行中回复可忽略（符合契约） |
| 并发/QUEUE_BUSY | PASS | WS/HTTP 共用 `op_lock`（非阻塞获取）；忙时 `error{QUEUE_BUSY}`；单路 `max_concurrency=1`；生成中 `0x01` 忽略；同一 WS 内第二路不并行 |
| 关闭清理 | PASS | WS 断开：设置 cancel → 等待任务 ≤3s（`shield`）→ 移除该 WS 全部 `turns/ws-*` 临时目录 → close；`op_lock` 在 `run_reply finally` 释放；worker 会话元数据保留，由后端 best-effort DELETE 清理；WS 关闭不依赖 DELETE 到达（符合 §5） |
| 安全/目录/脱敏 | PASS（有 P2） | `7110698`/`96052e5`/`a2e4af7`/`b011acf` 仅 `gpu_workers/`；报告与脚本使用 `$HOME`/`$DATA`，无连接信息/账号/IP/私钥（96052e5 已修复路径脱敏）；无权重/venv/临时媒体入库；`ws_smoke.py` 不含凭据；未动 omni 18090/他人进程；重启 bridge 仅自身进程 |
| 真机证据 | PASS | node-3 实测正常一轮 + 打断 + DELETE；18092 隧道 health 200；GPU/显存见报告；M3 后端 `9578828` 已通过隧道真实调用 bridge HTTP turn-mp4 200（报告） |

## 2. P2 建议（不阻塞 M3-03 APPROVE）

1. **首包延迟 13.1s（性能限制，报告已记录）**：当前 `_generate_core` 完成整轮文本+TTS+FlashHead 全量帧生成后才按 40ms 实时下发（`first_audio_ms=13110`，总耗时 24.8s）；`reply.start` 即时发出但首段音频/画面延迟大。M3 任务允许"性能不够先保证正确并记录延迟"，但真实对话体验需在下一迭代优化（TTS wav 分块即开始 FlashHead 逐块生成/下发，目标 2–4s 首包）；请在验收文档明确记录为已知限制。
2. **错误响应泄露内部细节（防御纵深）**：`run_reply` 的 `error.message` 带 `f"{type(exc).__name__}: {exc}"[:300]`，`omni_client` 错误含上游响应片段/路径；虽然后端将做公开 message 映射（M3-01 P1-1），建议 bridge 也统一返回通用 message（详细异常仅 `logger.exception`），避免任何调用方透传；另 `create_session` prepare 失败 message 也含异常详情。
3. **断线时 `op_lock` 释放时机**：`finally` 最多等待 3s，若 omni C++ 正在 decode 可能无法硬停（报告已知）；此时 `run_reply` 仍持 `op_lock` 直到 omni 当前轮结束，新连接会 `QUEUE_BUSY` 数秒。建议报告/文档标注，并评估在 omni 层增加取消或为断线预留恢复时间；当前 5s 级可接受。
4. **WS 接管/会话复用**：同一 worker_session 允许建立多个内部 WS；建议 bridge 记录 active WS，第二连接返回 `QUEUE_BUSY` 或拒绝，避免两个 WS 并发用同一会话/`op_lock` 竞争（与 M3-01 P2 同源）。
5. **测试/上传边界**：`ws_smoke.py` 是真实机 smoke，建议后续加离线单测覆盖 VAD 状态机/时间戳重组/打断边界（不依赖 GPU）；`stream_ws` 对非法 `data[0]` 帧/超大 payload 仅忽略或发 error，建议明确 close/校验策略并与后端一致；`_encode_jpegs` 在事件循环外（to_thread）已正确。

## 3. 结论与后续

- **M3-03（Muse-model）APPROVE**；真实 node-3 证据与冻结契约一致，打断满足 ≤1s 且无后续帧。
- M3-01 后端存在 2 项 P1（见 `reviews/M3-01-back-review.md`）：bridge error message 原样透传（需通用化）、上行 0x01 帧上限 640B 与公开契约 64KiB 冲突（需放宽至 64KiB）。M3 最终结论待 back 修复、front M3 交付（当前前端 M3 文件尚未提交）与真实端到端 WS 联调（`tests/e2e/test_m3_ws_protocol.py`）后写入 `reviews/M3-review.md`。
