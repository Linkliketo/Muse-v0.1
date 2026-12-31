# MUSE-M9-02 报告：实时流式稳定性（音频断续卡壳 + VAD 自触发）

- 任务：`MUSE-M9-02`（Muse-captain -> Muse-model）；关联 `MUSE-M9-03`（Muse-back 连续性 e2e）
- 范围：`gpu_workers/`（`services/session_bridge/app.py`、本报告）
- 结论摘要：
  - 音频断续根因是 **slice 生成节奏余量不足 + 无预缓冲**：单 slice（24 帧/0.96s 音频）生成 p50 ~770ms，剩余余量仅 ~190ms；TTS wav 偶发 1.5s 间隔、GPU/编码抖动或公网调度会让 sender 在 slice 边界等待，造成长回复中 100–500ms 级停顿。
  - 改造：发送前预缓冲 **1 个 slice**（有第 2 个 slice 或收到 done 后才开始发；首个 slice 仍立即生成），JPEG 线程池 2→4 线程（单 slice 编码 p50 89.5→~68ms），水印保持向量化（~17–20ms/slice），发送端迟到阈值收紧到 25ms 并直接重锚定时钟（不做 back-to-back 补发），避免整簇突发。实测长回复 65 slices/1560 帧：`underrun_waits=0`、`late_resyncs=0`、`tick max=58.7ms`、`tick p95=41.6ms`（改造前 5e4361c 直连长回复观测到 542.6ms 停顿、公网 max 746ms 簇）。
  - 自动连续回复根因：bridge VAD **单帧 RMS>350 即触发**，且没有任何 **reply 结束冷却**；reply.done 后立即清除 `reply_id`，前端播放回声/尾音/残留 0x01 帧会立刻开始新一轮，形成自动连续回复。
  - 改造：VAD 触发要求连续有效语音 **≥160ms**（8 帧）而非单帧；reply.done / reply.interrupted / error 后进入 **500ms cooldown**，丢弃并清空 pending/preroll/collected/VAD 状态；reply active 期间也清空残留帧；触发日志记录 `trigger_reason / reply_id / speech_ms / collected_ms / avg_rms / speech_frames / since_last_done_ms / cooldown_drops`。
  - 顺带修复：`_err()` 在 M8 P1 补丁中遗漏导致错误分支 NameError（500）；已恢复，`QUEUE_BUSY` 等错误返回正常 JSON。
  - 公共 WS 契约/字段未改。

## 1. 定量排查（改造前）

### 1.1 slice 生产与 TTS 到达

M8 阶段 32 个 slice 统计：slice 生成 p50 **770.2ms**、mean 757.9ms、min/max 687.6–797.8ms；watermark p50 18.9ms；JPEG（2 线程）p50 89.5ms。每 slice 对应 0.96s 音频，生成余量仅 960−770=**190ms**（p95 约 183ms），不足以覆盖：
- TTS wav 偶发长间隔：omni T2W 在 LLM 文本 chunk 切换/TTS 排队时会出现约 **1515–1542ms** 的 wav 间隔（正常约 760–790ms）；
- GPU 调度抖动/水印/JPEG 或 encoder 排队；
- 公网链路成簇（Muse-back M9-03 实测公网 272 簇 p95 81.2ms / max 746ms；服务器直连长回复 34 slices 观测 pause max **542.6ms**）。

M8 sender 采用首 slice 立即开始 + 晚 60ms 才重锚定、且晚时会连续补发追进度，没有预缓冲；slice 边界缺帧时直接产生空白/停顿。

### 1.2 VAD 自触发

旧逻辑：`if rms >= 350: in_speech=True`（单帧 20ms 即可启动），静音 700ms 触发；`reply_id` 在 `reply.done` 后立刻清空，**无 cooldown**，也没有清除残余 `pending/preroll/collected`；前端播放的 TTS 回声/尾音或网络延迟到达的 0x01 帧 RMS 常远超 350，立即开启下一轮 → 连续多条自动回复。

## 2. 修复实现

### 2.1 slice 流水线与发送节拍

