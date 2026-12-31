# MUSE-M9-01 交付报告：实时半双工上行门闸 + 连续平滑音频播放（AudioWorklet 环形缓冲）

- 任务：`MUSE-M9-01`
- 修改范围：仅 `frontend/`
- 关联：Muse-back `backend/reports/M9-realtime-continuity.md`（公网 272 簇 p95 81.2ms / max 746.3ms；直连 34 slices max 542.6ms）

## 1. 修复 A：半双工上行门闸（阻断自动连续多轮）

- 根因：AI 回复/thinking 期间麦克风仍持续上行 0x01，播放回声/环境噪声触发 bridge VAD；`reply.done` 后缓冲尾音仍在播且立即恢复上行，尾音+静音再次触发 VAD，形成自动多轮。
- 实现（`src/pages/StudioPage.tsx`）：
  - `halfDuplexGatedRef`：静音累计 ≥700ms 进入「生成中…」等待；≥1000ms（保证 bridge 收到 ≥700ms 静音）或收到 `reply.start` 后关闭上行——`onFrame` 直接丢弃 0x01 并清零静音累计。
  - `reply.done`：保持门闸关闭，调用 `RealtimePlayback.waitForDrained(2500)` 等待当前回复缓冲音排空，再延迟 350ms 回音保护窗口后自动恢复监听（仅当麦克风仍 active 且已 ready）；`reply.interrupted`、`error`、停止麦克风、重置连接/卸载均解除门闸并清理定时器；使用 token 防止旧定时器误解锁。
  - `handleInterrupt` 点击后保持门闸，仍立即发送 `session.interrupt{reason:'user_barge_in'}`；服务端 `reply.interrupted` 后解除。
  - 开始监听前：`playback.prime(); playback.silence();` 停止并重置播放缓冲、静音 gain；原有 `audio/video` 元素暂停保留。
  - 麦克风约束保持 `echoCancellation: true, noiseSuppression: true, autoGainControl: true`（`RealtimeMicCapture` 未改）。
- 测试：`m3_realtime_smoke.py` 新增 `run_half_duplex_flow`：保持麦克风采集，`reply.start` 后 550ms 内服务端 0x01 帧数不变；`reply.done` 后自动恢复出现新 0x01 帧，PASS。

## 2. 修复 B：连续平滑音频播放（消除断续卡壳）

- 根因：每个 20ms PCM 帧一个 `AudioBufferSourceNode`，迟到帧触发 `stopAllAudio()` 重锚定硬切已排队/正在播的声音；350ms lead 小于公网成簇 max ~420–746ms；造成卡顿/断音。
- 实现（`src/lib/media/realtimePlayback.ts`）：
  - 新增 `AudioWorkletProcessor` `sentiluna-pcm-player`：12s 环形缓冲（`Float32Array`，溢出丢最旧）；主线程持续 `push` 20ms Float32 样本（不建每帧 source、不 stopAllAudio）；Worklet 按 render quantum 连续消费。
  - 初始缓冲 lead **550ms**（`startAt = ctx.currentTime + lead`）；发生 underrun 时 Worklet 上报 `underrun` 并进入 rebuffer，主线程自动将 lead 提高到 **800ms** 并下发 `config.rebufferSamples`；环形缓冲达到 rebuffer 阈值后恢复并上报 `resumed` + gap，主线程平移音频主时钟（`MediaClock.shiftCtx`）保持视频对齐；恢复时 8ms fade-in，不硬切；连续 8s 无 underrun 后 lead 以 50ms 步进缓慢回落至初始值。
  - 诊断统计：`underrunCount`、`maxBufferLagMs`、`lateAudioFrames`、`pushedAudioFrames`、`currentLeadMs`、`drawnVideoFrames` 等。
  - 视频 0x03 仍按音频主时钟 `takeDue` 取最新到期帧；无时钟锚定/音频挂起时 `takeLatest` 立即绘制；stale 时 `staleNewest` 兜底绘制。
  - 打断门闸 `ignoreIncoming` 保留：`interrupt()` 后忽略在途音视频帧直到下一次 `startReply()`；`silence()` 供开始监听前停止缓冲音。
  - `AudioWorklet` 不可用时回退 `ScriptProcessorNode`（同一环形缓冲/underrun/fade/自适应 lead 逻辑）；`waitForDrained()` 在 `drained` 消息/超时/无音频时 resolve。
