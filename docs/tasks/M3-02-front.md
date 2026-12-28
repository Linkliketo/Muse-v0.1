# MUSE-M3-02 Muse-front：实时语音直通工作台（WS 麦克风推流 + 音画同步播放 + 打断）

- 里程碑：M3，优先级 P0
- 独占目录：`frontend/`
- 依据：`contracts/ws-protocol.md`（v0.1.0 冻结）、`docs/design/soft-emboss-design.md`（§6–§12 保持）

## 交付物

1. **实时模式（`delivery_type='realtime_stream'`，Muse 系列默认）**：
   - `POST /sessions` -> 返回 `ws_path` -> 连接 `wss://<host>/ws/v1/sessions/{id}?token=<access_token>`（同源 WS URL 拼接，避免硬编码 host）。
   - 采集麦克风 16kHz 单声道 PCM s16le，每 20ms=640 字节，封装 12 字节大端头（`0x01` + `timestamp_ms` 相对会话开始）发送；仅用户说话时推送（静音门限或开关控制），或持续推流由 bridge 静音检测；提供「开始说话/停止」与打断按钮。
   - 接收 0x02 音频 PCM（16k s16le 20ms）用 Web Audio API 按 `timestamp_ms`/播放时钟调度播放；接收 0x03 JPEG（512×512）用 `createImageBitmap` 解码绘制到 `<canvas>`（主时钟以音频为准，帧队列对齐时间戳播放，丢弃过期帧避免越播越偏）。
   - 事件处理：`session.ready` -> 可推流；`reply.start` -> 清空上一轮未播队列并可切换气泡；`reply.text_delta` -> 可选只读字幕开关；`reply.interrupted` -> 立即停止播放、清空 buffer 与帧队列；`reply.done` -> 状态回空闲；`error` -> 错误本地化 + 优雅回退提示（`MODEL_UNAVAILABLE` 等）。
   - 打断：点击「打断」发送 `session.interrupt{reason:'user_barge_in'}`，1 秒内停止当前音频与画面（本地立刻静音清队列 + 等待 `reply.interrupted` 确认）。
   - 断开/离开页面/路由切换 -> 关闭 WS 并释放麦克风与 AudioContext。
2. **工作台 UI**：保留当前 turn_mp4 作为弱网/降级备用（模式切换或自动回退）；实时模式显示连接状态（连接中/等待回复/播放中/已打断/模型待接入），保持 Sentiluna 平台品牌、AI 生成角标、非商用声明、下载控制、§9 两态按钮、§11 hover 变亮、§12 对称阴影、390×844 竖屏适配。
3. **测试**：单元测试（帧头编解码/时钟对齐采样、打断清队列逻辑）；Playwright 冒烟（可用假 WS 服务或本地真实后端，模拟麦克风）覆盖：连上 -> 收到伪 `reply.start` + 音频/JPEG 帧 -> canvas 有绘制 -> 点打断发 `session.interrupt` 并停止；`npm run build` + clean build 无 mock。
4. 报告 `frontend/reports/M3-front.md`（含截图、构建/测试输出、commit）。
