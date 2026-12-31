# MUSE-M8-01 报告：实时语音通话延迟剖析与流式改造

- 任务：`MUSE-M8-01`（Muse-captain -> Muse-model）
- 范围：`gpu_workers/`（`services/session_bridge/`、`tests/m8_stream_bench.py`、本报告）
- 目标：解决“实时语音无法真正实时”；保持 `internal-model-api` v0.3-M3 契约与现有 `turn-mp4` 不变。
- 结果摘要：
  - create 从 **4.9–5.4s 降到 0.09–0.23s**（新 persona 0.16–0.23s；同 persona 缓存命中 0.09–0.16s；FlashHead 肖像 prepare 命中 1ms，omni init 后台化/同 persona 复用）。
  - 真实语速 WS 首帧：**1.04s / 0.76s**（相对 `reply.start`，两轮），相对说话结束 **1.84s / 1.56s**；整轮总时长 ≈ 首帧 + 音频时长（9.6s 音频约 10.6s；改造前同等 8.6s 音频约 18.6s）。
  - FlashHead 逐 slice（24 帧）生成中位数 **770ms**（32 slice 样本，687.6–797.8ms）；水印中位数 **18.9ms/slice**；JPEG 中位数 **89.5ms/slice**（2 线程池，在独立编码线程中与下一 slice 生成重叠）；tick 发送 40ms 节拍，实测 underruns=0。
  - 修复了 M3 WS 下行音频切片偏移问题（原 `i*640` 字节导致 20ms 重复；现每 40ms 消费 1280 字节，`audio_bytes == video_frames*1280`）。
  - `turn-mp4` 保留并实测 200；打断仍满足 `reply.interrupted` 立即返回、之后 0 帧、无 `reply.done`。

## 1. 改造前 profile（基线）

基线来自节点历史日志与 M3/M7 实测（改造前未内置统一 profile 打点，以下为日志阶段值/端到端实测）：

| 阶段 | 改造前实测 | 来源 |
| --- | --- | --- |
| create 总耗时 | 4.87–5.42s（`POST /v1/sessions`） | M7 `ws_smoke` / M3 实测 |
| create：ref 转码/截断 | ~0.06–0.08s | bridge 日志/阶段对照 |
| create：FlashHead 肖像 prepare | 0.05–0.08s | bridge 日志 `portrait latent cached ... in 0.05–0.08s` |
| create：omni_init（模型加载）+ prefill ref | **~4.7–5.3s** + 0.18s | 日志：`omni_init` HTTP 返回 5.3s 后立刻 `prefill` 0.18s |
| turn：用户音频 prefill | 6s 音频约 0.2s（1s/块，6 块） | 估算/日志 |
| turn：decode + TTS | decode 2.7s 左右；`wait_for_tts` 等 `generation_done.flag`（0.25s 轮询） | `omni.log` T2W 首响 0.5–1.1s，整轮 TTS 2–3s |
| turn：FlashHead 整轮生成 | 96 帧 4.77s（4 slice，~1.19s/slice）；120 帧 6.05s；360 帧 10.2s | bridge 日志 `turn generated ... gen_ms` |
| turn：水印 | 逐帧 PIL `Image.fromarray`+`ImageDraw`（改造前未单独计时） | 代码路径 |
| turn：JPEG 编码 | 整轮结束后 `_encode_jpegs` 串行编码全部帧（未单独计时） | 代码路径 |
| turn：WS 下行 | 等整轮生成+编码完才开始 40ms tick；M3 e2e：首音频 9.78s after reply.start，总 18.56s（8.64s 音频）；M7：首音频 13.1s，总 24.8s（11.52s 音频） | `backend/reports/M3-integration.md`、`M7-model` 实测 |

基线瓶颈与 captain 定位一致：整轮串行批处理（prefill→decode→等 TTS 全量→整轮 FlashHead→整轮 JPEG→再节拍回放）；create 每次 `omni_init` 重载模型约 5s；WS 首帧=整轮生成时长。

## 2. 改造内容

### 2.1 persona/session 级缓存与 create 快路径

