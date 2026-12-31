# REVIEW — MUSE-M9-02（Muse-model：实时流稳定性 — 预缓冲/节拍、VAD 防自触发）

- 结论：**APPROVE（通过；附 4 条 P2 建议，不阻塞）**；M9 最终总结论待 M9-03（back 连续性 e2e）与 front 后续复测后汇总。
- 审查范围：commit `33a5d04`（`gpu_workers/services/session_bridge/app.py` + 报告 `gpu_workers/reports/M9-stream-stability.md`；仅 `gpu_workers/`）
- 审查日期：2026-12-31
- 审查人：Muse-PR
- 独立验证：`gpu_workers/tests` → **23 passed**；`py_compile` 通过；`http://127.0.0.1:18092/health/ready` 返回 `ready=true`；node-3 实测数据来自报告（65 slices/1560 帧长回复、11-slice paced、VAD 20/120/200ms 与 cooldown 回声测试）。

## 1. 核对结果

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| (A) 预缓冲 1 slice | PASS | sender 收到首个 slice 后等待第 2 个 slice 或 `done`（`app.py` sender loop：`pending_slices`/`queued_done`/`sender_started`）；`prebuffer_wait_ms` 记录；短回复（仅 1 slice 或 done）仍会开始发送；报告长回复 `prebuffer_wait_ms=767.8`、11-slice `785ms`，无丢 slice |
| (A) 节拍/迟到重锚定 | PASS | 每 tick 40ms；`tick > wall_next + 0.025` 时 `ts_next=max(ts_next, now_ms)`、`wall_next=tick`、`late_resyncs+=1`，不再 back-to-back 补发；`stream["last_ts"]=ts_audio+40` 保持时间戳递增；实测长回复 `late_resyncs=0/underrun_waits=0`，tick p50=40.2/p95=41.6/max=58.7ms，jitter p95=4.0/max=23.3ms（改造前 542.6ms 停顿） |
| (A) JPEG/水印优化 | PASS | `jpeg_pool` 2→4 线程，水印仍向量化缓存；报告 JPEG p50≈68.5ms、水印≈16.6ms/slice；`quality=85` 未改、帧格式 2×640B+1 JPEG 未改 |
| (A) 日志与观测 | PASS | `ws_turn_producer` 增加 `slice_ms_summary`/`tts_wav_arrivals_ms`/`tts_wav_intervals_ms`；`ws_turn_sender` 增加 `late_resyncs`/`underrun_waits`/`slice_wait_total_ms`/`prebuffer_wait_ms`/`tick_interval`/`tick_jitter_ms`；`underruns` 字段保留兼容 |
| (B) VAD 最小语音 160ms | PASS | `MIN_SPEECH_MS=160`，候选连续 8 帧 RMS≥350 才 `in_speech`；预滚 300ms 保留；单帧/短噪声重置候选；报告 20ms/120ms 无触发、200ms 触发（speech_ms=200、collected_ms=1040、speech_frames=10） |
| (B) 冷却与残留清理 | PASS | `COOLDOWN_S=0.5`，在 `reply.done`/error/interrupted 后设置 `cooldown_until` 并 `reset_vad()`；`process_pcm` 冷却期内丢弃并清空 `pending/preroll/collected` 与全部 VAD 状态；`reply_id` 活跃期间也清空残留；报告 cooldown 内 25 帧回声被丢弃（`cooldown_drops=25`）、无自动回复、冷却后正常触发 |
| (B) 触发日志 | PASS | `vad_trigger` 记录 worker/reply_id/trigger_reason/speech_ms/collected_ms/avg_rms/speech_frames/since_last_done_ms/cooldown_drops；`trigger_turn` 返回 reply_id（`app.py:582`） |
| `_err` 恢复 | PASS | `app.py:96` 恢复模块级 `_err(status, code, message)` 返回 JSONResponse；QUEUE_BUSY/错误分支不再 NameError 500；`py_compile` 通过；WS 契约/字段未改 |
| 范围/安全 | PASS | 仅 `gpu_workers/app.py` + 报告 2 文件；无密钥/连接信息/真实 ID 入库；未改 contracts/backend/frontend |

## 2. P2 建议（不阻塞 APPROVE）

1. **早期错误路径补冷却（`app.py:run_reply` 开头）**：`op_lock` 获取失败（QUEUE_BUSY）以及 `omni_ready_event` 初始化失败/超时直接 `return` 的路径，没有设置 `cooldown_until`/`reset_vad()`；若此时前端/环境仍有回声或噪声，可能立即再次触发 VAD 形成快速 `reply.start`→`error` 循环。建议所有终止路径统一调用一个 `finish_guard()` 设置 500ms 冷却并清空 VAD 残留；同时可记录 `last_done_mono`。
2. **冷却边界按帧判断**：`process_pcm` 只在入口用 `now` 检查一次 cooldown，随后对整段 `payload` 循环分帧；若客户端单帧 0x01 payload 较长（公开契约上限 64KiB≈2s），冷却在 payload 中途到期时不会按帧重新判断（公开前端按 640B 发送，风险低）。建议在每帧循环内检查 cooldown 或对大 payload 逐帧计时，避免冷却边界误差。
3. **可配置常量与离线单测**：`MIN_SPEECH_MS=160`/`COOLDOWN_S=0.5`/预缓冲 1 slice 目前是代码常量，报告仅靠 node-3 脚本/日志验证；建议后续接配置（不改 WS 契约）并增加离线单测覆盖 VAD 候选/冷却/pending 清理/预缓冲/迟到重锚定，防回归。
4. **首帧延迟与预缓冲策略**：预缓冲使首帧增加约 0.77–0.79s（当前 2.1–2.9s，仍满足报告 <3s 目标），若产品目标更紧可做 `PREBUFFER_SLICES` 自适应/短回复提前发送；另 `run_reply` 早期错误路径与 `reply.start` 已提前发送，确保错误时前端收到 error 且不进入等待死锁（当前会发 error；前端有 35s 看门狗兜底）。

## 3. 结论

**MUSE-M9-02 APPROVE。** 音频卡壳的根因分析（slice 余量 + 无预缓冲 + TTS 长间隔 + 公网成簇）与预缓冲/4 线程 JPEG/25ms 重锚定修复一致，长回复实测零欠载、tick p95 41.6ms；VAD 160ms 最小语音 + 500ms post-reply 冷却有效阻止自触发与回声续聊；`_err` 恢复正确，WS 契约未改。M9 最终总结论待 M9-03 后端连续性 e2e 及 front 线上复测后写入 `reviews/M9-review.md`。
