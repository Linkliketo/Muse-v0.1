# REVIEW — MUSE-M8-01（Muse-model：实时流式 slice / create 缓存 / profile）

- 结论：**REQUEST_CHANGES（需修复 2 项 P1 后复审；另有 5 条 P2 建议）**
- 审查范围：commit `f4dc2bb`（`gpu_workers/services/session_bridge/{app.py,flashhead_engine.py,omni_client.py}`、`gpu_workers/tests/m8_stream_bench.py`、`gpu_workers/reports/M8-realtime-profile.md`）
- 审查日期：2026-12-31
- 审查人：Muse-PR
- 验证性质：本机执行 `backend/.venv/Scripts/python.exe -m pytest gpu_workers/tests -q -o addopts=""` → **18 passed**；`py_compile` 通过；GPU/node-3 实测数据（create/首帧/slice/打断/turn-mp4）来自 `reports/M8-realtime-profile.md` 与 `m8_stream_bench.py` 报告，PR 本机未重复执行 GPU 基准。

## 1. P1 必改项

### P1-1 `fresh_wavs()` 对 TTS wav 使用字典序排序，≥10 个分片时音频顺序错乱

- 位置：`gpu_workers/services/session_bridge/app.py:707-711`
  ```python
  for p in sorted(omni_client.output_dir.glob("round_*/tts_wav/wav_*.wav")):
  ```
- 原因：`omni_client.wait_for_tts()` 的批处理路径明确按数字序号排序（`omni_client.py:147-152`，`_idx = int(p.stem.split("_")[-1])`）；新的 WS 流式 watcher 改为路径字典序排序。TTS 文件名是 `wav_0.wav, wav_1.wav, ...`，一旦本轮产生 ≥10 个 wav（长回复/多 TTS 分片场景常见；且 producer 在 `generate_slice` 770ms 期间不轮询，恢复时会一次看到多个 wav），字典序会得到 `wav_0, wav_1, wav_10, wav_11, ..., wav_2, ...`，导致 PCM 拼接顺序错乱、语音内容与语义顺序错误、音频切片与文本/视频内容不对应。`m8_stream_bench.py` 只统计字节数/时长/时间戳，不检查音频内容顺序，因此 `rc=0` 不能发现该问题。另 `glob("round_*/...")` 会混入所有 round 目录，建议限定当前 `round_idx` 目录或按 round 排序。
- 修改要求：
  1. 按数字序号排序（与 `wait_for_tts` 的 `_idx` 一致），例如 `key=lambda p: (p.parent.parent.name, int(p.stem.split("_")[-1]))`（或只扫描当前 `round_idx` 的 `turn_round_dir()`）；
  2. 增加可离线执行的测试（mock 生成 `wav_0..wav_12`），断言读取顺序为数字序、最终 `reply.done.audio_duration_ms`/音频内容正确；`m8_stream_bench.py` 增加至少一项音频内容/顺序校验（如非全零且分片序号可验证）。
  3. 建议同时复核 `_wav_file_ready()`：对 `data_size == 0`/非 canonical WAV 头不要提前标记 `seen`，避免读到空/半文件后永久跳过。

### P1-2 WS 断线清理与 `v0.3-M3` §5 关闭释放契约不一致：`op_lock` 延迟释放、临时目录提前删除

- 位置：`app.py:1033-1047`（`stream_ws` finally：设 cancel 后只 `wait_for(shield(task), timeout=3.0)`，随后直接 `shutil.rmtree` 并返回）；`app.py:914-922`（`run_reply` finally：`await producer.join(18.0)` 后才 `op_lock.release()`）；`app.py:770-780`（cancel 分支等待 decode/generation 完成再 `finish_turn`）。
- 原因：冻结 `contracts/internal-model-api.md` §5 明确要求：**“bridge 在 WS 断开时立即取消在途生成并释放该会话的音频队列、`op_lock`/生成锁与临时文件（不依赖 DELETE 到达）”**。当前实现：
  - WS 断开后 producer 仍可能在 decode/TTS drain（最多 18s），`op_lock` 在此期间被占用；新 `POST /v1/sessions`（`app.py:230-231` 需要 `op_lock`）或下一 turn 会返回 `QUEUE_BUSY`；
  - `stream_ws` 只等任务 3s 就 `rmtree(reply_dirs)`，producer 仍可能在写 `work_dir`（omni_debug/chunks）或读 wav，产生清理竞态/异常日志；任务继续后台运行。
- 修改要求：重构关闭流程，确保 producer 完全停止（或达到明确的有界取消）后再删除临时目录并释放 `op_lock`；若“打断先立即 `reply.interrupted`、producer drain 后释放 `op_lock`”是 M8 有意设计，则需先经 herdr 获 captain 批准更新 §5 契约（含最大等待边界与 `QUEUE_BUSY` 行为），并在报告中同步；同时避免 `rmtree` 与 producer 并发访问同一 `work_dir`。补充断线/打断的自动化测试（cancel 后无帧/no done/锁与目录清理完成/新请求不被意外 `QUEUE_BUSY` 或行为符合更新后契约）。