- **预缓冲**：sender 在收到第 1 个 slice 后不立即发送，等到第 2 个 slice 到达（或收到 done/error，短回复只有一个 slice 时）再开始；`prebuffer_wait_ms` 记录等待时间（实测 0.77–0.79s）。发送第 1 个 slice（0.96s）期间，第 2/3 个 slice 已在队列中生成/编码，形成 ≥1 slice 余量。
- **编码更快**：`jpeg_pool` 从 2 线程提升到 4 线程；长回复 65 slices 实测 JPEG p50 **~68.5ms**（M8 89.5ms），水印 p50 ~16.6ms；encoder 线程继续与下一 slice GPU 生成重叠（不改画质 quality=85）。
- **平滑 pacing**：每 tick 目标 40ms；若当前 tick 晚于计划 >25ms，不补发追赶，而是把 `ts_audio` 对齐当前会话时钟并重置节拍（计入 `late_resyncs`），避免事件循环/网络突发下 back-to-back 发送造成整簇；记录每 tick 实际间隔与相对 40ms 的 jitter，以及发送器等待 slice 的 `underrun_waits/slice_wait_total_ms`。
- **日志字段**（`m8.profile`）：
  - `ws_turn_producer`：`slice_ms` 列表 + `slice_ms_summary`、`tts_wav_arrivals_ms`、`tts_wav_intervals_ms`、`watermark_ms`、`jpeg_ms`、`first_wav_ms`、`first_slice_gen_done_ms`、`done_ms`；
  - `ws_turn_sender`：`reply_id`、`slices`、`frames`、`underruns`/`late_resyncs`、`underrun_waits`、`slice_wait_total_ms`、`prebuffer_wait_ms`、`tick_count`、`tick_interval`（p50/p95/max/mean）、`tick_jitter_ms`（相对 40ms 的 p50/p95/max）；
  - `vad_trigger`：见 2.2。

### 2.2 VAD 防自触发与可配置冷却

- 常量：`MIN_SPEECH_MS=160`（连续 8 帧 RMS≥350 才进入 speech）、`COOLDOWN_S=0.5`、`SILENCE_END_MS=700`、`RMS_THRESHOLD=350.0`；预滚 300ms 保留。
- `process_pcm`：
  - 若 `now < stream["cooldown_until"]`：丢弃全部 0x01，清空 `pending/preroll/collected` 与全部 VAD 语音状态，累计 `cooldown_drops`；
  - `reply_id` 活跃期间：忽略并清空残留帧；
  - 未进入 speech 时要求 `speech_run_ms` 连续达标 ≥160ms，单帧/短噪声只清 candidate 计数；
  - 进入 speech 后正常累计 speech_ms/avg_rms，静音≥700ms 触发。
- `run_reply` 在发送 `reply.done`（以及 error / `session.interrupt` 的 interrupted）后设置 `last_done_mono` 与 `cooldown_until=now+0.5s` 并 `reset_vad()`。
- `vad_trigger` 日志示例（`m8.profile`）：
  `{"stage":"vad_trigger","worker_session_id":"...","reply_id":"...","trigger_reason":"vad","speech_ms":200,"collected_ms":1040,"avg_rms":4949.3,"speech_frames":10,"since_last_done_ms":3365.4,"cooldown_drops":25}`；turn.end 触发 reason=`turn.end`。
- 后端侧（Muse-back M9-03）已在 reply active 丢弃 0x01、忽略重复 reply.start；bridge 侧 cooldown 同时保护 reply.done 之后、以及后端转发延迟到达的回声尾音。

### 2.3 附带修复

- 恢复模块级 `_err(status, code, message)`（M8 P1 补丁遗漏导致错误路径 `NameError` → 500；现已恢复，`QUEUE_BUSY` 等正常返回 503 JSON）。

## 3. 改造后实测

### 3.1 长回复（65 slices / 1560 帧 / 62.4s 音频，M9 bridge 日志）

