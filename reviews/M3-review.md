# REVIEW — MUSE-M3 实时流式模式最终审查（M3-01 / M3-02 / M3-03 / M3-05）

- 最终结论：**APPROVE（通过）**，无 P1 阻塞项；附 5 条 P2 后续改进建议（不阻塞 M3 验收与上线）。
- 审查日期：2026-12-28
- 审查人：Muse-PR
- 审查基线：冻结契约 v0.3-M3（`b6f9a93`，`contracts/internal-model-api.md` §5 / `ws-protocol.md` v0.1.0）；`contracts/CHANGELOG.md` 记录 `56912f3` 的后端 review fix 澄清（无字段/事件变更）。
- 覆盖提交：
  - 后端 M3-01：`9578828`（实现）+ `56912f3`（2 项 P1 修复 + 活动 WS/closed 保护 + 结算 shield）→ 详见 `reviews/M3-01-back-review.md`（rev.2 APPROVE）
  - 模型服务 M3-03：`7110698` + `96052e5`（路径脱敏）+ `a2e4af7` + `b011acf` → 详见 `reviews/M3-03-model-review.md`（APPROVE）
  - 前端 M3-02：`ca4bd2a`（UX/未就绪提示）+ `fb1eace`（实时流式全链路）
  - 前端 M3-05：`360bf08`（移除误报离线横幅、移除“开发中”、失败文案修正）
  - 跨模块 e2e：新增 `tests/e2e/test_m3_ws_protocol.py`（本次审查提交）

## 1. 独立验证证据（Muse-PR 亲自执行）

| 验证项 | 命令 | 结果 |
| --- | --- | --- |
| 后端测试 | `backend/.venv/Scripts/python.exe -m pytest -o addopts="" -q` | **154 passed**；`tests/test_realtime_ws.py` 7 passed |
| 前端类型检查 | `cd frontend && npx tsc --noEmit` | 零报错 |
| 前端单测 | `npx vitest run` | **14 files / 56 tests passed** |
| 前端构建 | `npm run build` + clean build（临时移走 `.env.local`） | 均通过；dist 含 `/ws/v1`、「实时语音直通暂不可用」「模型服务暂不可用」；不含 `127.0.0.1`/18090/18091/18092/「正在开发中」/「高算力服务暂未上线」/「模型服务待接入」 |
| 真实 WS e2e | `backend/.venv/Scripts/python.exe -m pytest tests/e2e/test_m3_ws_protocol.py -q -o addopts="" -s`（本地后端 8000 最新代码 + 18091 ASR + 18092 bridge + SSH 隧道 MySQL 13306 / Redis 16380/16381） | **3 passed in 77.86s**（输出摘要见下） |
| 真实环境说明 | 本地后端进程原为旧代码（仍限制 640B），复审时已用最新 `56912f3` 代码重启；本机 ASR CPU 核验一轮约 23s，临时以环境变量 `CONSENT_ASR_TIMEOUT_SECONDS=90` 启动本地后端（仅测试进程环境，未修改仓库配置/代码）以完成真实底档核验；生产默认超时/配置未改动 | 测试侧临时处理，不影响代码结论 |

真实 WS e2e 实测摘要（`tests/e2e/test_m3_ws_protocol.py`，非 stub）：
- 鉴权：无 token / 非法 token → close **4401**；不存在 session / 他人 session → close **4403**（不泄露存在性）。
- 协议校验：首条非 `session.start` → `error VALIDATION_ERROR` + **4400**；二进制 <12B、保留字节非 0、非 0x01、奇数 payload、`timestamp_ms>24h` → **4400**；**>64KiB → 1009**（后端单测另行覆盖 642B 合法原样转发、64KiB 边界）。
- 完整一轮：`session.start{sample_rate:16000}` → `session.ready{session_id=session.id}`；`session.ping` → `session.pong{client_time_ms}` 回显；SAPI 中文语音 0x01 640B/20ms + 900ms 静音触发 VAD → `reply.start` / `reply.text_delta`（只保留 `type/reply_id/delta/is_final`，`text_len=22`）/ 0x02 PCM / 0x03 JPEG / `reply.done`；实测 **audio_frames=240, video_frames=120, audio_duration_ms=4800**，`audio_duration_ms=20×audio_frames`，视频帧数≈25fps×时长，12B 大端头/保留字节 0/全帧 timestamp 严格递增；JPEG 512×512 SOI/EOI 校验通过；`reply.text_delta` 为只读旁路。
- 配额：`reply.done` 后 `quota_usage_daily` 恰好增加 **1 轮 + ceil(4800/1000)=5 秒**（用户行锁 + 日配额 upsert 生效）。
- 打断（第二个真实回合）：收到 reply.start 与 512×512 视频帧后发送 `session.interrupt{reason:'user_barge_in'}` → 收到同 `reply_id` 的 `reply.interrupted`（实测远小于 1s；前端 Playwright 冒烟报告 0.16–0.19s，模型 ws_smoke 报告 5.6ms）；**打断后 1.2s 观察窗内旧 reply 帧=0、无 reply.done**；打断回合不增加配额。
- 关闭清理：WS 断开后 `sessions.status=closed`，后端 2s 内 close bridge stream、2s 内 best-effort HTTP DELETE、3s 内标记 closed；真实 bridge 清理无残留进程/锁。

