# MUSE-M10-03 实时播放卡顿 Benchmark 报告

- 任务：`MUSE-M10-03`
- 方法：Playwright + 伪麦克风（合成 Chinese TTS 10.1s 长提问，SAPI Huihui，普通语音音量）+ 真实公网 WS（同源反代本地当前前端源码 → 生产后端/公网 `wss://sentiluna.linkling.cn` 链路）；同一连接连续 2 轮长回复；使用既有已授权演示底档（占位肖像，输出仍为有效 512×512 JPEG 视频帧，可测绘制节奏）。
- 指标来源：页面注入的 WebSocket 帧到达时间（`performance.now()`）、`CanvasRenderingContext2D.drawImage` 调用时间、前端 `RealtimePlayback.getDiagnostics()` 事件时间线（start/underrun/resumed/drained/lead 变化）、`AudioWorkletProcessor` 实际 underrun 事件（= 缓冲欠载插入静音次数）。
- 说明：本次仅新增只读诊断对象 `window.__sentilunaPlayback.getDiagnostics()` 与事件日志（不改变默认播放行为）；脚本未入库，原始 JSON 本地留存。

## 1. 结果总览

| 指标 | Round 1 | Round 2 |
| --- | --- | --- |
| 提问音频时长 | 10.1s | 10.1s |
| `reply.start`（相对开播提问） | 10.65s | 10.51s |
| `reply.done`（相对开播提问） | 54.00s | 56.83s |
| 回复音频时长（0x02 帧数 × 20ms） | 2016 帧 ≈40.3s | 2160 帧 ≈43.2s |
| 回复视频帧（0x03） | 1008 帧 | 1080 帧 |
| 回复文本长度（页面 innerText 字符） | 484 | 717 |
| 0x02 到达间隔 p50 / p95 / max | 0.7ms / 113.6ms / 896.5ms | 0.5ms / 120.5ms / 829.8ms |
| 0x02 簇间隔 >200ms 次数 | 69 | 82 |
| 0x02 平均到达间隔 | 19.9ms | 20.3ms |
| 0x03 到达间隔 p50 / p95 / max | 2.5ms / 268.9ms / 896.8ms | 1.1ms / 289.3ms / 830.0ms |
| `underrunCount`（累计/本轮新增） | 2 / 2 | 3 / +1 |
| 实际音频断点（underrun 插入静音次数，本轮） | 2 | 1 |
| 插入静音总时长（resumed gap 累加，本轮） | 1344ms（≈664ms + 680ms） | 888ms（累计合计 2232ms） |
| `maxBufferLagMs`（累计最大迟到滞后） | 306ms | 306ms |
| `lateAudioFrames`（累计/本轮末） | 33 | 53 |
| `pushedAudioFrames`（累计） | 2016 | 4176 |
| 视频绘制调用次数 | 963 | 1076 |
| 视频绘制间隔 p50 / p95 / max | 34.3ms / 51.6ms / 910.4ms | 34.1ms / 50.8ms / 13567.6ms* |
| `droppedVideoFrames`（累计） | 46 | 52 |
| 本轮末 `currentLeadMs` | 550ms | 550ms |

\* Round 2 的 13.6s max 为两轮之间的提问/静默空闲间隔（Round 2 slice 起点早于首帧到达），非回复播放中的绘制卡顿；流式播放中位/95 分位绘制间隔仍为 ~34ms / ~51ms（≈29fps / 20fps 下限）。Round 1 的 910ms max 与首次 underrun 时段重合。

## 2. lead 动态与 underrun 时间线

### Round 1（40.3s 音频）
- `start`: lead **550ms**（首帧入队锚定）。
- +1.83s：首次缓冲排空 → `underrun` #1；lead **550→800ms**，进入 rebuffer；+2.53s `resumed`（gap ≈664ms）。
- 之后稳定按 **每 ~1s 回落 50ms**：800（1.84s）→ 750（2.85s）→ 700（3.90s）→ 650（4.99s）→ 600（5.99s）→ 550（7.22s）。
- +14.17s：第二次缓冲排空 → `underrun` #2；lead **550→800ms**，+14.29s `resumed`（gap ≈65ms；但本轮 resumed 累计上报 gap 680ms，含 rebuffer 判断量子）。
- 之后 800→750→700→650→600→550（约 1s/步），直到回复结束无新增 underrun。