| 指标 | 实测 |
| --- | --- |
| 生成 | 65 slices；slice 生成 `p50=763.3ms, p95=777.0ms, max=786.0ms, mean=758.8ms`；每 slice 余量 p50 ~197ms |
| TTS wav 到达 | 63 个 wav；常规间隔 ~760–790ms，4 次 TTS 内部长间隔 1515.2/1537.2/1541.6/1515.2ms（被预缓冲/生成余量吸收） |
| 水印 / JPEG | watermark p50 ~16.6ms（max 32.1ms）；JPEG（4 线程）p50 ~68.5ms（max 80.1ms） |
| 发送器 | `prebuffer_wait_ms=767.8`；`frames=1560`；`underruns=0`、`late_resyncs=0`、`underrun_waits=0`、`slice_wait_total_ms=0.0` |
| tick 间隔 | `tick_count=1559`；`p50=40.2ms, p95=41.6ms, max=58.7ms, mean=40.0ms`；相对 40ms jitter `p50=0.4ms, p95=4.0ms, max=23.3ms` |
| 首帧/总时长 | 发送开始后无停顿；整轮 `total_ms=65576`（含前面等待/预缓冲；音频 62.4s） |

对照：改造前 5e4361c 服务器直连长回复观测到 slice 间停顿 max **542.6ms**（公网 max 746.3ms 到达簇）；M9 本地发送侧长回复 **无任何 slice 等待/欠载**，最大 tick 间隔 58.7ms（<80ms 前端缓冲阈值）。

### 3.2 常规 11 slices / 264 帧（paced，当前 M9 版本）

- `slice p50=771.7ms, p95=790.4ms`；`jpeg p50≈86ms`、`watermark p50≈20ms`；`prebuffer_wait_ms=785ms`；
- sender：`late_resyncs=0`、`underrun_waits=0`、`slice_wait_total_ms=0`；`tick p50=40.3ms, p95=42.8ms, max=49.1ms`；jitter p95=6.7ms/max17.7ms；
- 首音频 `after reply.start=2119ms`（含 785ms 预缓冲）、`after speech end=2920.6ms`（仍 <3s 目标）；`audio_order_match=true`（11 个 WAV，0..10），`rc=0`。
- 另一轮 11 slices：`late_resyncs=1`（单次 tick 60ms，重锚定时钟未补发爆发）；`underrun_waits=0`，tick p95=42.5ms、max=60ms。
- 说明：预缓冲以约 0.78s 首帧延迟换取长回复无停顿；首帧仍满足 <3s（2.1–2.9s）。

### 3.3 公共 WS 与前端

- 后端转发无缓冲/合批；M9 发送侧单 tick 最多 3 帧（2×0x02+1×0x03），40ms 节拍；公共公网到达仍可能成簇（Cloudflare/隧道），前端 80ms 缓冲 + stale 策略可吸收普通 jitter；极端 400–700ms 网络簇属传输侧，需前端降级/更大缓冲，不是 bridge 生成停顿。
- 音频内容/时间戳/帧格式保持不变：`audio_bytes==video_frames*1280`、`duration==frames*40`、时间戳递增、JPEG 512×512。

### 3.4 VAD 实测（当前 M9 版本）

| 测试 | 结果 |
| --- | --- |
| 20ms 单帧高声 RMS + 800ms 静音 | 无 `reply.start`（被 MIN_SPEECH_MS=160 拒绝） |
| 120ms 连续语音 + 800ms 静音 | 无 `reply.start`（仍 <160ms） |
| 200ms 连续语音 + 800ms 静音 | 触发 `reply.start`（1022.6ms after 发送结束）；日志 `trigger_reason=vad, speech_ms=200, collected_ms=1040, avg_rms=4949.3, speech_frames=10, reply_id=..., since_last_done_ms=null, cooldown_drops=0` |
| 打断后 500ms 内发送 25 帧回声（240ms tone+silence） | 无新 `reply.start`；之后日志 `cooldown_drops=25`（帧被丢弃，VAD 状态重置） |
| 冷却结束后 200ms 语音 + 静音 | 触发新 `reply.start`；日志 `since_last_done_ms=3365.4, cooldown_drops=25` |
| 正常 `reply.done` 后立即发送回声 25 帧 | 无自动 `reply.start`（`echo_in_cooldown_event=False`）；冷却后语音正常触发 `reply_id` 新轮，日志 `since_last_done_ms=2628.8, cooldown_drops=25` |

日志确认：无 `reply_id` 重复、无单轮多次 `reply.start`；正常语音仍按 160ms 最小语音 + 700ms 静音触发。

