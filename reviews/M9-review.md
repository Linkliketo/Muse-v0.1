# REVIEW — MUSE-M9 实时稳定性最终审查（M9-01 / M9-02 / M9-03）

- 最终结论：**APPROVE（通过）**。M9-01 前端半双工门闸 + 连续环形缓冲播放（P1 修复）、M9-02 模型侧预缓冲/节拍 + VAD 防自触发、M9-03 后端重复 reply.start/上行保护 + 连续性 e2e 全部通过；无 P1/P0 阻塞项；附 P2 后续建议。
- 审查日期：2026-12-31
- 审查人：Muse-PR
- 覆盖提交：
  - M9-01 前端：`bcdb52c` + P1/P2 复审修复 `35ee11c`（`reviews/M9-01-front-review.md` §5 APPROVE）
  - M9-02 模型：`33a5d04`（`reviews/M9-02-model-review.md` APPROVE）
  - M9-03 后端：`03f85b6`（`reviews/M9-03-back-review.md` APPROVE）
  - 前置：M8 实时流式 APPROVE（`reviews/M8-review.md`）

## 1. 独立验证证据

| 验证项 | 结果 |
| --- | --- |
| 前端 | `npx tsc --noEmit` 零报错；`npx vitest run` **15 files / 65 tests passed**；`npm run build` 通过；`m3_realtime_smoke.py`（半双工两场景/成簇滞后/桌面+390×844/失败回退）PASS 为报告数据 |
| 模型侧 | `gpu_workers/tests` → **23 passed**；`py_compile` 通过；node-3 实测来自 `M9-stream-stability.md`（长回复 65 slices/1560 帧、slice p50 763.3ms、prebuffer 767.8ms、underruns=0/late_resyncs=0/underrun_waits=0、tick p95 41.6ms/max 58.7ms；VAD 20/120ms 不触发、200ms 触发、cooldown 25 帧回声丢弃） |
| 后端 | `backend/tests/test_realtime_ws.py` → **8 passed**（全量 155 passed 为报告数据）；长回复 e2e 数据来自 `M9-realtime-continuity.md`（直连 65.28s/公网 62.4s 音频、0x02 逐帧 +20ms、仅 1 次 reply.start、打断 0 后续帧、usage 正确） |
| 范围/契约 | 三提交分别仅 `frontend/`、`gpu_workers/`、`backend/`；未改契约字段/公开 WS 协议；无密钥/凭据入库；报告存在少量真实 session/reply 短 ID 待脱敏（P2） |
| 部署 | captain 已部署模型 `33a5d04`/后端 `03f85b6`（服务器 18100、node-3 bridge）；前端 `35ee11c` 待部署后线上最终复测（非代码阻塞） |

## 2. 分项结论

### 2.1 M9-01 前端（APPROVE rev.2）
- **半双工门闸 P1 已关闭**：`clientSpeechSeenRef` 仅在 `pcmRms>0.02` 实际上行语音后置 true；纯静音空闲不进入「生成中…」、不关闭门闸；speechSeen 后静音 ≥700ms 显示生成中、≥1000ms 关门并清状态；`markRealtimeThinking` 35s 看门狗恢复门闸；`reply.done` 等 `waitForDrained(2500)+350ms` 后用 token 防旧定时器恢复；`reply.start` 保持门闸；`interrupted`/error/停麦/重置/卸载清理；开始监听前 `prime()+silence()`；麦克风约束未改。`m3_realtime_smoke.py` 用可控合成麦克风覆盖“监听静音 1.3s 不关门且上行→说话→说话后静音关门→reply.start 保持→done 排空+350ms 恢复→恢复后静音 1.3s 不关门→再说话正常”，PASS。
- **连续播放 P2 已处理**：AudioWorklet 12s 环形缓冲（ScriptProcessor 1 输入+ConstantSource fallback）；初始 lead 550ms、underrun→800ms rebuffer + 8ms fade-in、`clock.shiftCtx(gap)` 视频对齐、`lead` 每 1s 最多降 50ms；16k AudioContext 失败回退默认采样率 + `resampleLinear`；`markReplyDone`/`streamEnded` 防自然播完虚报 underrun；`waitForDrained` 计入 `pendingAudio`/`pumping`；`ignoreIncoming`/`silence`/reset/dispose 清理完整；单测 64→65 通过。
- 残留 P2（已由 `f8d27a1` 关闭）：`clientSpeechMsRef` 连续 RMS>0.02 累计 ≥160ms 才置 `clientSpeechSeenRef`（短点击/噪声不置真、不关门，与 bridge `MIN_SPEECH_MS=160` 对齐）；`waitForDrained` waiter 记录 timer，`resolveDrained`/`finish` 均 `clearTimeout` 并置空；m3 smoke 新增 <160ms blip 断言；独立 tsc 0 / vitest 15-65 / build 通过（详见 `reviews/M9-01-front-review.md` §6）。

### 2.2 M9-02 模型（APPROVE）
- 预缓冲 1 slice（第 2 slice 或 done 后开始）、4 线程 JPEG、25ms 迟到直接重锚不补发、完整 tick/jitter/underrun/prebuffer/TTS 间隔日志；长回复实测零欠载、tick p95 41.6ms/max 58.7ms（改造前停顿 542.6ms），11-slice 首帧 2.1–2.9s、`audio_order_match=true`。
- VAD `MIN_SPEECH_MS=160` 连续语音 + `COOLDOWN_S=0.5` 在 done/error/interrupted 后置位并 `reset_vad()`，冷却期丢弃并清空 pending/preroll/collected/VAD，reply active 期间清残留；`vad_trigger` 日志字段完整；`_err` 已恢复；WS 契约未改。
- 残留 P2：`run_reply` 早期 QUEUE_BUSY/omni init 错误路径未置 cooldown（回声可能快速重触发循环）；cooldown 仅按 payload 入口判断一次（大帧边界）；常量建议配置化+离线单测；预缓冲 +0.78s 首帧延迟已知权衡。

