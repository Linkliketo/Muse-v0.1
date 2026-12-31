# REVIEW — MUSE-M9-01（Muse-front：半双工上行门闸 + AudioWorklet 连续环形缓冲播放）

- 结论：**REQUEST_CHANGES（1 项 P1 必修；另有 4 条 P2 建议）**
- 审查范围：commit `bcdb52c`（仅 `frontend/` 6 文件）；报告 `frontend/reports/M9-front.md`
- 审查日期：2026-12-31
- 审查人：Muse-PR
- 独立验证：`npx tsc --noEmit` 零报错；`npx vitest run` **15 files / 64 tests passed**；`npm run build` 通过；`m3_realtime_smoke.py` PASS 为报告数据（本次未重跑 Playwright）。

## 1. P1 必改项

### P1-1 半双工门闸在“从未说话”的纯静音 1s 后关闭，导致用户之后说话被永久丢弃

- 位置：`frontend/src/pages/StudioPage.tsx` `onFrame`（约 880-900 行）：
  ```ts
  if (silenceMsRef.current >= 700 && !activeReplyIdRef.current && !realtimeThinkingRef.current) {
    markRealtimeThinking();
  }
  if (silenceMsRef.current >= 1000 && !activeReplyIdRef.current) {
    halfDuplexGatedRef.current = true;
  }
  ```
- 原因：`silenceMsRef` 从麦克风启动（或 `reply.done` 恢复）后即累计静音，**没有判断本轮是否真的发送过用户语音**。
  - 用户点击「开始说话」后若停顿 >1s 再开口：前端先错误进入「生成中…」，随后 `halfDuplexGatedRef=true`，后续语音帧被 `onFrame` 直接丢弃并清零静音；bridge 从未收到 speech，不会回 `reply.start`/`reply.done`，门闸没有任何自动解锁路径（只有 `reply.done`/`interrupted`/`error`/停麦/重置/卸载会解锁），用户只能停麦重开。
  - 同样发生在 `reply.done` 自动恢复上行后：`resumeUplink` 把门闸打开、`silenceMsRef=0`；若用户思考 >1s 再说话，门闸再次关闭，之后说话全部被丢弃、无回复，UI 还会 35s 看门狗后停在 ready 但门闸仍关。
  - 现有 `m3_realtime_smoke.py` 的 `run_half_duplex_flow` 在 `reply.done` 后立即持续发送音频，未覆盖“恢复后停顿 >1.2s 再开口”或“开始监听后停顿 >1.2s 再开口”的场景，因此 PASS 不能发现该问题。
- 修改要求：
  1. 增加 `clientSpeechSeenRef`（本轮开始/恢复/`reply.start` 时置 false；`pcmRms(pcm) > 0.02` 发送上行时置 true）。只有 `clientSpeechSeenRef.current === true` 时，才累计/使用静音阈值触发 `markRealtimeThinking()` 与关闭半双工门闸；纯静音空闲状态不得关闭门闸或显示「生成中…」（仍可继续上行静音帧）。
  2. 若保留客户端 1000ms 静音关门，必须保证 `reply.start` 到达前不丢后续语音；或在 `halfDuplexGated` 仅由 `reply.start`/明确 speech+silence 触发，并确保客户端能在新一轮开口时自动重开（不能依赖永远不会到来的 `reply.done`）。
  3. 增补 `m3_realtime_smoke.py` 回归：
     - 开始监听后先静音 1200ms，再发送语音 → 应正常上行并触发回复；
     - `reply.done` 后自动恢复，先静音 1200ms 再发送语音 → 应正常上行并触发回复（期间不出现误「生成中…」/永久门闸）；
     - 保留原有半双工断言（`reply.start` 后 0x01 停止、`reply.done` 后恢复）。