## 2. 分项审查结论

### 2.1 M3-01 后端（APPROVE，rev.2）
- 已按 `reviews/M3-01-back-review.md` §5 复核：`PUBLIC_ERROR_MESSAGES` 统一映射公开错误文案、原始 bridge error 仅服务端截断日志；0x01 上限 64KiB 与公开契约一致；同 session 活动 WS/closed 重连拒绝（VALIDATION_ERROR+4400）并清理注册表；结算 `asyncio.shield`；无迁移、无异常信息/凭据泄露、无字幕日志。154 tests 通过；真实 e2e 验证 4401/4403/4400/1009、完整一轮、打断、closed/配额均通过。
- 备注：`contracts/internal-model-api.md` §5 的说明性澄清与 CHANGELOG 已同步（无字段/事件变更，captain 已知悉本次 review fix）。

### 2.2 M3-03 模型 bridge（APPROVE）
- 契约 v0.3-M3 对齐：WS 握手/12 字节 `>B3xQ` 头/0x01 640B 内部切片/0x02 640B 20ms/0x03 512×512 JPEG@25fps 640 采样/40ms tick `2×0x02 + 1×0x03`/timestamp 严格递增/`audio_duration_ms=n×40`；VAD RMS 350 + 静音≥700ms + 300ms pre-roll；生成中忽略 0x01；`session.interrupt` 在同事件循环立即取消、`send_lock` 原子 tick 且立即 `reply.interrupted`，≤1s 停发且不发 done；`QUEUE_BUSY`/`op_lock`；断开清理临时目录并释放锁；`96052e5` 已脱敏路径，无连接信息/凭据/权重入库。真机 ws_smoke 证据与本次真实 e2e 一致。
- P2 见 `reviews/M3-03-model-review.md` §2（首包延迟约 10–13s 的已知性能限制、错误 message 防御纵深、断线 op_lock 释放时机、同会话多 WS 保护、离线单测）。

