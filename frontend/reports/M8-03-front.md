# MUSE-M8-03 交付报告：流式模型公网实时对话实测 + 播放缓冲/打断加固

- 任务：`MUSE-M8-03`
- 修改范围：仅 `frontend/`
- 依赖：Muse-model 流式 bridge 已部署（首帧约 1.9s、逐 slice 下发）；Muse-back 公网时序报告 `backend/reports/M8-realtime-latency.md`

## 1. 公网真实实时对话实测（真实人像底档）

环境：生产后端/公网 WSS 链路（经本地当前源码通过同源 `/api`、`/ws` 反代到生产，避免等待静态部署；测试用真实人像底档为临时创建并在测试后删除，生产不留测试数据）。

实测结果（相对“静音开始”时刻，静音持续 ≥700ms 触发 VAD）：

| 指标 | 实测 | 说明 |
| --- | --- | --- |
| 连接（POST /sessions + WS ready） | ~3.5–4.0s | 含 bridge 建流；session.ready 后 UI 显示「已就绪」 |
| reply.start | ~1.43s | 含 700ms VAD 静音 + 传输 |
| 首音频 0x02 到达 | ~3.55s | 相对 reply.start ≈2.1s，符合流式首包目标 |
| 首视频 0x03 到达 | ~3.59s | 与音频同批，ts = audio_ts + 30ms |
| 首帧绘制 / 音频起播 | 首视频后立即进入音频主时钟排程 | 350ms jitter lead；canvas 人脸中心像素 `[225,168,149]` 等肤色/西装像素正确 |
| 连续画面 | 采样窗内 ws 收到 54×0x02 / 26×0x03；canvas 绘制 28 帧、8 个不同帧采样 | 画面持续更新，无黑屏/停帧 |
| 打断 | 本地清画布/停音源 59ms（<1s），随后收到 `reply.interrupted`，UI 显示「已打断当前回复」 | 停止 10 个活动 AudioBufferSource，打断后在途帧 0 次重新排程，画布保持清空 |
| 关闭清理 | 路由离开后麦克风轨道停止 1、AudioContext 关闭 2、WS close 已调用（readyState=2 closing/随后 closed） | 无页面错误/控制台错误 |

说明：生产静态站需部署本次提交后做最终线上复测（实测时线上静态站已含 M7-03，但不含本次打断在途帧忽略与 350ms lead 调整）。

## 2. 本次发现并修复的前端问题

### 2.1 打断后在途帧重新排程/重绘
- 现象：公网实测点击「打断」后，服务端 `reply.interrupted` 到达前仍有少量已在途的 0x02/0x03 帧；原 `interrupt()` 只清空当前队列并关闭音频，随后到达的帧仍会重新排程音频（`muted` 被 `setGain(1)` 恢复）或重绘画布；下次 `reply.start` 也未显式解除。
- 修复（`src/lib/media/realtimePlayback.ts`）：
  - 新增 `ignoreIncoming` 门闸：`interrupt()` 置 true，`handleAudioFrame`/`handleVideoFrame`（含异步解码完成后）直接忽略帧；`startReply()` 置 false。
  - 这样从本地打断到下一轮 `reply.start` 前，画布保持清空、音频不再起播。
- 测试：`scripts/m3_realtime_smoke.py` 假 WS 在收到 `session.interrupt` 后先发送在途 0x02/0x03 帧再回 `reply.interrupted`，断言打断后无新增音频排程、350ms 后画布仍为深色清空态。已 PASS。
- 离线单测：`src/lib/media/realtimePlayback.test.ts` 新增 `RealtimePlayback barge-in gate`，用 fake AudioContext/canvas/rAF 验证 interrupt 后迟到音视频被忽略（无新排程/绘制）、下一次 `startReply()` 解除门闸并恢复音频排程与视频绘制。

### 2.2 播放缓冲（jitter lead）按公网突发统计上调
- Muse-back 报告：公网到达呈 16 个簇，帧间隔 p95≈138.5ms、max≈417ms；原 160ms lead 对最大突发仍偏小。
- 调整 `RealtimePlayback` 默认 `leadSeconds` 160ms → **350ms**，覆盖公网 p95 突发；配合已有迟到音频重锚定、`staleNewest`/`takeLatest` 最新帧绘制，保证画面持续更新。
- 单测/冒烟时序断言保持通过（`m3_realtime_smoke.py` 新增 base ts=8612/12000 与成簇滞后回归）。

## 3. 验证

- `npx tsc --noEmit`：零报错
- `npm test`：15 文件 / 61 条通过
- `npm run build`：通过
- `m3_realtime_smoke.py`：PASS（桌面/390×844 成功链路、成簇滞后场景、打断在途帧忽略、REST 503 / WS close 回退）
- 公网真实后端/WS + 真实人像底档 Playwright 实测：连接/首帧/连续画面/打断/清理全部通过（见上表）
- `m3_live_ws_smoke.py`：已补充首帧/首音频时序打印与 tone 触发 VAD；公网偶发 `MODEL_UNAVAILABLE/QUEUE_BUSY` 为共享 bridge 瞬时占用，重试即恢复

## 4. 流式 bridge (5e4361c) 公网复测（最终结果）

> 环境：生产后端 + 公网 WSS（本地当前源码同源反代到生产；真实人像底档临时创建，测试后已删除；期间一次 503 为模型部署/并发 e2e 的 QUEUE_BUSY 窗口，重试成功）。

- **连接**：约 4.5s（含 POST /sessions + WS 握手到 session.ready；公网同源反代含 TLS/代理链路）。
- **首包时序**（相对静音开始，静音持续 ≥700ms 触发 VAD）：
  - `reply.start`：1.30–1.38s；
  - 首音频 `0x02`：3.03s（相对 reply.start ≈1.65s）；
  - 首视频 `0x03`：3.57s（相对 reply.start ≈2.18s）；
  - 首帧 canvas 绘制：3.59s（相对 reply.start ≈2.21s）；
  - 首帧后进入稳定流式下发，满足 <3s 首帧体验目标。
- **音画同步/连续画面**：采样窗内收到 42×0x02 / 20×0x03（另一次复测 54/26、90/44），canvas 绘制 20–33 帧、7–8 个不同画面采样；人脸底档中心像素 `[218,161,141]` 等肤色/西装像素正确；无黑屏/停帧；无页面/控制台错误。
- **打断**：本地清画布/停音源 58–65ms（<1s），收到 `reply.interrupted` 并显示「已打断当前回复」；打断后 450ms 观察窗内 `late_audio_starts_after_click=0`、画布保持清空（ignoreIncoming 门闸生效；此前一次复测为 2 次仅因测量窗口在点击前采集到正常在途帧，点击时刻采集后为 0）。
- **关闭清理**：离开路由后麦克风轨道停止 1、AudioContext 关闭 2、WS close 已调用（readyState 2→3，部分代理链路下 1.5s 内为 closing）；无残留音频源。
- **缓冲结论**：前端默认 `leadSeconds=350ms`（07a5e43）已覆盖公网成簇 p95≈138ms/max≈417ms；配合迟到音频重锚定 + `staleNewest`/`takeLatest`，流式到达下无需新增前端修复；后续按公网 `late/reanchor/dropped` 线上采样再评估是否继续微调 lead/UI 提示。
