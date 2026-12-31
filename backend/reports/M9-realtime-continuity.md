# MUSE-M9-03 排查报告：实时流式音频断续卡顿 + 自动连续多轮回复

- 任务：MUSE-M9-03（Muse-captain -> Muse-back）
- 范围：公开 WS `/ws/v1/sessions/{id}` 后端转发路径、同一 session 并行 turn / 重复 `reply.start` 保护、长回复连续性真实 e2e（服务器直连 18100 + 公网 wss）
- 结论摘要：
  1. **后端 WS 转发无额外缓冲/合批**：`0x02/0x03` 到达即 `send_bytes`，无队列、无聚合；实测到达分簇来自 **bridge slice 生成节拍** 与 **公网/隧道/Cloudflare 传输突发**。直连长回复帧间隔 p95 39.3ms / max 542.6ms（34 个 slice 停顿）；公网长回复 p95 81.2ms / max 746.3ms（272 个到达簇）。**时长 62–65s 的长回复音频时间戳逐帧 +20ms 连续、时长与帧数完全一致**，音频内容未错序；用户听到的断续来自前端播放缓冲（原 80ms lead）无法覆盖 300–746ms 的到达停顿/公网突发，前端应增大/自适应 jitter buffer（建议 ≥300–400ms），必要时降 JPEG 质量/帧率减突发。
  2. **自动连续多轮**：bridge 单 session 已用 `stream["reply_id"]` 拒绝并行触发；后端新增保护：**reply 活动期间丢弃客户端 0x01 上行**（bridge 本来就忽略，避免回声/积压在边界排队）、**重复/已见 `reply.start` 忽略**并告警日志；e2e 增加 `reply_start_count==1` 断言（公网长回复 PASS：只有 1 个 `reply.start`）。播放结束后的回声重触发需前端在 reply/播放队列未清空时暂停发送 0x01（播放排空后再恢复），并请 Muse-model 在 bridge 增加 reply.done 后 VAD cooldown 与 `turn trigger reason=VAD speech_ms=...` 日志（已 herdr 对齐）。
  3. **长回复连续性 e2e PASS**（公网 wss 62.4s 音频：3120 audio / 1560 video，timestamp +20ms 连续，`audio_duration_ms==frames*20`，RMS 2402.3，512×512 JPEG 异常 0，仅 1 次 `reply.start`，打断 708.8ms 0 后续帧）。测试期间 node-3 bridge 多次重启（health 000/503），2 次长回复中途 `MODEL_UNAVAILABLE: model stream closed unexpectedly`，恢复后 PASS，属桥接部署/隧道稳定性非后端。

---

## 1. 后端 WS 转发路径核查

代码 `backend/app/api/v1/realtime_ws.py`：
- `bridge_loop()`：收到 bridge 二进制帧，`len>=12` 且 `frame_type in (0x02,0x03)` 后直接 `await websocket.send_bytes(data)`，**不新建缓冲、不合并、不延迟**；JSON 事件逐条转发 `reply.start` / `reply.text_delta` / `reply.interrupted` / `reply.done`。
- `client_loop()`：`0x01` 合法校验后原样 `stream.send_bytes(data)` 转给 bridge；新增 reply 活动期间丢弃逻辑（见 §3）。
- 后端不重写 `timestamp_ms`；bridge 按 40ms tick 发 `0x02(ts)`、`0x02(ts+20)`、`0x03(ts+30)`，后端原样透传，客户端实测 `0x02` 相邻时间戳恒为 +20ms。

## 2. 后端侧收到 bridge 帧的到达间隔分簇统计

样音：真实中文 SAPI 长问题（9.1s 语音）+900ms 静音，触发 60s+ 长回复；分簇定义：相邻帧到达间隔 >60ms 记为一次 slice/簇边界（正常 tick 为 40ms）。