- 测试：
  - `realtimePlayback.test.ts` 新增/更新 `PcmRingBuffer`、连续播放 + barge-in gate、fade-in + underrun 触发自适应 lead 800ms、`waitForDrained` 解除等单测（15 文件 / **64 条通过**）。
  - `m3_realtime_smoke.py`：成功链路断言 150 个音频帧全部 `push`、样本总数 48000、初始 config=550ms、无 AudioBufferSourceNode 调度/硬切；成簇滞后流程（8 ticks 红帧 → 等待 900ms → 30 ticks 蓝帧迟到）断言 76 帧样本全部入队（24320 样本）、播放期间无 reset/hard-stop、underrun 后收到 config ≥800ms、画布更新为最新蓝帧；打断后无新 push、画布保持清空。

## 3. 验证汇总

- `npx tsc --noEmit`：零报错
- `npm test`：**15 文件 / 65 条通过**
- `npm run build`：通过
- `m3_realtime_smoke.py`：PASS（桌面/移动成功链路、成簇滞后、半双工门闸、REST 503 / WS close 回退；打断 0.15s）
- `m0_smoke.py`、`m4_smoke.py`、`m5_smoke.py`、`m2_turn_smoke.py`、`soft_emboss_screens.py`：全部 PASS

## 4. 复审 P1 / P2 修复（commit 后续）

### P1：空闲静音误关门（clientSpeechSeenRef）
- `StudioPage` 新增 `clientSpeechSeenRef`：只有 `pcmRms(pcm) > 0.02` 且已上行后才置 true；静音累计仅在 `clientSpeechSeenRef` 为真时触发 700ms「生成中…」/1000ms 关门；未说话前的纯静音永远不关门；关门时同时清 `clientSpeechSeenRef` 与静音累计。
- 45s/35s thinking 看门狗在无 reply 时同时恢复门闸并清 speechSeen；`reply.start`、`reply.done` 恢复、`reply.interrupted`、error、停麦、重置/卸载均重置 speechSeen。
- `reply.done` 先调用 `playback.markReplyDone()`，再等待 `waitForDrained` + 350ms 后恢复监听。
- `m3_realtime_smoke.py` 半双工流程改为合成可控麦克风（amplitude 0=静音 / 0.28=语音 tone），覆盖评审要求两场景：
  a. 监听开始沉默 1.3s 不显示「生成中…」且继续上行 0x01；随后说话继续上行；说话后静音 ≥1s 关门并进入生成中；reply.start 期间保持关门；reply.done 排空+350ms 后恢复；
  b. reply.done 恢复后沉默 1.3s 不关门、继续上行，随后说话仍正常上行。
  全部 PASS。

### P2 修复
- **非 16k AudioContext 回退/重采样**：`ensureContext` 优先请求 16k，失败回退设备采样率；新增 `resampleLinear`（`pcm.ts`），主线程将 16k PCM 重采样到实际 `ctx.sampleRate` 再 push，worklet buffer/config/fade 均按实际采样率计算，避免 Safari 失败或 3x 速。
- **lead 回落按时间**：改为每 1s 稳定播放最多回落 50ms（`lastLeadDecayAt` 记录，`max(lastUnderrunAt,lastLeadDecayAt)` 门槛），不再每帧连续降。
- **drained 后不虚报 underrun**：`reply.done` 发 `{type:'end'}`，worklet/fallback 在 streamEnded 且空缓冲时输出静音不触发 underrun/rebuffer；下次 push/reset 清除 end 标记。
- **waitForDrained 计入 pendingAudio/pumping**：`pendingAudio.length > 0 || pumping` 时不会提前 resolve；pump 结束且无音频时 resolve 等待者。
- **ScriptProcessor 兼容**：使用 `createScriptProcessor(1024, 1, 1)` + 零增益 ConstantSource 连接输入（不可用时仍可工作），dispose 时停止/断开 silent source。
- 单测更新：新增 `resampleLinear` 测试（15 文件 / **65 条通过**）。

### 复审残留 P2（commit 后续）
- **有效语音需连续 ≥160ms**：新增 `clientSpeechMsRef`，连续 RMS>0.02 累计 ≥160ms 才置 `clientSpeechSeenRef=true`（<160ms 点击/噪声不置真）；静音帧将连续语音计数清零；所有重置路径同步清 speechMs。
- **`waitForDrained` 定时器清理**：waiter 记录 `{finish,timer}`，`resolveDrained()`/`finish()` 时 `clearTimeout` 并置空，避免早解除后遗留超时定时器。
- `m3_realtime_smoke` 半双工流程新增 <160ms voice blip 断言：不进入生成中、不关门、继续上行 0x01；PASS。
