# MUSE-M3-02 交付报告：实时语音直通（WS 16k PCM 推流 + Web Audio/Canvas 音画同步 + 打断）

- 任务：`MUSE-M3-02`（P0 实时语音直通工作台）
- 负责角色：Muse-front
- 修改范围：仅 `frontend/`
- 契约基线：`contracts/ws-protocol.md` v0.1.0（12 字节大端头 0x01/0x02/0x03、10 类 JSON 事件、close codes）；`contracts/openapi.yaml` v0.4.0（`POST /sessions` `delivery_type='realtime_stream'`、`ws_path`）
- 说明：保留 `ca4bd2a` 的实时失败回退 UX 结构（引导 turn_mp4、无误导性模型离线文案、WS 失败回退提示）；本提交启用实时模式，并在真实失败时动态显示回退提示；M3-05 已移除「开发中」文案并将模型离线横幅改为仅在真实失败后显示「模型服务暂不可用，请稍后重试」。

## 1. 交付内容

| 模块 | 路径 | 说明 |
| --- | --- | --- |
| PCM 帧切片/重采样 | `src/lib/media/pcmStream.ts` | `PcmFrameChunker` 将任意采样率麦克风浮点流重采样并切成 16 kHz mono s16le 20ms = 320 采样 = 640B 帧；`pcmRms` 计算静音门限 |
| 实时麦克风采集 | `src/lib/media/realtimeMic.ts` | `RealtimeMicCapture`：`getUserMedia`（回声消除/降噪/自动增益）→ AudioContext（优先 16k）→ AudioWorklet（fallback ScriptProcessor）→ `PcmFrameChunker` → `onFrame(pcm, timestampMs)`；timestamp 从 0 起每帧 +20ms；`stop()` 断开节点、停止轨道、关闭 AudioContext |
| 音频/视频播放与时钟 | `src/lib/media/realtimePlayback.ts` | `MediaClock` 音频主时钟锚点（首帧 `ctxNow + 80ms`）；`VideoFrameQueue` 时间戳排序/丢弃过期帧（>120ms）与被覆盖帧/上限 180 帧/清空；`RealtimePlayback` 用 Web Audio 调度 320 采样 16k buffer（按各帧 `timestamp_ms`，迟到 >35ms 丢弃）、用 `createImageBitmap` 解码 JPEG 并 rAF 在 canvas 绘制最新到期帧；`startReply()`/`interrupt()`/`dispose()` 清队列、停止音频源、关闭 bitmap、清空画布、关闭 AudioContext |
| 工作台集成 | `src/pages/StudioPage.tsx` | 实时连接/推流/播放/事件/打断/清理/等待态/失败回退全链路 |
| 单元测试 | `src/lib/media/pcmStream.test.ts`、`src/lib/media/realtimePlayback.test.ts` | 帧切片/重采样/静音 RMS；时钟对齐、迟到帧、视频队列过期/清空/上限 |
| 假 WS 冒烟 | `scripts/m3_realtime_smoke.py` | 真实前端模式 + Playwright WebSocket 路由 + Chromium 伪麦克风（桌面 + 390×844 + 失败回退） |
| 真实 WS 联调脚本 | `scripts/m3_live_ws_smoke.py` | 真实后端/bridge：login → `POST /sessions` → WS `session.start` → `session.ready` → 60×0x01 静音帧 → `reply.start`/`reply.text_delta`/0x02/0x03 → `session.interrupt` → `reply.interrupted`；凭据仅从环境变量读取 |

### 1.1 实时模式实现细节