| 指标 | 服务器直连 `ws://127.0.0.1:18100`（长回复） | 公网 `wss://sentiluna.linkling.cn`（长回复） |
| --- | --- | --- |
| 会话/结果 | `7b557fdd…` PASS（5e4361c 后） | `652a55fe…` PASS（2026-12-31，`reply_start_count=1`） |
| 音频/视频帧 | 3264 / 1632（65.28s 音频，text_deltas=24） | 3120 / 1560（62.4s 音频，text_deltas=20） |
| 时间戳连续性 | 0x02 逐帧 +20ms，全部通过；`duration_ms==frames*20` | 同左，全部通过 |
| 音频内容 | `audio_rms=2481.9`，非静音；JPEG 512×512 全部合法 | `audio_rms=2402.3`，非静音；JPEG 512×512 异常 0 |
| `reply.start` 次数 | 1（`7eceeb00…`） | **1**（`7d2d4582…`） |
| `reply.start` after send_end | 0.000s（VAD 即发） | 0.000s |
| 首帧 audio after `reply.start` | 0.776s（video 同 tick +?ms） | 2.114s（video 16.474 vs audio 16.247，+227ms 公网突发） |
| 总时长 after `reply.start` | 66.051s | 65.222s |
| 到达分簇数（>60ms） | **34 slices** | **272 簇** |
| 帧间隔 median / p95 / max | 3.5ms / 39.3ms / **542.6ms** | 0.0ms / 81.2ms / **746.3ms** |
| 最大停顿 | 542.6ms（另 125.9/119.3ms 等） | 746.3ms（另 707.2/677.5/641.4ms 等，多处 200–500ms） |
| 说明 | slice 内部约 40ms 匀速（3 帧 burst）；slice 间 pause 由 bridge 生成/发送节拍决定 | 公网+隧道+Cloudflare 进一步把帧聚成更密突发，簇间停顿更大且不均匀 |
| 打断 | 36.1ms，0 后续帧/无 done | 708.8ms（Cloudflare RTT 主导，≤1s），0 后续帧/无 done |
| 关闭 | 0.0s（后台清理，DB closed） | 1.034s（Cloudflare WS close 往返；后台清理不阻塞） |

**分析**：
- 90ms 内无分批/延迟，后端到达间隔 = bridge 发出间隔（bridge 侧日志已测 slice 中位约 770ms + 内部分帧；公网簇来自传输层抖动）。
- 长回复期间音频时间戳连续性、总时长、帧数、内容能量完全正确，**不是音频数据错序/丢失**；前端播放若仅 80ms lead，遇到直连 542ms 或公网 746ms 的到达停顿就会 underrun 卡壳。建议前端将 `leadSeconds`/jitter buffer 提高到 ≥300–400ms（或动态基于 p95 到达间隔缓冲）、保持按 timestamp 调度、必要时 bridge 降低 JPEG quality 以减小突发峰值。
- 测试期间 node-3 bridge 发生多次重启（health 200→503/000），2 次长回复尝试中途断开返回 `MODEL_UNAVAILABLE: model stream closed unexpectedly`，bridge 恢复后重跑 PASS；归因 node-3 部署/隧道稳定性（非后端缓冲或协议错误）。

## 3. 并行 turn / 重复 reply.start 保护（已实现）

- bridge 当前实现：`trigger_turn()` 中 `if stream["reply_id"] is not None: return`，且 `process_pcm()` 在 reply 活动期间直接 return；正常不会并行触发两轮。
- 后端新增（`realtime_ws.py`）：
  1. **reply 活动期间丢弃客户端 0x01**：`state["current_reply_id"] is not None` 时不转发 `0x01`，计数 `dropped_uplink_while_reply`；杜绝前端播放回声/积压 PCM 在边界排队或在 `reply.done` 瞬间被桥接消费。
  2. **重复/已见 `reply.start` 忽略**：若 `current_reply_id` 非空或 `reply_id` 已出现过，`duplicate_reply_starts += 1` 并 `logger.warning("realtime duplicate reply.start ignored ...")`，不向客户端转发重复 `reply.start`，防止前端把同一轮/额外轮重建播放队列。
  3. **生命周期日志**：`logger.info("realtime reply.start reply_id=...")`、`realtime reply.done reply_id=... duration_ms=... dropped_uplink_frames=...`、`realtime reply.interrupted ...`；不记录用户音频内容/凭据。