- **FlashHead 肖像潜变量缓存**：`flashhead_engine.prepare_session(worker, portrait_path, cache_key)` 以
  `persona_profile_id + sha256(portrait_bytes)` 缓存 `cond_image_dict/cond_image_tensor_dict/ref_img_latent_dict/person_name`；
  同一 persona（同肖像）后续 session 直接复用缓存，cache hit 时 prepare 0.0004–0.001s（原 0.05–0.08s）。
- **omni init 后台化**：`POST /v1/sessions` 只做文件接收、ffmpeg 转 16k/截断 15s、FlashHead 肖像 prepare（缓存命中 1ms），
  即返回 200；`omni_client.init_context`（约 4.9–5.2s）放到后台线程执行，`SessionState.omni_ready_event` 供首次 turn 等待。
- **omni context 复用**：`omni_lock` 串行化 context 切换；若当前 omni context 的 `active_context_key`（persona+ref hash）与
  新 session 相同，直接复用（`reused_context=true`，不重新 `omni_init`）；不同 persona 才重建。首次 turn 通过
  `_wait_omni_ready` 等待后台初始化完成，用户说话期间与 init 并行。
- **不占 create 锁**：后台 init 只拿 `omni_lock`，不拿 `op_lock`，因此创建新 session 不再被 5s init 阻塞（第二个 create 也能在 ~0.1–0.2s 返回）。

### 2.2 逐 slice 流式 WS 下发（保持 v0.3-M3 契约）

- **SSE 文本流**：`OmniClient.decode_stream(debug_dir, on_text)` 在 SSE 读到 content 时回调；WS 立即发送
  `reply.text_delta`（保留最后一个 token 作为 `is_final=true`，无文本时发空 delta final，与原契约兼容）。
- **TTS wav 增量观测**：后台 watcher 以 15ms 间隔扫描 `omni_out/round_*/tts_wav/wav_*.wav`，用 44 字节 canonical WAV
  头中的 data size 判断文件写完后再读（避免读到半文件）；每个 wav 重采样到 16k 后进入 PCM 缓冲。
- **按 slice 喂 FlashHead**：`FlashHeadEngine.start_generation()` 重置流式状态（audio deque、generator seed、
  `latent_motion_frames`）；`generate_slice(slice_audio)` 以 15360 采样（24 帧 = 0.96s 音频）为单位生成 24 帧，
  保持与整轮 `generate_frames` 相同的连续状态机；音频缓冲攒满一个 slice 即生成，不等整轮 TTS 完成。
- **三级流水线**：
  1. 生成线程（TTS watcher + FlashHead `generate_slice`）；
  2. 独立编码线程（向量化水印 + `ThreadPoolExecutor(max_workers=2)` JPEG 编码），与下一 slice 的 GPU 生成重叠；
  3. asyncio 发送协程：收到一个 slice 的音频字节与 JPEG 列表后立即按 40ms tick 下发 `2×0x02(640B) + 1×0x03(JPEG)`。
- **时间戳/欠载策略**：时间戳相对 `session.ready`，保持 `audio ts, ts+20; video ts+30` 严格递增；正常按 40ms 节拍发送，
  若某 slice 迟到（>60ms 带内欠载），下一 tick 的 `ts_audio` 对齐到当前会话时钟（允许相邻 tick 间出现 >40ms 的间隔），
  避免前端音频/视频时钟错位；当前实测 underruns=0，时间戳完全连续 40ms（`gaps_gt_40=0`）。
- **修复音频切片偏移**：原 M3 代码每个视频帧仅前进 640 字节（20ms），导致相邻 20ms 音频块重复；现每视频帧消费
  `1280B = 640 samples(40ms) = 两段 640B 0x02`，并校验 `audio_bytes == video_frames*1280` 与
  `reply.done.audio_duration_ms == video_frames*40`。
- **打断/断线**：保持 `send_lock` 原子 tick；`session.interrupt` 立即发 `reply.interrupted` 并停止发送；后台 producer 在
  `finally` 中 drain 当前 omni decode/TTS 并 `finish_turn` 后才释放 `op_lock`，保证上下文一致。

### 2.3 水印与 JPEG 关键路径优化

- **水印向量化**：首次按帧尺寸用 PIL 渲染一次 `AI GENERATED` 黑底白字 RGBA overlay 并缓存裁剪区域（bbox、RGB、alpha），
  之后对每帧只对 bbox 区域做 numpy 混合（取代每帧新建 PIL 图像/绘制/转回数组）。单 slice（24 帧）耗时中位数 18.9ms（9.9–32.2ms）。