### Round 2（43.2s 音频）
- `start`: lead **550ms**。
- +2.11s：首次缓冲排空 → `underrun` #1（本轮唯一一次）；lead **550→800ms**；+3.01s `resumed`（gap ≈888ms）。
- 稳定回落：800→750→700→650→600→550（约每 1s 一步，7.76s 回到 550ms）。
- 后续 ~36s 虽仍有公网成簇到达（p95 120ms / max 830ms / >200ms 簇 82 次），缓冲区未再排空。

### 说明
- Round 1 的 `drained` 在 +1.83s/+14.17s 出现，对应流式开始阶段的瞬时排空；`resumed` gap 与 `totalUnderrunGapMs` 一致（R1 累计 1344ms，R2 累计 2232ms）。
- 2 轮共 3 次音频断点（插入静音）：Round 1 在 ~1.83s 与 ~14.17s（第 2 次 resumed 上报 gap 仅约 65ms 的短欠载），Round 2 在 ~2.11s；Round 2 之后 ~36s 及 Round 1 后半段均无新增断点。
- 播放期间无 `reset`/`stopAllAudio` 硬切（连续 AudioWorklet 环形缓冲；`pushedAudioFrames` 与接收音频帧数完全一致：2016/2016、2160/2160）。
- 无页面错误；控制台错误仅来自连接阶段共享 bridge 的瞬时 503（重试后连接成功）。

## 3. 卡顿主因判断

- **主因在公网到达抖动（上游突发/成簇），而非前端解码或每帧调度**：
  - 0x02 到达间隔 p50 仅 0.5–0.7ms（同簇内几乎同时到达），但 p95 达 114–120ms，max 达 830–896ms，整轮 >200ms 的大簇间隔有 69–82 次；而媒体时间戳本身连续（每 20ms 一帧，pushed 数与帧数一致）。
  - 前端连续 AudioWorklet 环形缓冲已消除旧的「每 20ms 一个 AudioBufferSource + 迟到 stopAllAudio 硬切」问题；视频绘制在回复主体保持 p50≈34ms（目标 40ms）且仅少数被 underrun 影响的间隔拉长。
  - 剩余 3 次断点（总计插入静音 ~2.23s / 83.5s 音频，≈2.7%）集中在每轮前半段（R1 ~1.8s/14.2s，R2 ~2.1s）；之后 550ms lead 足以吸收公网持续突发。
- **可优化方向（非 bug）**：
  - 首次入队 lead 可从 550ms 临时提升到 800ms，或首 3–5s 不快速回落，可覆盖启动阶段排空；当前衰减每 1s -50ms 使 lead 在 7s 内回到 550ms，但后续长回复基本无新增 underrun（R1 14.2s 有一次极短欠载），说明 550ms 对稳态大体足够。
  - 若要进一步降低启动断点，可结合 Muse-back 流式首 slice 的 pacing 确认是否首段 sparse；前端侧可考虑首轮 `rebuffer` 目标保持 800ms 到流稳定（如 10s）后再回落。
- **视频**：`droppedVideoFrames` 46/52 为按音频主时钟丢弃的过期/被覆盖帧（防堆积），画布仍持续按最新到期帧更新；未观察到因 stale 丢弃导致的停帧。
- **结论**：M9 连续播放架构下，用户感知的断续主因是公网成簇到达抖动；在 550ms→800ms 自适应缓冲下，2 轮 83.5s 音频仅出现 3 次欠载（总插入静音 ~2.23s，约 2.7%），且集中在每轮前半段（0.66–0.89s 级别）；长回复主体稳定。建议后续按需提高启动期缓冲或由模型/传输侧平滑首段切片。

## 4. 诊断入口

- `RealtimePlayback.getDiagnostics()` 返回：
  `underrunCount`、`maxBufferLagMs`、`lateAudioFrames`、`currentLeadMs`、`pushedAudioFrames`、`drawnVideoFrames`、`droppedVideoFrames`、`totalUnderrunGapMs`、`events`（`start/underrun/resumed/drained/lead/reset`，带 `performance.now()` 时间戳）。
- Studio 初始化播放器时挂载只读对象 `window.__sentilunaPlayback`，不影响默认行为；测试/线上排查可在控制台调用 `__sentilunaPlayback.getDiagnostics()`。