### 2.3 M3-02 前端（APPROVE）
- 代码核对：`StudioPage.tsx` 同源 `VoiceSocket`（`/ws/v1/sessions/{id}?token=`，不自连内部端口，无 `127.0.0.1`/18090/18091/18092）；`session.start{sample_rate:16000, persona_profile_id}` 发送于连接后，`session.ready` 后才允许 0x01；`RealtimeMicCapture`（getUserMedia 回声消除/降噪/自动增益 → AudioContext 优先 16k → AudioWorklet，失败 fallback ScriptProcessor → `PcmFrameChunker` → 16k mono s16le 640B/20ms，timestamp 从 0 开始每帧 +20ms，采集在 session.ready 后启动）；`RealtimePlayback`（AudioContext 16k 1ch buffer、按 `timestamp_ms` 以首帧 `ctxNow+80ms` 为音频主时钟、迟到 >35ms 音频帧丢弃、`createImageBitmap` 异步解码 JPEG、VideoFrameQueue 按 ts 排序/过期 >120ms 丢弃/上限 180/结束 close bitmap、rAF 仅画最新到期帧、512×512 canvas）；`reply.start` 早于首帧期间保持「生成中…」，首帧 0x02/0x03 到达才切「回复中」；`reply.text_delta` 仅追加字幕/气泡，不参与音画；打断立即 `playback.interrupt()`（stop 全部 source、清队、close bitmap、清 canvas、静音）+ 发送 `session.interrupt{reason:'user_barge_in'}`，兼容 `reply.interrupted` 与 `reply.done`；卸载/切模式/切角色清理 WS、停麦克风轨道、关闭采集/播放两个 AudioContext、dispose 播放器；错误码/close 4400/4401/4403/503/重连耗尽均显示正确回退提示并可切回 turn_mp4；保留 turn_mp4 全部路径。
- 前端独立验证：`tsc` 0、`vitest` 56 passed、`build` + clean build 通过（无 Mock 泄漏、无硬编码内部地址）；前端报告 `m3_realtime_smoke.py`（真实前端模式 + 假 WS + 伪麦克风，桌面/390×844/失败回退）PASS，打断 0.16–0.19s，截图与移动端无溢出证据齐全。
- P2 建议（不阻塞）：
  1. `frontend/src/lib/ws/VoiceSocket.ts:155-183`：WS 非主动断开后固定重连同一 session；但后端断开即 `status=closed` 并释放 worker 会话（`backend/app/api/v1/realtime_ws.py:220-235`），重连必然收到 4400 并进入 fallback。建议在 `session.ready` 后不再自动重连同一 session（提示用户重新连接/新建 session），减少无效重试与误导性“重连中”状态。
  2. `frontend/src/pages/StudioPage.tsx:527-534`：`connectRealtime` 只用 `connected` state 防重入；快速双击/并发调用在 ready 前可能创建两个 `POST /sessions`。建议增加 `connectingRef` 互斥（或用 ref 记录 in-flight promise）。
  3. 性能限制：全链路首包约 10–13s（模型整轮生成后下发），前端已通过「生成中…」+ 35s 超时回退覆盖 UX；后续模型侧流式优化时同步更新文案（当前文案“首包约十余秒”已如实告知）。
  4. `gpu_workers/services/session_bridge/app.py` 的 `error.message` 仍含异常类型/详情（`run_reply`）；后端已统一映射公开文案并仅写服务端日志，建议模型侧也改为通用 message + `logger.exception`，形成双保险。
  5. 部署侧：`?token=` 会进入 uvicorn/nginx access log，建议 proxy/日志对 query 脱敏；生产 18092 隧道稳定性需持续监控（本轮曾出现瞬时 503 已恢复 ready=200）。

### 2.4 M3-05 前端修复（APPROVE）
- `360bf08` 仅 frontend/（7 文件）；核对 `StudioPage.tsx`：`modelServiceFailed` 初始 `false`，仅对真实模型错误（`MODEL_UNAVAILABLE/QUEUE_BUSY/QUEUE_FULL/NETWORK_ERROR/WS_ERROR`、HTTP≥500、status=0）置 true，`session.ready`/`reply.start`/turn 成功后清除；turn_mp4 离线横幅仅在真实失败且 `mode==='turn_mp4'` 时显示；文案改为「模型服务暂不可用，请稍后重试」；实时界面移除“开发中”字样，失败回退为「实时语音直通暂不可用，请使用按轮生成视频（MP4）」，可切回 turn_mp4；非 Muse 系列“待接入”占位文案保留（符合 M6 平台化约定）。
- 独立验证：`tsc` 0、`vitest` 56 passed、`build` + clean build 通过；dist 文本检查无旧「开发中/高算力服务暂未上线/模型服务待接入」，含新文案与 `/ws/v1`；前端 `m2_turn_smoke.py`/`m3_realtime_smoke.py` 报告 PASS。
- P2：无阻塞项；建议后续把“模型服务暂不可用”横幅也用于实时模式真实失败（当前实时模式走 `realtimeUnavailable` fallback 条，语义一致）。

## 3. 逐项核对总表