## 4. 限制与后续

1. 预缓冲 1 slice 使首帧延迟增加约 0.77–0.79s（当前 2.1–2.9s，仍满足 <3s 目标）；如更重视首帧可改为 `PREBUFFER_SLICES` 可配置/自适应（首次可 0.5 slice）。
2. 公网到达簇（Cloudflare/隧道）仍存在（Muse-back 实测 p95 81ms/max 746ms），bridge 已平滑发送侧；前端 stale-drop/抖动缓冲与可选 JPEG quality 降低（当前 85）仍是公网体验的后续优化项。
3. `COOLDOWN_S=0.5`/`MIN_SPEECH_MS=160` 目前为代码常量；如需按环境调节可接环境变量（不改变 WS 契约）。
4. `turn-mp4` 批处理路径未改；`_err` 修复为错误码正确性修复，需在后续 PR 审核中确认。
5. 同 persona 跨 session 的 omni context 复用会延续上下文（同用户名下）；不同 persona 并发仍争用单一 omni context（M8 限制保留）。

## 5. 复现

- 复现脚本：`tests/m8_stream_bench.py --paced --turns 1`（slice/ticks/audio_order）；VAD 行为用 node-3 WS 测试脚本（20/120/200ms、cooldown 声学/回声、reply.done 后回声）验证；日志 `$DATA/Muse/logs/bridge.log` 关键字 `m8.profile`（stage=`vad_trigger` / `ws_turn_producer` / `ws_turn_sender`）。
- node-3 bridge 已重启为 M9 版本并保持运行；本机/阿里云 18091/18092 均 200。

## 6. P0 修复：媒体时间戳连续性（M9-02-fix）

- 问题：Muse-back 公网长回复 e2e（会话/回复 ID 已脱敏，106.56s 音频/5328 0x02 帧）发现 `audio_timestamp_step_ok=false`。查 node-3 日志该轮 `ws_turn_sender`：`late_resyncs=1 / underruns=1`（tick max 74.2ms、jitter max 34.2ms），触发了旧逻辑 `if tick > wall_next+0.025: ts_next=max(ts_next, now_ms)`，把媒体时间戳向前跳一次，导致相邻 0x02 不再都是 +20ms。
- 修复（`app.py` sender）：
  - **彻底移除媒体时间戳重锚**：`ts_next` 初始化后只做 `ts_next += 40`（每个 40ms tick）；每个 tick 严格发送 `0x02 ts`、`0x02 ts+20`、`0x03 ts+30`，下一 tick `ts+40`，0x02 相邻时间戳恒为 +20ms、0x03 视频 ts 严格递增，不因迟到/抖动/预缓冲/发送暂停改动。
  - `late_resyncs` 仅作为“tick 晚于 wall_next+25ms”的调度统计/日志（用于观察调度抖动）；不再修改 `ts_next` 或 `wall_next`。晚醒时固定 `wall_next +=0.04` 调度自然形成追赶节拍（不丢帧、不跳时间戳），前端自适应 jitter buffer/环形缓冲吸收发送侧突发。
  - `audio_duration_ms` 继续由实际发送帧数计算（`frames*40`，每 0x02 帧对应 20ms，`duration == frames*20`）。
- 验证：
  - 部署后长回复 84 slices / 2016 帧（80.64s 音频）观测：`late_resyncs=0`、`underrun_waits=0`、`tick p95=41.5ms / max=54.7ms`、jitter p95=3.8ms/max=14.7ms；时间戳由代码结构保证连续。
  - `tests/m8_stream_bench.py` 增加 `audio_ts_step_bad` 断言：逐个 0x02 检查相邻 timestamp 必须 +20，`ok` 条件要求 `audio_ts_step_bad==0`；并用 `audio_bytes==video_frames*1280`、`audio_duration_ms==video_frames*40`、`audio_order_match`（WAV 数字序逐字节）共同校验。
  - 2026-12-31 20:00 UTC+8 后 node-3 bridge PID 25304 运行修复版（health ready=200），无后续重启计划；已通知 Muse-back 立即复跑公网长回复（115s 级）确认 `audio_timestamp_step_ok=true`、仅 1 次 `reply.start`。