- 单测新增 `test_realtime_ws_guards_duplicate_reply_start_and_drops_uplink_during_reply`：验证 active 期间上行被丢弃、并行 `reply.start` 被忽略、`reply.done` 后恢复转发、复用已完成 `reply_id` 被忽略；`test_realtime_ws.py` **8 passed**；全量 **155 passed**。
- `scripts/m8_realtime_e2e.py` 新增：`M8_SPEECH_WAV` 可发送真实语音长问题；`reply_start_count` / `reply_start_ids` 统计并断言 `==1`；音频内容/顺序断言（RMS>50、时间戳逐帧 +20ms、duration==frames*20）。公网长回复 PASS 即覆盖无重复 `reply.start` 回归。

### 3.1 自动连续多轮的剩余责任（前端/bridge 协同）

- 后端已阻断 reply 活动期间的上行与重复 reply.start；但 **`reply.done` 之后浏览器仍在播放缓冲音频（尤其 slice 停顿/公网突发导致播放落后）**，若麦克风继续采集并上行，扬声器回声（RMS>350）持续后静音 700ms 会再次触发 bridge VAD → 自动新一轮。
- 已 herdr 对齐：
  - **Muse-front**：reply 活动/播放队列未清空时暂停发送 `0x01`（或静音/echo guard），播放排空后再恢复；增大 jitter buffer≥300–400ms；barge-in 仍走 `session.interrupt`。
  - **Muse-model**：bridge 日志记录每轮 `reason=VAD speech_ms=... collected_ms=... reply_id=...`；在 `reply.done` 后考虑可配置 VAD cooldown/忽略窗口（如 0.3–0.5s，且 reset VAD）；slice 间停顿/JPEG 大小优化。
- 后端日志已可对应 reply_id 关联 bridge 日志，无需改公开/内部契约字段（未改 `contracts/`）。

## 4. 复测脚本

- `backend/scripts/m8_realtime_e2e.py`（M9-03 复用）：环境变量 `M8_USER_EMAIL/M8_USER_PASSWORD/M8_PERSONA_ID`（凭据不落库），可选 `M8_SPEECH_WAV`（长回复语音 WAV）、`M8_SKIP_INTERRUPT`、`M8_API_BASE/M8_WS_BASE`。
- 输出 JSON 含：create/ws_connect/start→ready/ping、`reply_start_count/ids`、`reply_start_after_send_s`、`first_audio_after_reply_start_s`、`total_after_reply_start_s`、`audio_frames/video_frames`、`audio_rms`、`audio_timestamp_step_ok`、`audio_duration_matches_frames`、`frame_gap_ms`（median/p95/max）、`slices/slice_pauses_ms`、打断延迟/frames_after/done_after、usage 校验。
- 本轮公网长回复 PASS 数据来源即为该脚本（会话 `652a55fe-10c1-43b4-ab95-4b4bc11e7cc1`）。

## 5. 结论

| 项 | 结论 | 归属/动作 |
| --- | --- | --- |
| 后端额外缓冲/合批 | 无；到达即 `send_bytes` | 后端已确认，无改动 |
| 音频断续卡壳 | 音频数据/时间戳/时长/顺序均正确；到达停顿 542ms（直连）~746ms（公网）超出 80ms 播放缓冲 | 前端增大/自适应缓冲 + Muse-model 缩小 slice 停顿 |
| 并行 turn / 重复 reply.start | bridge 已拒绝并行；后端新增 activity 丢上行 + 重复 reply.start 忽略 + 日志 + 测试 | 后端已提交 |
| 自动连续多轮 | bridge VAD + 前端播放期/完成后仍上行回声导致；后端 activity 屏蔽已加 | 前端播放 drain 前停发 0x01；bridge 加 VAD cooldown 与触发原因日志 |
| 长回复连续性 e2e | 公网 62.4s 音频/3120 帧仅 1 次 reply.start、时间戳逐帧 +20ms、usage 正确、打断 0 后续帧 | PASS（node-3 bridge 重启期间失败 2 次，恢复后 PASS） |

---

