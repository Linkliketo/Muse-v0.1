# REVIEW — MUSE-M10-01（Muse-model：实时流式卡顿定量 Benchmark / 阶段 profiling / 瓶颈报告）

- 结论：**APPROVE（通过；附 4 条 P2 建议，不阻塞）**
- 审查范围：commit `5b333ed`（`gpu_workers/scripts/m10_bench.py`、`gpu_workers/reports/M10-stream-benchmark.md`、`gpu_workers/services/session_bridge/{app.py,flashhead_engine.py}` 仅新增指标采样）
- 审查日期：2026-12-31
- 审查人：Muse-PR
- 独立验证：`py_compile`（m10_bench.py / app.py / flashhead_engine.py）通过；`gpu_workers/tests` → **23 passed**；node-3 实测数据由报告提供（单测试 session，paced 2 turns；另一并发测试会话导致脚本 create 重试等待 83.8s，bridge 自报 create_ms=209）。

## 1. 核对结果

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 新增代码仅指标采样 | PASS | `app.py` 新增 `slice_embedding_ms`/`slice_pipeline_ms`/`token_times_ms`/`decode_meta`/`late_wake_max_ms`/`send_ms_list` 与日志字段，未改发送逻辑/时间戳/帧格式/events；`flashhead_engine.py` 在 `generate_slice` 增加 embedding/pipeline 计时并扩展返回 stats，调用方兼容（未改帧生成/seed/状态机）；`late_resyncs` 由 `tick > wall_next+0.025` 改为 `late_ms > 25.0`，等价仅统计 |
| 契约/范围 | PASS | 仅 `gpu_workers/` 4 文件；未改 `contracts/`/backend/frontend；未改公开 WS 字段/时间戳规则；无密钥/凭据/真实 IP 入库；报告无真实 persona/session 全 ID |
| benchmark 脚本 | PASS | `m10_bench.py` 为独立 node-3 脚本：paced 20ms 上行、两轮 WAV、按 offset 读取 bridge `m8.profile` 匹配 reply_id、解析 `[generate]` 的 DiT/VAE/color/motion 分段；无凭据硬编码（默认本机 18091）；结束时 DELETE session；异常不泄露敏感信息；`result["ok"]` 要求 reply_id/done/无 error/`audio_ts_step_bad==0` |
| 实测数据一致性 | PASS | 报告 turn0 153.60s/3840 帧/160 slices、首帧 1841.8ms、整轮 155442ms、0x02 到达 gap p95 40.4/max 79.6ms（>80ms=0）、audio ts step 全 20ms bad=0；turn1 6.72s/168 帧、首帧 1675.6ms；与 M9 预缓冲/时间戳修复及 M8/M9 实测量级一致；瓶颈拆解（slice 781.5ms 占 80.2%，DiT 50%/VAE 19%/embedding 13%；TTS 1.5s 长间隔 6 次；水印 15.8ms/JPEG 83.6ms 非主瓶颈）逻辑自洽，改造预估（DiT 4→3 步省 ~98ms、VAE 45–75ms、embedding ~50ms）计算正确 |
| 并发/限制披露 | PASS | 报告如实记录另一并发测试会话占用导致 create 等待 83.8s（bridge create_ms=209、后台 omni_init=4673ms），并区分 bridge create 与 op_lock 竞争；未把测试等待误归为泄漏；公网成簇归因传输侧、M9 已修复 |

## 2. P2 建议（不阻塞 APPROVE）

1. **内部阶段日志可能混入并发 turn（`m10_bench.py:parse_generate_blocks`）**：当前按 bridge.log offset 读取区间内所有 `[generate]` 行并全部归到本轮；若测试期间有并发 session/请求同时生成，DiT/VAE/embedding 分段会混入其他轮（本次测试单会话所以有效；报告 itself 已遇到另一测试会话干扰 create）。建议 `[generate]` 日志带 turn/worker/reply 标识（或脚本按时间窗+slice 数量校验）后再解析。
2. **benchmark `ok` 断言可更完整**：`result["ok"]` 仅检查 reply_id/done/no error/`audio_ts_step_bad==0`；作为回归基线建议补充 `audio_frames==2*video_frames`、JPEG 512 异常 0、audio duration/order（可复用 M8 bench 的逐字节 WAV 校验）、0x03 step +40ms 断言，避免仅靠人读报告。
3. **性能优化建议需质量回归**：DiT 4→3 步/2 步、降色彩后处理、降 JPEG quality 75 等建议均会影响音画质量或动作一致性；在立项实施前应做人像保真/口型/帧稳定性与伪影对比验收（报告已注明需精度验证，建议写入后续任务验收标准）。
4. **日志体积与并发 create 行为**：超长回复（160 slices）每次 `m8.profile` 打印 `slice_ms`/`tts_wav_arrivals`/`token_times` 等数组，建议后续限制字段上限或降级为 summary 防日志膨胀；另 `create` 采用 `op_lock` 非阻塞 + 脚本 2s 重试在并发下体验为长等待（本次 83.8s），如需多会话体验可评估 create 与 turn 的锁粒度分离（M8 已记录单 worker 限制）。

## 3. 结论

**MUSE-M10-01 APPROVE。** Benchmark 脚本与报告完成了 153.6s 长回复/6.72s 短回复的真实阶段 profiling，时间戳/到达统计与 M9 修复后的契约一致，瓶颈排序与量化改造预估有数据支撑（slice 生成 80.2% 累计、DiT/VAE/embedding 占 slice 82%），且新增采样字段为 metric-only 未改变线上行为。P2 建议用于后续 benchmark 严谨性与优化验收。