- **JPEG 编码移出关键路径**：独立 encoder 线程消费 `(audio_bytes, frames)`，调用 2 线程 `ThreadPoolExecutor` 编码 24 张
  JPEG（quality 85），中位数 89.5ms/slice（62.7–105.8ms），与 GPU 下一 slice 生成和 asyncio 发送重叠；首 slice 需等一次编码
  （约 0.09–0.11s）后才开始首帧发送。

## 3. 改造后 profile 与实测（中位数/关键值）

打点日志位于 node-3 `$DATA/Muse/logs/bridge.log`，关键字 `m8.profile`；benchmark 脚本：`gpu_workers/tests/m8_stream_bench.py`
（真实 20ms 语速推流，`--paced --turns 2 --second-session`）；另有 `tests/ws_smoke.py` 突发流/打断测试。

### 3.1 create（缓存/后台 init）

| 指标 | 实测（多次样本） |
| --- | --- |
| create 总耗时 | **0.088–0.225s**（新 persona 0.157–0.225s；同 persona 0.088–0.155s） |
| ref_convert_ms（ffmpeg 16k+截断） | 55–81ms |
| FlashHead prepare（首次 / 缓存命中） | 46–75ms / **0.4–1ms** |
| 后台 omni_init（新 context） | 4.7–5.2s（不阻塞 create） |
| 同 persona context 复用 | `reused_context=true`，无模型重载（等待首 context 完成后 ~0ms） |
| 改造前 create | 4.87–5.42s |

### 3.2 WS 真实语速两轮（paced，2 turns + 同 persona 第二 session）

- 第二 session 创建 0.155s（肖像缓存命中 1ms）；omni context 复用（`reused_context=true`）。
- 第一轮（用户 6.0s 语音 + 0.8s 静音；VAD 触发后 reply.start 即时）：

| 指标 | 实测 |
| --- | --- |
| speech_sent_ms / reply_start_ms | 6020ms / 6821ms |
| first_audio_ms（session.ready 起） | 7862ms；**after reply.start = 1040ms**；**after speech end = 1841ms** |
| first_video_ms / 首帧延迟 | 同 tick ≈7963ms（after reply.start ≈1.04s） |
| prefill_ms | 212ms |
| first_wav_ms | 919ms（decode 开始到首 wav 可读） |
| first_slice_gen_done_ms | 1828ms（相对 producer 开始；含 prefill+首 wav+首 slice 生成，首帧发送前再经 ~0.1s 编码） |
| slice 数 / 帧数 | 10 slices / 240 frames（9.6s 音频） |
| slice_gen_ms | [724, 761, 773, 777, 767, 688, 798, 762, 761, 740] ms（中位 762ms） |
| watermark_ms / slice | 中位 17.9ms |
| jpeg_ms / slice | 中位 89.8ms（2 线程） |
| tick / 总时长 | underruns=0；首帧 1.04s + 9.6s 音频 → 整轮 17.46s（session.ready 起），`reply.done` 音频时长 9600ms 一致 |

- 第二轮（同一 session 连续对话，omni context 复用；用户 6.0s 语音）：

| 指标 | 实测 |
| --- | --- |
| reply_start_ms | 24285ms |
| first_audio after reply.start / after speech | **763ms / 1564ms** |
| frames / audio_duration | 288 frames（11.52s） |
| prefill_ms / first_wav_ms / first_slice_gen_done_ms | 217ms / 859ms / 1580ms |
| slice_gen_ms | [721, 698, 769, 782, 698, 789, 776, 785, 782, 782, 776, 794] ms（中位 779ms） |
| 总时长 | 首帧 0.76s + 11.52s 音频 ≈ 12.28s（session.ready 起 36.57s），0 underruns |

- **32 个 slice 汇总**：生成中位 **770.2ms**（均值 757.9，范围 687.6–797.8ms）；水印中位 **18.9ms**（均值 18.7，9.9–32.2ms）；JPEG 中位 **89.5ms**（均值 90.4，62.7–105.8ms）。
- 校验：两轮均 `audio_frames == 2*video_frames`、`audio_bytes == video_frames*1280`、`audio_duration_ms == video_frames*40`、`timestamps_monotonic=true`、`gaps_gt_40=0`、`jpeg_ok == video_frames`、`text_final=true`。