| 审查项 | 结论 | 关键证据 |
| --- | --- | --- |
| M3-01 后端 WS 鉴权/首条/帧校验/转发 | PASS | 154 tests；e2e 4401/4403/4400/1009 + 完整一轮真实往返 |
| M3-01 打断/终态幂等/配额结算 | PASS | 单测 7 项 + e2e 打断 0 后续帧/无 done/不扣配额；完整轮 +1 轮 +ceil(秒) |
| M3-01 清理/错误脱敏/活动连接保护 | PASS | 单测 + e2e closed；错误 message 通用化，无内部信息 |
| M3-03 bridge 握手/帧/时钟/VAD/QUEUE_BUSY | PASS | 代码核对 + 真机 ws_smoke + 本次真实 e2e |
| M3-03 打断 atomic tick/无残留/清理 | PASS | 真机 5.6ms + 本次 e2e 0 帧/无 done + 无连接信息入库 |
| M3-02 前端采集/重采样/音频主时钟/视频队列 | PASS | 代码核对 + 14/56 单测 + 前端 smoke |
| M3-02 打断/卸载清理/错误回退/移动端 | PASS | 代码核对 + smoke（0.16–0.19s、390×844、回退）+ 本次 e2e |
| M3-02 设计规范 §6–§12/无 Mock/无内部地址 | PASS | clean build 文本检查 + 前端 soft_emboss / 回归报告 |
| M3-05 离线横幅/文案/回退 | PASS | 代码核对 + tsc/vitest/build/clean build 文本检查 + m2/m3 smoke |
| 契约与目录边界 | PASS | 仅 frontend/ + backend/ + gpu_workers/ + reviews/ + tests/e2e 各自归属；契约冻结后仅 CHANGELOG 说明性澄清，无字段变化 |

## 4. 遗留与后续（不阻塞 M3 APPROVE）

1. 上述 P2-1/P2-2 前端防重入与重连策略、P2-4 bridge 错误文案通用化可在 M3 后小提交优化。
2. 性能：首包 ≈10–13s（模型侧整轮生成后下发），已记录为已知限制并以前端等待态/超时回退覆盖；后续优化首包至 2–4s 时同步复测 e2e。
3. 公网生产 `wss://sentiluna.linkling.cn/ws/v1/...` 全链路（线上后端 18100 + node-3 bridge 经隧道）本次通过本地真实后端 + 真实 bridge 验证；建议部署稳定后执行前端 `scripts/m3_live_ws_smoke.py`（凭据仅环境变量）在公网做一次冒烟留档；本次 18092 已 ready=200，真实本地 e2e 已覆盖协议/音画/打断/清理/配额。
4. 本地 e2e 运行注意：需保持 13306/16380/16381 隧道与 8000/18091/18092 就绪；本机 ASR CPU 核验较慢，若 consent 核验超时可在本地测试进程临时设 `CONSENT_ASR_TIMEOUT_SECONDS=90`（不改仓库配置）；生产配置保持默认。

**最终结论：MUSE-M3（M3-01 / M3-02 / M3-03 / M3-05）APPROVE。** 报告与证据：`reviews/M3-01-back-review.md`（rev.2）、`reviews/M3-03-model-review.md`、本文件、`tests/e2e/test_m3_ws_protocol.py`（3 passed）。M0–M6 全部里程碑审查闭环完成。

## 5. P2 跟进（commit `1724786`，2026-12-28）

Muse-front 对 §2.3 P2-1/P2-2 的改进提交经复审确认：

- **P2-1 已修复（APPROVE）**：`frontend/src/lib/ws/VoiceSocket.ts` 记录 `session.ready`；ready 后服务端断开直接 `closed` 不再自动重连同一已释放 session（避免 4400 循环），ready 前抖动仍按指数重连；`StudioPage.tsx` 非主动 closed 统一清理麦克风/播放、置 error + realtimeUnavailable + 回退提示，重试新建 session，主动清理仍静默；新增 `voiceSocket.test.ts` 覆盖 ready 前重连 / ready 后不重连。
- **P2-2 已修复（APPROVE）**：`StudioPage.tsx` `connectRealtime` 新增 `connectingRef` in-flight 互斥，`finally` 释放，快速双击/并发仅一次 `POST /sessions`。
- 独立复核：`npx tsc --noEmit` 零报错；`npx vitest run` **15 files / 58 passed**；`npm run build` 通过；前端报告 `m3_realtime_smoke.py`（桌面/390×844、打断 0.185–0.235s、REST 503/WS close 回退）与 `m2_turn_smoke.py` PASS（音频调度断言允许首帧事件循环抖动造成的迟到丢弃/起始夹紧，仍校验稳态 20ms 时钟对齐）。
- 修改范围仅 `frontend/`，未涉及契约/后端/模型目录；不改变 M3 最终 APPROVE 结论。剩余 P2 为模型侧错误文案通用化、首包性能优化、token query 日志脱敏（不阻塞）。