### 2.3 M9-03 后端（APPROVE）
- reply 活动期间丢弃客户端 0x01（计数）+ 重复/已见 `reply.start` 忽略（warning 日志）+ 生命周期日志；单测 8 passed；长回复 e2e 直连/公网 PASS（仅 1 次 reply.start、时间戳 +20ms、duration 对齐、512 JPEG 异常 0、打断 0 后续帧、usage 正确）。
- 残留 P2：报告含完整会话 ID/短 ID 建议脱敏；`seen_reply_ids` 单连接增长/`dropped_uplink_while_reply` 累计值建议按轮重置；长回复测试受 node-3 隧道重启影响需 keepalive/监控。

## 3. P2 后续建议（不阻塞 M9 APPROVE）

1. **前端部署与线上复测**：`35ee11c` 部署到线上静态站后，用真实人像底档复测半双工（语音后静音关门/`reply.done` 排空恢复/恢复后静音再说话）、连续音频（长回复无卡顿、underrun/lead 自适应）与打断；线上确认无误后留档。
2. **短语音阈值对齐**：前端 `clientSpeechSeenRef` 建议要求累计语音 ≥160ms（与 bridge `MIN_SPEECH_MS` 对齐）才进入 speechSeen/关门流程，避免 <160ms 噪声导致 35s 看门狗等待。
3. **模型侧剩余 P2**：早期错误路径（QUEUE_BUSY/omni init 失败）统一置 cooldown + reset_vad；cooldown 逐帧判断；MIN_SPEECH/COOLDOWN/预缓冲配置化 + 离线单测。
4. **后端报告脱敏与运行时观测**：`M9-realtime-continuity.md` 会话/回复 ID 脱敏；`dropped_uplink_while_reply` 可按轮统计；`seen_reply_ids` 可加容量/连接级生命周期说明。
5. **公网稳定性**：node-3 bridge/隧道重启期间长回复曾中断，继续 keep_tunnels/主动探测，并在健康接口暴露模型桥可达性供前端降级提示；公网 e2e 保持长回复 + 打断回归。

## 3.1 M9-02 时间戳连续性修复（`457fcc5`）

- **P0 已关闭**：移除 sender 迟到 tick 的媒体时间戳重锚（`ts_next=max(ts_next, now_ms)`），`ts_next` 恒 +40/tick、0x02 恒 +20ms，`late_resyncs` 仅统计；`m8_stream_bench.py` 新增逐帧 `audio_ts_step_bad==0` 断言；独立 `gpu_workers/tests` 23 passed。
- 复核证据：Muse-back 公网 80.64s 长回复复测 PASS（84 slices/2016 帧，`audio_step_min/max=20/20`、`anomalies=[]`、仅 1 次 `reply.start`、打断 874ms、0 后续帧），node-3 PID 25304 已部署；与 M9-01 AudioWorklet 环形缓冲/自适应 lead 兼容。详见 `reviews/M9-02-model-review.md` §4。
- P2：报告 §6 会话/回复短 ID 建议脱敏；可补 `video_ts_step_bad` 统计与长停顿追赶突发观察。

## 4. 结论

**M9 最终结论：APPROVE（含 `457fcc5` 时间戳修复）。** M9-01 半双工门闸 P1 已闭环、连续环形缓冲与自适应 lead 通过单测/冒烟；M9-02 预缓冲/节拍与 VAD 冷却通过长回复及 VAD 实测；M9-03 后端保护与公网长回复连续性 e2e 通过。剩余均为 P2 级体验/健壮性优化与部署后线上复测，不阻塞 M9 验收。


## 5. 最终公网复测确认（back §7.4，2026-12-31）

- `457fcc5` 部署后公网长回复最终复测 **PASS**：80.64s 音频（4032 audio/2016 video），仅 1 次 `reply.start`，`audio_step min/max=20/20ms`、`anomalies=[]`、`audio_timestamp_step_ok=true`、duration==frames*20、RMS 2398.5、JPEG 全 512 异常 0、首帧 after reply.start=2.028s、总 83.012s、打断 874.2ms/0 后续帧无 done、usage 不扣。
- 公网两轮对话 + cooldown PASS（20 帧 0.62s 回声无自动 reply.start、两轮各 1 次 reply.start、T2 done 后 1s 静默无额外事件）；服务器直连长回复 PASS（115.2s，5760a/2880v，p95 39.6ms/max 324.5ms，打断 57ms）。M9-03 后端侧验证完成。
- 结论：**M9 全链路（模型时间戳/预缓冲/VAD、后端保护/清理、前端半双工/环形缓冲）真实公网证据闭环；M9 最终 APPROVE 确认。**
- 残留 P2：报告 §7 会话/回复 ID 脱敏；公网到达簇 p95 74.4ms/max 837.3ms 仍属传输侧抖动，依赖前端环形缓冲/自适应 lead；部署后前端 `35ee11c`/`f8d27a1` 线上最终复测留档。