### 3.3 突发流与打断（`tests/ws_smoke.py`，同一 bridge 版本）

- create 0.26s；WS `session.ready` 后立即突发音频（VAD 立刻触发），首次等到后台 omni init 完成：
  `reply.start` 5062ms、`first_audio` 6965ms（首次等待 init，之后流式首帧 **1.90s after reply.start**）；240 frames/9.6s 音频；
  `slice_ms` 中位 770ms，水印 10–25ms，JPEG ~89ms；总耗时 16.5s（session.ready 起）。
- 第二轮打断：`reply.start` 后收到 4 个二进制帧即发送 `session.interrupt`；`interrupt_to_interrupted_ms=5.8ms`、同 reply_id、
  `frames_after_interrupt=0`、`done_after_interrupt=false`。
- 对比改造前：M3 e2e（8.64s 音频）首音频 9.78s after reply.start、总 18.56s；M7（11.52s 音频）首音频 13.1s、总 24.8s；
  改造后 9.6s 音频首帧 0.76–1.04s、总约 10.6s after reply.start。**create 23–50x 降低，首帧 8–12x 降低，总时长从生成+回放串行变为接近实时（首帧+音频时长）。**

### 3.4 `turn-mp4` 保留与 profile（HTTP 批处理路径）

- `POST /v1/sessions`（新 persona）→ 200；立即 `POST .../turn-mp4` 200；回复文本正常。
- 408 帧 batch profile：`prefill_ms=187`、`decode_ms=2696`、`wait_tts_ms=1282`、`resample_ms=45`、
  `generate_ms=11872`（17 slices，单 slice 663–743ms，中位 ~681ms）、`watermark_ms=248`（优化后向量化）、`total_ms=16334`。
- `turn-mp4` 仍保持原有整轮生成+MP4 封装语义，未改响应字段。

## 4. 限制与后续建议

1. **首 session/新 persona 的 omni init** 仍需约 4.7–5.2s，已后台化并在用户说话期间并行；若用户说话不足 ~5s（或测试脚本突发音频立即触发），
   首轮 `reply.start`/首帧会等待剩余 init（突发测试约 5s + 流式 1.9s）。后续可在引擎层增加“仅重置 KV/重填 system prompt”的轻量接口，
   把 context 切换从 5s 降到 <0.5s。
2. **单 omni context 并发竞争**：bridge 只有一个全局 omni context；不同 persona 的并发 session 会互相触发 `omni_reinit`（约 4.8s，位于 turn 内）。
   同一 persona（同 ref hash）已复用 context；同一用户通常单路，因此当前可用；多用户并发需独立 omni 实例/多 context 池。
   另外同 persona 跨 session 复用会延续对话历史（同一用户名下，无跨用户泄漏；滑动窗口会裁剪）。
3. **FlashHead slice 余量**：单 slice ~0.77s vs 实时 0.96s，余量约 0.19s；高负载/其他任务占 GPU1 时可能欠载，此时 sender 会插入时间戳间隔并
   重新对齐，需前端容忍（M7 的 stale-drop 策略在公网大抖动下仍可能丢帧，属前端/公网问题）。
4. `turn-mp4` 批处理路径未流式化（本次只要求不破坏）；后续可复用同一 streaming producer 输出 MP4 或在低延迟场景改为逐 slice 生成。
5. 未启用 `torch.compile`（FlashHead 仍 eager）以保持兼容；JPEG quality 仍为 85，如需降低公网码率可后续调 70–75 并做画质对比。

## 5. 复现与交付

- 代码：`gpu_workers/services/session_bridge/{app.py,flashhead_engine.py,omni_client.py}`；测试：`gpu_workers/tests/m8_stream_bench.py`。
- 复现：
  - `python tests/m8_stream_bench.py --paced --turns 2 --second-session --json-out ...`
  - `python tests/ws_smoke.py`（突发流 + 打断）
  - `grep "m8.profile" $DATA/Muse/logs/bridge.log`
- node-3 bridge 已重启为上述代码并保持运行；`turn-mp4`、WS 契约、打断与临时目录清理均保持。
