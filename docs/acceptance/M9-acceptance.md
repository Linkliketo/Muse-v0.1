# M9 验收记录（实时流式稳定性：消除断续与自触发多轮）

- 验收人：Muse-captain
- 日期：2026-12-31
- 结论：**M9 通过并已上线**（实时语音直通连续性与防自触发修复）

## 问题根因（定量）

1. **语音断续卡壳**：
   - 生产侧：slice=24 帧=0.96s 音频，生成中位 770ms + 水印/JPEG 流水线后净余量仅约 190ms；TTS wav 偶发 1.5s 间隔，公网成簇 max 417–746ms → 缓冲断粮。
   - 前端播放：每 20ms 建一个 `AudioBufferSourceNode`，任一帧迟到（>35ms）即 `stopAllAudio()` 硬切已排队音频；lead 350ms < 公网 max 746ms。
2. **无人说话自动连续多轮**：AI 说话期间前端仍持续上行 0x01，TTS 回采/噪声满足 VAD（单帧 RMS>350 即触发、无最短语音、done 后无冷却）→ 自触发回环。

## 修复与实测

- **Muse-front**（bcdb52c + 35ee11c）：
  - AudioWorklet 连续环形缓冲（12s ring，ScriptProcessor 回退），帧持续 push，不再每帧建 source、不因小迟硬切；自适应 lead 初始 550ms、underrun 升至 800ms（8ms fade-in）、稳定 8s 后每 1s 降 50ms；`clock.shiftCtx` 保持视频主时钟；underrun 统计。
  - 半双工上行门闸：仅检测到用户语音（`clientSpeechSeenRef`）后静音 ≥700ms/1000ms 或收到 `reply.start` 才关门（丢弃 0x01、清静音累计）；未说话前纯静音不关门；`reply.done` 后等缓冲排空（≤2.5s）+350ms 回音保护再恢复监听；打断/错误/停麦/卸载均解锁并可重试；开始监听前 `prime()+silence()`；麦克风 `echoCancellation/noiseSuppression/autoGainControl` 保持。
  - P2：16k 采样率失败回退设备采样率 + 线性重采样、`markReplyDone` 防虚报 underrun、`waitForDrained` 计入 pendingAudio。
  - 验证：tsc 0、Vitest 15 文件/65 通过、build、m3 smoke（两场景半双工/成簇滞后/打断）PASS。
- **Muse-model**（33a5d04，node-3 PID 80486，v0.4.0）：
  - 发送前预缓冲 1 个 slice（等第 2 slice 或 done 再开播，prebuffer_wait ~768–785ms）；JPEG 线程池 2→4（p50 68.5ms）；水印向量化 16.6ms/slice；sender 迟到 60→25ms 重锚不补发；tick/underrun/prebuffer/TTS 到达间隔日志。
  - 长回复 65 slices/1560 帧：slice p50 763ms/p95 777/max 786；underruns=0/late_resyncs=0/underrun_waits=0；tick p50 40.2/p95 41.6/max 58.7ms；jitter p95 4.0/max 23.3ms（改造前 pause max 542.6ms）。
  - VAD：MIN_SPEECH_MS=160ms + 最小平均能量，`reply.done/interrupted/error` 后 500ms cooldown；cooldown 内回声 25 帧被丢弃无自动回复；日志 vad_trigger reason/speech_ms/avg_rms/since_last_done_ms。
- **Muse-back**（03f85b6，已部署 18100）：
  - reply 活动期间后端丢弃客户端 0x01（不进 bridge，防回声积压）；重复/已见 `reply.start` 忽略并 warn；日志含 reply_id/dropped_uplink_frames；test_realtime_ws 8 passed、全量 155 passed。
  - 长回复连续性 e2e：直连 65.28s 音频 3264a/1632v；公网 62.4s 音频 3120a/1560v、272 簇、median 0/p95 81.2/max 746.3ms、首帧 2.114s、仅 1 次 `reply.start`、音频时间戳逐帧 +20ms 连续、duration==frames*20、RMS 2401–2482、JPEG 全 512×512；公网打断 708.8ms、0 后续帧、无 done。

## 部署与状态

- 线上 `https://sentiluna.linkling.cn` 部署 `assets/index-CYR-eEtz.js` + `index-CeDIjVkv.css`（35ee11c 构建）；首页 200、`/api/v1/health` 200。
- 服务器后端 03f85b6（active 18100）；node-3 bridge 33a5d04（PID 80486，ready=200）；阿里云 18091/18092 均 200。
- GitHub `main` 已同步（55794c5）。

## 遗留（P2，不阻塞）

- 前端部署后线上浏览器复测；短语音 <160ms 前端提示阈值与模型对齐；模型早期错误路径 cooldown；报告 session/reply id 脱敏；隧道 keepalive/健康暴露。

## 追加：前端 P2 修复（f8d27a1）

- 短语音/点击噪声最小连续语音 160ms 才置 `clientSpeechSeenRef`（<160ms blip 不关门不进入生成中，与模型 MIN_SPEECH_MS 对齐）；m3 smoke 增加短 blip 回归断言；`waitForDrained` 定时器清理。
- 线上已部署 `assets/index-HgEO0MF3.js` + `index-CeDIjVkv.css`（commit f8d27a1 构建产物）；tsc 0、Vitest 65、build、m3 smoke 全通过。

## 追加：公网长回复时间戳连续性最终修复（457fcc5）

- 发现：公网抖动下 bridge sender 旧 `ts_next=max(ts_next, now_ms)` 会跳媒体时间戳，导致 `audio_timestamp_step_ok=false`（106.56s 长回复）。
- 修复（Muse-model 457fcc5，node-3 PID 25304 部署）：彻底移除媒体时间戳重锚，`ts_next` 严格 +40/tick（0x02 每帧 +20、0x03=+30）；`late_resyncs` 仅计数不跳 ts；`m8_stream_bench` 增加 `audio_ts_step_bad` 断言。
- 最终公网复测（Muse-back 0baa3d3）：session cba86deb…，80.64s 音频 4032 audio/2016 video、仅 1 次 `reply.start`、首帧 after reply.start 2.028s、`audio_step_min/max=20/20ms anomalies=[] audio_timestamp_step_ok=true`、duration==frames*20、JPEG 全 512×512 异常 0、339 簇 p95 74.4ms/max 837.3ms、打断 874.2ms≤1s/0 后续帧/无 done、usage 正确、close 0.636s。
- 叠加验证：服务器直连 115.2s 长回复 PASS（仅 1 次 reply.start、p95 39.6ms、打断 57ms）；公网两轮正常对话 + cooldown PASS（回声 20 帧 0.62s 无自动 `reply.start`；两轮各 1 次；usage +2）。