- 连接：`POST /sessions`（`persona_profile_id`, `model_version_id`, `interaction_mode='voice_direct'`, `delivery_type='realtime_stream'`, `locale`）→ 取 `session.id`（契约返回 `ws_path=/ws/v1/sessions/{id}`）→ `VoiceSocket` 同源拼接 `ws(s)://<host>/ws/v1/sessions/{id}?token=<access_token>`，绝不自连 18090/18091。连接后 `session.start{sample_rate:16000, persona_profile_id}`，等待 `session.ready` 后才允许 0x01 帧（10 秒 ready 超时回退）。
- 上行：麦克风 16k 单声道 PCM s16le，每 20ms = 640B；`encodeBinaryFrame(0x01, timestampMs, pcm)` 12 字节大端头（type/3 保留 0/uint64 时间戳）；采集仅在 `session.ready` 后启动，用户点击「开始说话」推流、点击「结束并发送」停止；客户端按 `pcmRms < 0.02` 累计 ≥700ms 静音或手动结束后进入「生成中…」等待态（stage 覆盖 chip + 底部状态 chip `studio.statusThinking='生成中…'` + 等待提示）；35 秒无回复自动回退就绪。
- 下行：`onBinary` 0x02/0x03 分发；0x02 PCM 转 Float32，`AudioContext` 创建 16k 1ch buffer，首帧以 `ctx.currentTime + 0.08s` 锚定媒体时钟，后续按 `frame.timestampMs - 首帧 ts` 精确调度；迟到（>35ms）帧丢弃；0x03 JPEG 以 `createImageBitmap` 异步解码并按自身 `timestamp_ms` 入队（支持 40ms tick + 30ms 偏移，逐帧按自带 timestamp 对齐，不假设视频紧跟第 2 个音频帧）；rAF 用音频主时钟取最新到期帧绘制到 512×512 `<canvas>`，丢弃过期/被覆盖帧；无音频时视频队列等待锚点。
- 事件：`session.ready` 清空等待/置已连接；`reply.start` 重置上一轮播放队列并清空旧帧、建立助手气泡，因首包可能晚于 `reply.start` ~10s，进入/保持「生成中…」等待态直到第一帧 0x02/0x03 到达才切「回复中」；`reply.text_delta` 追加消息与只读字幕；`reply.interrupted` 停止本地播放并清队列、标记消息 interrupted；`reply.done` 清等待并回 ready/listening；`session.pong` 静默处理；`error` 使用 `ApiError` + `errorText` 本地化（CONSENT_NOT_VERIFIED 引导授权；MODEL_UNAVAILABLE/QUEUE_BUSY/WS_* 关闭连接并显示回退提示）。
- 打断：点击「打断」立即 `RealtimePlayback.interrupt()`（停止全部 `AudioBufferSourceNode`、清理视频队列并关闭 bitmap、清空 canvas、重置时钟、静音）同时发送 `session.interrupt{reason:'user_barge_in'}`；等待服务端 `reply.interrupted` 更新状态/提示；本地停音画耗时 ~0.16–0.19s（≤1s）。
- 清理：页面卸载/切换 turn_mp4/切换角色 `cleanup`：关闭 WS（`VoiceSocket.close(1000)` 且不触发重连提示）、`RealtimeMicCapture.stop()` 停止全部麦克风轨道并关闭采集 AudioContext、`RealtimePlayback.dispose()` 停止音频源/清队列/关闭播放 AudioContext。`VoiceSocket` 重连只重连 WS 不重复 `POST /sessions`。
- 降级：保留 turn_mp4 全部路径；实时连接 REST 503/404 或 WS close/4400/4401/4403/重连耗尽/超时，设置 `realtimeUnavailable` 并展示「实时语音直通暂不可用，请使用按轮生成视频（MP4）」+「切换到按轮生成视频（MP4）」按钮 +「实时语音直通暂不可用，请切换到按轮生成视频（MP4）继续体验。」，不显示误导性的「模型服务暂不可用/模型服务待接入」；连接按钮变「重试实时连接」；turn_mp4 的 bridge 离线提示保持不变。

## 2. 测试与证据

### 2.1 单元测试与构建

- `npx tsc --noEmit`：零报错。
- `npm test`：**14 文件 / 56 条通过**（新增 `pcmStream.test.ts` 5 条：16k 切片 640B/s16le、跨 chunk 连续、48k→16k 重采样、RMS、flush 补零；`realtimePlayback.test.ts` 6 条：时钟锚定/对齐、迟到帧、视频最新到期帧、过期丢弃、未来保留与清空、队列上限）。
- `npm run build`：通过；clean build（无 `.env.local`）通过：无 Mock、无硬编码 `127.0.0.1/18090/18091`，含 `/ws/v1`/`/studio/`/`model_version_id`/实时文案，标题 Sentiluna。
- 回归：`m0_smoke.py`、`m4_smoke.py`、`m5_smoke.py`、`m2_turn_smoke.py`、`soft_emboss_screens.py` 全部 PASS（保持 §6–§12、390×844、两态按钮、hover 仅亮度、对称全包阴影、淡彩与页脚联系方式）。

