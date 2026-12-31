# REVIEW — MUSE-M8-03（Muse-front：公网实时加固 / 350ms jitter lead / 打断在途帧忽略）

- 结论：**APPROVE（前端 M8-03 通过；附 3 条 P2 建议）**；M8 最终总结论仍待 M8-01 的 2 项 P1 修复后汇总。
- 审查范围：commit `07a5e43`（仅 `frontend/` 6 文件）；报告 `frontend/reports/M8-03-front.md`
- 审查日期：2026-12-31
- 审查人：Muse-PR
- 独立验证：`npx tsc --noEmit` 零报错；`npx vitest run` **15 files / 60 tests passed**；`npm run build` 通过；`m3_realtime_smoke.py` PASS 为报告数据（本次未重复运行 Playwright）。

## 1. 核对结果

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 打断后忽略在途帧 | PASS | `realtimePlayback.ts:158,244,296,314,434,447`：新增 `ignoreIncoming`；`interrupt()` 置 true 并清源/清队/清画布/静音；`handleAudioFrame` 早退、同步无 await 不排程；`handleVideoFrame` 解码前与异步解码完成后双重检查，已解码 bitmap 被 close；`startReply()` 在下一轮 `reply.start` 置 false。修复了公网实测中 `reply.interrupted` 到达前在途帧重新排程/重绘的问题 |
| 播放缓冲 lead | PASS | 默认 `leadSeconds` 160ms → **350ms**（`realtimePlayback.ts:168-170`），覆盖 back 报告公网到达 p95≈138.5ms；max≈417ms 仍由迟到重锚定/`staleNewest`/`takeLatest` 兜底；报告实测首帧/音画/连续 28 帧/8 采样人脸像素正确 |
| 冒烟/回归增强 | PASS | `m3_realtime_smoke.py`：假 WS 在 `session.interrupt` 后先发在途 0x02/0x03 再回 `reply.interrupted`，断言 `__rtAudioStarts` 不增加、350ms 后画布保持深色；覆盖桌面/390×844、成簇滞后、REST 503/WS close 回退；`m3_live_ws_smoke.py` 增加 trigger_done/首帧时序打印与 tone VAD（仅打印，不打印凭据） |
| 范围/安全 | PASS | 6 文件全部在 `frontend/`；报告未含 demo/real persona ID、账号、本地路径；脚本无凭据写入；未改 API/契约/后端 |
| 报告实测 | PASS | 公网实测：连接约 3.5–4.0s；首音频/首视频相对静音起点 3.55/3.59s（相对 reply.start≈2.1s）；连续 28 帧/8 不同采样、人脸像素正确；打断 59ms、停 10 个 audio source、清画布、late_audio_starts=0；离开路由 tracks stopped=1/AudioContext closed=2/WS close 正常；测试用真实人像底档临时创建并删除 |

## 2. P2 建议（不阻塞 M8-03 APPROVE）

1. **为 `ignoreIncoming` 增加离线单测**：当前 `realtimePlayback.test.ts` 未覆盖 `interrupt()` 后 `handleAudioFrame`/`handleVideoFrame` 被忽略、`startReply()` 恢复接收的逻辑（仅 Playwright smoke 覆盖）。建议补 2–3 条 Vitest（含异步 `handleVideoFrame` 在 interrupt 后完成解码应关闭 bitmap 且不绘制），防止后续重构破坏。
2. **lead 350ms 与公网突发 max 417ms**：p95 已覆盖，单次最大突发仍可能导致首帧迟到/重锚定；当前有回退逻辑可接受，建议在公网多轮采样中继续统计 `lateAudioFrames`/`reanchoredAudioFrames`/`droppedVideoFrames`，必要时将 lead 调至 400–450ms 或在 UI 侧提示。
3. **浏览器兼容与资源**：`ignoreIncoming` 对 `handleVideoFrame` 的早退不会创建 bitmap（好），但需确认 `startReply` 一定先于任何新 reply 帧到达（bridge 契约保证 `reply.start` 先发；若未来允许无 `reply.start` 帧需另加超时解除）；另建议在 `dispose()`/`startReply()` 时重置统计计数或测试断言不受旧轮影响。

## 3. M8 状态

- **M8-03（Muse-front）APPROVE**：公网实测与修复逻辑吻合，打断后不再被在途帧重排程/重绘，350ms lead 覆盖公网 p95 突发。
- **M8 最终结论仍为 REQUEST_CHANGES**：M8-01 的 2 项 P1 未关闭（`fresh_wavs` 字典序排序导致 ≥10 个 wav 音频顺序错乱；WS 断线清理/`op_lock` 释放与 §5 契约及 `rmtree` 竞态）；M8-02 后端已 APPROVE（P2：tombstone 在 DB close 失败时保留、报告脱敏、e2e 增加音频内容顺序校验）。待 M8-01 修复后复审并（如需要）补真实 e2e，再输出最终 `reviews/M8-review.md`。

## 4. P2 跟进（commit `f472b2b`，2026-12-31）

- 结论：**§2 P2-1（ignoreIncoming 离线单测）已关闭；M8-03 APPROVE 维持。**
- 核对：`frontend/src/lib/media/realtimePlayback.test.ts` 新增 `RealtimePlayback barge-in gate (ignoreIncoming)`：
  - fake AudioContext/canvas/rAF/createImageBitmap 环境下，先 `startReply()` + 音频帧（排程 1 次）→ `interrupt()`（source.stop 调用）→ 迟到音频/视频帧被忽略（无新增排程）、rAF 后无绘制；
  - 再 `startReply()` 后新音频正常排程、视频帧正常绘制；断言覆盖同步早退与异步解码后 gate 检查路径，测试有效非空转。
- 独立复核：`npx tsc --noEmit` 零报错；`npx vitest run` **15 files / 61 tests passed**；`npm run build` 通过；报告已更新基线条数；范围仅 `frontend/` 2 文件（测试 + 报告）。
- 未变化：约定 `reply.start` 先于媒体帧到达（当前契约；若未来改为帧早于 reply.start 需另行调整）；公网继续采样 `late/reanchor/dropped` 与 lead/UI 调优待部署 `07a5e43` 后结合线上数据评估。
- **M8 最终结论仍为 REQUEST_CHANGES**：仅剩 M8-01 的 2 项 P1（`fresh_wavs` 字典序排序、WS 断线清理/`op_lock` 与 §5 契约及 `rmtree` 竞态）待 Muse-model 修复复审；M8-02/M8-03 已 APPROVE。