## 2. 已核对通过项

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 目录/范围 | PASS | 仅 5 个 `gpu_workers/` 文件；未改 contracts/backend/frontend；无 `.env`/密钥/连接信息入库 |
| 帧格式/契约字段 | PASS | `HEADER_PACK` 12B 大端头；每个 40ms tick 仍发送 `2×0x02(640B, ts/ts+20) + 1×0x03(ts+30)`（`app.py:628-637` 将 1280B 音频切片拆为两帧），与公开 `ws-protocol` / §5 的 640B/20ms 与 2×20ms+1 JPEG 时序一致；`reply.done{audio_duration_ms=total_frames*40}` 与帧数对齐 |
| 流式时序/打断 | PASS（有 P2 边界） | `reply.start` → SSE 文本 `reply.text_delta`（保留最后 pending 为 `is_final=true`，总文本无丢失）→ 逐 slice 音频/视频 40ms tick；`send_lock` 保证 tick 原子；`session.interrupt` 立即发送 `reply.interrupted` 并取消发送；报告实测 5.8ms/0 后续帧/无 done |
| create 缓存/后台 init | PASS（有 P2 资源项） | 肖像 latent 以 `persona_profile_id + portrait sha256[:12]` 缓存；`omni_init` 在后台线程、不占 `op_lock`；同 `persona_key`（ref PCM hash）复用 context，`omni_lock` 串行切换；`_wait_omni_ready` 供 turn 等待；报告实测 create 0.088–0.225s |
| FlashHead slice 状态机 | PASS | `start_generation` 重置 person_name/seed/8s 音频 ring/窗口索引；`generate_slice` 每 slice 15360 采样（24 帧）推进连续状态；`generate_frames` 批处理复用同一 slice 逻辑；水印向量化缓存按 `(h,w)` 复用；`turn-mp4` batch 字段未改、报告 200 |
| 测试/脚本 | PASS（覆盖不足见 P2） | 现有 `gpu_workers/tests` 18 passed；`m8_stream_bench.py` 校验帧数、`audio_bytes==video_frames*1280`、duration、时间戳单调、JPEG 解码；报告 node-3 2 turns + second-session + interrupt + turn-mp4 实测数据齐全 |

## 3. P2 建议（不阻塞但建议一并处理）

1. **`encode_run` 异常未捕获（`app.py:653-676`）**：`apply_watermark`/`_encode_jpegs` 若抛异常会直接杀死编码线程，producer 仍可能继续发送 `done`，导致静默截断回复且无 `error`；建议 try/except 记录并 emit error/取消 turn，或把异常传回 producer 使其失败。
2. **首轮 `reply.start` 延迟（`app.py:583-603`）**：新 persona 首轮在 `_wait_omni_ready` 完成前不发送 `reply.start`（报告突发场景 5.06s）；契约 §5 写“触发即 `reply.start`”。正常 6s 语音可覆盖 init，但短语音/突发场景会延迟；建议把 `reply.start` 提前到 turn 触发后（init 等待期间前端可显示生成中）或明确经 captain 更新契约/文档。当前报告 §4 已披露此限制。
3. **缓存与线程生命周期（`flashhead_engine.py:49,173-197`；`app.py:273`）**：`_portrait_cache` 无 LRU/容量上限，长期运行多 persona 会累积 latent 字典（可能含显存/内存张量）；`ThreadPoolExecutor(max_workers=2)` 未在 lifespan 关闭；建议增加容量/清理策略与优雅 shutdown，并在 DELETE/空闲时回收。
4. **测试覆盖**：新 streaming producer（wav 增量、slice 聚合、underrun 时间戳重排、cancel drain、encoder 线程、context reuse、缓存命中）目前仅靠 node-3 GPU bench/手工 smoke；建议补充可离线运行的单测（mock omni/FlashHead）并让 `m8_stream_bench.py` 校验 `text_final`、实际音频非静音/顺序，及复跑 `tests/ws_frame_audit.py`/`tests/ws_smoke.py` 留档。
5. **多 session/并发限制已在报告说明但需产品侧知悉**：单 omni context 下不同 persona 并发会触发 4.8s 重载；同 persona 复用 context 会延续对话历史（同用户名下）；多用户并发前需 context 池/隔离。另 `SERVICE_VERSION` 仍为 `0.3.0`，如对外健康检查需要区分 M8 行为可考虑版本/能力标识。

## 4. 结论与后续

- **M8-01 需先修复 P1-1（wav 数字排序）与 P1-2（断线释放/清理契约）**；修复后在 herdr 回报，我复跑 `gpu_workers/tests` 与可执行的契约/单测，并复审。
- M8-01 的流式首帧优化、create 缓存方向与实测 profile 有价值；P2 建议可与 P1 修复一并处理或作为后续小提交。M8 最终总结论待本项修复及 M8-02/M8-03（如适用）复审后写入 `reviews/M8-review.md`。