## 2. 已核对通过项

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| AudioWorklet 连续播放 | PASS（有 P2 边界） | `realtimePlayback.ts` 新增 `sentiluna-pcm-player` 12s ring（`sampleRate*12`），主线程 `push` 20ms samples，不再每帧建 `AudioBufferSourceNode`/`stopAllAudio`；`PcmRingBuffer`/`playback` 单测 64 通过 |
| 初始/自适应 lead | PASS（有 P2 边界） | 初始 550ms；`underrun` 时 `currentLeadMs` 提升至 800ms 并 `config.rebufferSamples`；`resumed` 计算 `gapSeconds` 并 `clock.shiftCtx` 对齐视频；8ms fade-in；`currentLeadMs` 诊断可观测 |
| 打断/静音/排队清理 | PASS | `ignoreIncoming` 保留；`interrupt()`/`silence()`/`startReply()` 均 `postToPlayer(reset)`、清 pending/queue/clock、resolve drained；`dispose()` 移除 worklet/fallback 监听并关闭 ctx；`waitForDrained` 有 2500ms 超时兜底 |
| 半双工门闸主要路径 | PASS（P1 场景除外） | `reply.start` 后 `halfDuplexGated=true`；`reply.done` 等 `waitForDrained+350ms` 恢复（token 防旧定时器）；`reply.interrupted`/error/停麦/reset/卸载清理门闸与定时器；`handleInterrupt` 保持门闸并透传；开始监听前 `prime()+silence()`；mic 约束未改 |
| 报告/范围/安全 | PASS | 仅 `frontend/` 6 文件；无 API/契约/后端改动；无密钥/内部地址入库；报告无真实 persona ID |

## 3. P2 建议（可与 P1 一并修复）

1. **AudioContext 16k 采样率假设（`realtimePlayback.ts:ensureContext`）**：现在固定 `new AudioCtor({ sampleRate: TARGET_SAMPLE_RATE })`，但 AudioWorklet 不重采样、直接按 contexts 的 `sampleRate` 输出 16k 样本。若浏览器拒绝 16k 构造（直接抛错→`AUDIO_CONTEXT_FAILED`）或忽略请求实际以 48k 运行，音频会播放失败/3 倍速。建议：构造失败时回退默认采样率并用 Worklet/ScriptProcessor 按 `ctx.sampleRate` 线性重采样（或检测 `ctx.sampleRate !== 16000` 时启用重采样），与 `RealtimeMicCapture` 已有 fallback 保持一致。
2. **自适应 lead 回落步进按帧而非按时间（`enqueueAudio`）**：`now - lastUnderrunAt > 8` 后每个音频帧（约 20ms）都执行 `currentLeadMs -= 50` 并 `sendConfig()`，5 帧约 100ms 就从 800ms 降到 550ms，并非报告所述“缓慢回落”；建议按时间间隔（如每 1s 减 50ms）执行，避免刚稳定即快速失去缓冲余量导致再次 underrun。
3. **正常播放结束后的虚假 underrun（Worklet `process`）**：自然播完时 Worklet post `drained`，但保持连接的下一个 render quantum 会因 `size<=0` 再次 set `buffering=true` 并 post `underrun`，导致 `underrunCount` 虚增并把 `currentLeadMs` 提到 800ms；建议在 `drained` 后进入 idle 状态（直到下一次 `start`/`push`），不把播完后的空缓冲计为 underrun。
4. **watchForDrained 边界**：`replyHasAudio` 仅在 `enqueueAudio` 首帧才置 true；若 `reply.done` 到达时音频仍在 `pendingAudio` 等待 Worklet 初始化，`waitForDrained` 会因 `!replyHasAudio` 立即 resolve（`pendingAudio.length` 未参与判断），可能提前解锁；建议把 `pendingAudio.length>0` 也视为未排空。另 fallback `createScriptProcessor(1024, 0, 1)` 在部分浏览器 0 输入通道可能不触发 `onaudioprocess`，建议补兼容测试/改为 1 输入静音连接。

## 4. 结论与后续

- **M9-01 REQUEST_CHANGES**：需修复 P1-1（纯静音 1s 误关门导致后续语音永久丢失），并补充上述 smoke 回归；P2 建议可同批或后续处理。
- M9-02 模型侧已 APPROVE（`reviews/M9-02-model-review.md`）；M9 最终总结论待 M9-01 修复复审及 M9-03 后端连续性 e2e/线上复测后写入 `reviews/M9-review.md`。

## 5. rev.2 复审（commit `35ee11c`，2026-12-31）