## 7. M9 稳定版（bridge 33a5d04 / front 35ee11c / back 03f85b6）最终复测

三方部署后按 captain 要求做公网长回复连续性 + 两轮连续多轮/cooldown 复测。

### 7.1 服务器直连长回复（PASS）

- 会话 `3629ef45-f519-4636-9a9d-db974340095f`，真实长语音问题：
  - create 0.304s；ws_connect 0.003s；start→ready 0.104s；`reply_start_count=1`（`d155b4b6…`）；`reply_start_after_send=0.000s`；
  - 首帧 audio after reply.start **1.736s**（video 1.746s）；总时长 after reply.start 116.936s；
  - 音频 **115.20s**（5760 audio / 2880 video），audio_rms 2432.4，时间戳逐帧 +20ms 连续，`duration_ms==frames*20`，JPEG 512×512 异常 0，text_deltas 38；
  - 到达分簇（>60ms）：45 slices，帧间隔 median 3.6 / p95 **39.6ms** / max **324.5ms**（较改造前 deep 542.6ms 改善）；
  - 打断 57.0ms（0 后续帧/无 done）；usage 正确 +1 轮 / ceil(115.2)=116s。

### 7.2 公网两轮正常对话 + cooldown（PASS）

- 会话 `1f3a1998-374c-4345-9fa3-a4601e5099bf`，短语音「你好。」，`M8_SCENARIO=two_turn_cooldown`：
  - create 1.018s；ws_connect 2.899s；start→ready 0.484s；ping RTT med 378.2ms；
  - **Turn 1**：reply_start_count=1，首帧 after reply.start 1.761s，总时长 21.512s，音频 19.2s（960 audio / 480 video），timestamps +20ms 连续、RMS 2538.4、duration 匹配、JPEG 异常 0；到达 88 簇，p95 82.9ms / max 851.2ms；
  - **Cooldown 检查**：reply.done 后立即发送 20 帧（0.62s）大声回声样 PCM（模拟残留回声），期间收到 `unexpected_events=[]`（无 `reply.start`/binary/error）；**cooldown 生效**；
  - **Turn 2**：cool 后正常触发，reply_start_count=1（`1713e6…`），首帧 1.727s，总时长 12.920s，音频 10.56s（528 / 264），timestamps +20ms 连续、RMS 2247.3；到达 46 簇，p95 70.8ms / max 611.1ms；
  - Turn 2 done 后静默等待 1.0s：`post_turn2_quiet_events=[]`（无自动额外轮次）；usage 由 5 轮→6 轮（+2 轮正确），video_seconds +ceil(19.2)+ceil(10.56)=20+11=31 正确；close 0.377s（后台清理）。

### 7.3 公网长回复连续性（当前 FAIL：bridge 公网抖动下时间戳重锚；已报 Muse-model 修复中）

- 会话 `605b031a-00a5-4c0f-ba92-ce02cc9188e1`，真实长语音问题：
  - create 1.027s；ws_connect 2.188s；start→ready 0.484s；**仅 1 次 `reply.start`**（`70b8adbb…`），`reply_start_after_send=0.000s`；首帧 after reply.start 1.495s（video 1.710s）；总时长 after reply.start 108.093s；
  - 音频 106.56s（**5328 audio / 2664 video**），audio_rms 2421.3，`duration_ms==frames*20`，JPEG 512×512 异常 0，text_deltas 31，帧到达 501 簇，p95 79.4ms / max 1310.1ms；
  - **`audio_timestamp_step_ok=false`**：存在相邻 `0x02` 帧 `timestamp_ms` 差值不是 +20ms（脚本严格断言失败，未进入 Turn 2 打断）。