### 2.2 `scripts/m3_realtime_smoke.py`（真实前端模式 `npm run dev` + Playwright WebSocket 路由 + 伪麦克风）

```text
M3 REALTIME SMOKE PASSED
  realtime success flow (desktop) PASS; interrupt latency 0.162-0.172s
  realtime success flow (mobile) PASS; interrupt latency 0.157-0.189s
  realtime failure flow (REST 503) PASS
  realtime failure flow (ws close 4401) PASS
```

断言覆盖：
- 连接 URL：`ws://127.0.0.1:5173/ws/v1/sessions/{id}?token=test-token`；`session.start` 携带 `sample_rate=16000` 与 `persona_profile_id`；`session.ready` 前无 0x01 帧；`session.ping` 收到 `session.pong`。
- 上行 0x01：≥3 帧，type=0x01、保留字节全 0、总长 652（12+640B）、payload 640B、时间戳严格 20ms 步进。
- 收音结束「生成中…」等待态：点击「结束并发送」后出现 `生成中…` 与等待提示；`reply.start` 先于媒体帧到达仍保持 `生成中…` 且不提前显示 `回复中`；首帧 0x02 到达后切 `回复中`。
- 下行：解码 512×512 JPEG 后 canvas 中心像素为帧颜色；Web Audio 调度 ≥5 个 320 采样/16000Hz buffer，起始时间按 20ms 递增；`reply.text_delta` 只读字幕/气泡显示；AI 标识与非商业声明可见。
- 打断：点击精确「打断」按钮；假 WS 收到 `session.interrupt{reason:'user_barge_in'}`；`AudioBufferSourceNode.stop` 立即调用、canvas 清为深色背景；总耗时 0.16–0.19s（<1s）；UI 显示已打断提示；随后收到 `reply.interrupted`/`reply.done`。
- 清理：popstate 离开 Studio 后麦克风轨道停止计数≥1、AudioContext.close 计数≥1、WebSocket `on_close` 触发。
- 失败回退：REST 503 与 WS close 4401 两条路径均展示精确「实时语音直通暂不可用，请使用按轮生成视频（MP4）」+ fallback hint，不含「模型服务暂不可用/模型服务待接入」；「切换到按轮生成视频（MP4）」可切回可用 turn_mp4。
- 390×844 移动端运行同一流程通过、无横向溢出，并截图。

截图（本地 `reports/screenshots/`）：`m3-realtime-speaking.jpg`、`m3-realtime-interrupted.jpg`、`m3-realtime-mobile.jpg`、`m3-realtime-fallback.jpg`、`m3-realtime-ux-hint.jpg`（优先级提示修复证据）。

### 2.3 真实后端联调状态

- `scripts/m3_live_ws_smoke.py` 已按真实后端/生产域名 `wss://sentiluna.linkling.cn/ws/v1/sessions/{id}?token=` 编写并可执行（凭据从环境变量读取，不写入仓库/报告）。
- 本轮实测生产 `front-demo@example.com` 登录/底档/模型均 200；`POST /sessions(realtime_stream)` 因 bridge/隧道瞬时不可用返回 `503 QUEUE_BUSY` 或读超时（Muse-back 已知 18092 隧道波动）；待 18092/18100 稳定后执行 `M3_USER_EMAIL=... M3_USER_PASSWORD=... M3_PERSONA_ID=... python scripts/m3_live_ws_smoke.py` 即可完成公网真实 WS 验收；前端协议路径已由假 WS 冒烟按同一 `ws-protocol v0.1.0` 帧格式逐项验证。

## 3. 说明

- 实时模式与 turn_mp4 共享角色/授权/模型可用性与 AI 标识/非商业声明；非 Muse 占位系列仍显示待接入占位，不调用任何会话接口。
- 修改仅限 `frontend/`；不触碰后端/模型/契约目录；截图由脚本复现（根 `.gitignore` 忽略 `*.jpg`）。