- 结论：**APPROVE（P1 已关闭；P2 已处理；M9-01 通过）**
- 独立复跑：`npx tsc --noEmit` 零报错；`npx vitest run` **15 files / 65 tests passed**；`npm run build` 通过；`m3_realtime_smoke.py`（含新增两场景）PASS 为报告数据。
- **P1 已关闭**：`StudioPage.tsx` 新增 `clientSpeechSeenRef`，仅在 `pcmRms(pcm) > 0.02` 实际发送语音后置 true；纯静音空闲不累计 `silenceMsRef`、不进入「生成中…」、不关闭门闸；仅 speechSeen 后静音 ≥700ms 才 `markRealtimeThinking`，≥1000ms 关闭门闸并清 speechSeen/silence；`markRealtimeThinking` 35s 看门狗恢复门闸并清 speechSeen/silence；`reply.done` 等 `waitForDrained+350ms` 恢复时清 speechSeen；各事件/停麦/重置/卸载同步重置。`m3_realtime_smoke.py` 用可控合成麦克风验证：监听静音 1.3s 不关门且持续上行→说话正常→说话后静音关门/reply.start 保持→reply.done 排空+350ms 恢复→恢复后静音 1.3s 不关门且上行→再说话正常；P1 场景闭环。
- **P2 已处理**：
  - `ensureContext` 16k 构造失败回退默认采样率，`enqueueAudio` 用 `resampleLinear(16k→ctx.sampleRate)`，`sendConfig`/fallback ring/fade 按 `outputSampleRate()` 计算；
  - 自适应 lead 改为 `now - max(lastUnderrunAt,lastLeadDecayAt) >= 1` 每 1s 最多降 50ms；
  - Worklet/fallback 增加 `streamEnded`（`markReplyDone` 发 `end`），自然播空后不再虚报 underrun；
  - `waitForDrained` 计入 `pendingAudio`/`pumping`，`pumpPendingAudio` 无音频时 resolve；
  - ScriptProcessor 改 1 输入 + `ConstantSource` 静音源，`dispose` 清理 fallback/constant source。
- 残留 P2（不阻塞）：若用户语音极短（<160ms，bridge `MIN_SPEECH_MS` 不触发）但前端已置 speechSeen，仍会静音 1s 后关门并显示生成中，直到 35s 看门狗恢复；建议前端累计语音 ≥160ms 才置 speechSeen 或与 bridge 阈值对齐；`waitForDrained` 超时 timer 未在 resolve 时清理（无功能影响）。
- `reviews/M9-02-model-review.md`（APPROVE）、`reviews/M9-03-back-review.md`（APPROVE）；M9 最终结论见 `reviews/M9-review.md`。

## 6. 残留 P2 闭环复核（commit `f8d27a1`，2026-12-31）

- 结论：**§5 残留 P2 已关闭；M9-01 APPROVE 维持。**
- 核对：
  - `StudioPage.tsx` 新增 `clientSpeechMsRef`：连续 `pcmRms(pcm) > 0.02` 每帧 +20ms，累计 ≥160ms 才置 `clientSpeechSeenRef=true`；静音帧将连续语音计数清零；所有重置/事件/恢复/卸载路径同步清零 `clientSpeechMsRef`。`m3_realtime_smoke.py` 半双工流程新增 <160ms voice blip 断言（60ms 幅度后静音 1150ms 不进入「生成中…」、不关门、继续上行 0x01），PASS 为报告数据。
  - `realtimePlayback.ts` `drainedWaiters` 改为 `{finish,timer}`，`resolveDrained()` 与 `finish()` 均 `clearTimeout` 并置空，`waitForDrained` 超时回调按 entry 查找移除；避免早解除后遗留定时器。
- 独立复跑：`tsc --noEmit` 零报错；`vitest` **15 files / 65 tests passed**；`npm run build` 通过；范围仅 `frontend/` 4 文件（StudioPage、realtimePlayback、m3 smoke、报告）。
- 剩余仅部署后线上复测与 M9-02/03 P2 建议（不阻塞 M9 最终 APPROVE，见 `reviews/M9-review.md`）。