- 根因（bridge 代码 `gpu_workers/services/session_bridge/app.py` sender L957-962）：当 `tick > wall_next + 0.025` 时执行 `ts_next = max(ts_next, now_ms)`，即公网到达抖动触发 late resync 时把后续音频时间戳向前跳（重锚），破坏音频媒体时间戳连续（前端按 timestamp 播放会插空隙 → 断续）。服务器直连/无抖动场景 late_resyncs=0 不触发，公网抖动可触发；与 bridge `underruns=late_resyncs` 日志对应（reply_id `70b8adbb79e840fe`）。
- 已通过 herdr 通知 Muse-model 查日志并修复（建议保持 `ts_next += 40` 媒体时间戳连续，reanchor 不改音频时间戳，改用缓冲/丢整 tick 并记录），并同步 captain。修复后需重跑本节公网长回复；脚本已补充输出 `audio_step_min_ms/max_ms/audio_step_anomalies`（最多前 20 个异常位置）便于回归。
- 说明：公网长回复在 33a5d04 之前的旧版曾完整跑通（`652a55fe…`，62.4s 音频/3120 帧，timestamps +20ms 连续，仅 1 次 reply.start，打断 708.8ms；见 §M8/M9 历史记录），本次问题由 M9 sender reanchor 逻辑在公网抖动下触发，非后端转发/缓冲；后端转发无缓冲、0x02/0x03 到达即发，已确认。

### 7.4 Muse-model 时间戳重锚修复后公网长回复最终复测（PASS）

Muse-model 根据 §7.3 反馈定位并修复：`reply_id=70b8adbb79e840fe` 的 `ws_turn_sender` 日志 `late_resyncs=1/underruns=1`（tick max 74.2ms）触发旧 reanchor 的 `ts_next=max(ts_next, now_ms)`；新版本（node-3 PID 25304）彻底移除媒体时间戳重锚：首帧初始化后 `ts_next` 严格 +40/tick（`0x02` 每帧 +20、`0x03`=tick audio+30），late_resyncs 仅计数/日志，晚醒时固定 `wall_next` 追赶（连续节拍、不丢帧、不跳时间戳），并在 `m8_stream_bench` 增加 `audio_ts_step_bad` 断言。

复测（公网 `wss://sentiluna.linkling.cn`，真实长语音问题）：

| 指标 | 实测 |
| --- | --- |
| 会话 / reply_id | `cba86deb-0103-4ddc-aed6-4da317841de7` / `0b830c68dfd44690` |
| create / ws_connect / start→ready | 1.458s / 1.360s / 0.513s |
| `reply_start_count` | **1**（`reply_start_after_send=0.000s`） |
| 首帧 after reply.start | audio 2.028s；video 2.282s（+254ms 公网突发） |
| 总时长 after reply.start | 83.012s |
| 音频/视频帧 | **4032 / 2016**（80.64s 音频；text_deltas=29，final=true） |
| 音频时间戳 | **step min=20ms / max=20ms， abnormalities=[]**（`audio_timestamp_step_ok=true`） |
| 音频内容/时长 | RMS 2398.5；`duration_ms==frames*20`；JPEG 全 512×512，异常 0 |
| 到达分簇（>60ms） | 339 簇；帧间隔 median 0.0 / p95 **74.4ms** / max **837.3ms**（公网/Cloudflare/隧道突发） |
| 打断 | **874.2ms**（≤1s）；之后 0 帧 / 无 done |
| usage | 执行前 8 轮/713s，打断后保持不变（正确不扣） |
| 清理 | close 0.636s（后台清理不阻塞） |

**最终结论**：公网长回复连续性 **PASS**（仅 1 次 `reply.start`、audio 时间戳逐帧 +20ms 连续、时长/帧数/内容/JPEG 正常、打断 874.2ms 且 0 后续帧/无 done）；叠加 §7.1 服务器直连长回复 PASS（115.2s/5760a/2880v/仅 1 reply.start/打断 57ms）与 §7.2 公网两轮正常对话+cooldown PASS（20 帧回声 0.62s 无自动 `reply.start`、两轮各 1 次 `reply.start`、T2 done 后 1s 静默无额外事件、usage+2），M9-03 后端侧验证完成。
- 到达间隔仍受 Cloudflare/隧道突发影响（公网 p95 74.4ms / max 837.3ms；直连 p95 39.6ms / max 324.5ms），这是前端播放缓冲需要覆盖的网络侧固有抖动；后端无缓冲/合批、0x02/0x03 到达即发，音频数据与时间戳正确。
