# M3 验收记录（实时流式语音直通 voice_direct / WebSocket）

- 验收人：Muse-captain
- 日期：2026-12-28
- 结论：**M3 通过**（实时流式语音直通已在 https://sentiluna.linkling.cn 上线）

## 依据

- Muse-PR 最终 APPROVE：`reviews/M3-review.md`（commit ba6b8e0）；分项 `reviews/M3-01-back-review.md`（rev.2）、`reviews/M3-03-model-review.md`。
- 契约：`contracts/internal-model-api.md` §5 冻结 v0.3-M3（`docs/decisions/M3-01-contract-freeze-v03m3.md`）；公开 `contracts/ws-protocol.md` v0.1.0 未改。
- 交付提交：
  - Muse-model：`7110698` + `96052e5` + `a2e4af7` + `b011acf`（bridge 内部 WS 流 / VAD / 40ms tick / AI 水印 / 打断 / 清理）。
  - Muse-back：`9578828` + `56912f3`（公开 `/ws/v1/sessions/{id}`、转发、帧校验 64KiB、error 通用化、幂等结算、关闭清理/保护）+ `d74af3f`（真实联调报告 `backend/reports/M3-integration.md`）。
  - Muse-front：`fb1eace` + `360bf08`（实时工作台：16k PCM 0x01 推流、Web Audio 主时钟调度 0x02、createImageBitmap 画 0x03 到 canvas、等待态、打断、断开释放、turn_mp4 降级、文案修正）。
- PR 独立真实 WS e2e（`tests/e2e/test_m3_ws_protocol.py`，3 passed）：本地后端 56912f3 + 真实 ASR 18091 + bridge 18092 + 隧道 MySQL/Redis——4401/4403、4400/1009、`session.start→ready`、ping/pong、真实语音 → 240 audio/120 video 帧 4800ms 时间戳严格递增 / 512×512 JPEG / 配额 +1 轮 +5 秒、打断 ≤1s 且后续 0 帧无 done 不扣配额、断线 closed 清理。
- Captain 独立复核：公网 `wss://sentiluna.linkling.cn/ws/v1/sessions/{id}?token=bad` 握手返回 close 4401（nginx `/ws/` WebSocket upgrade + 隧道链路正常）；线上 `assets/index-DcqCLvry.js` 含新文案、无「开发中/待接入」旧文案；服务器 18092 ready=200。

## 使用方式

- `https://sentiluna.linkling.cn` 登录 → 进入 `/studio/muse` → 工作台选择「实时语音直通」→「连接实时流」→ 允许麦克风 → 说话（客户端静音 ≥700ms 或点「结束并发送」触发回合）→ 等待约 10 秒生成后自动音画同步播放；可随时点「打断」（本地立即停音画并发送 `session.interrupt`）。
- 保留「按轮生成视频（MP4）」作为降级/备选模式。
- 当前 0x03 JPEG 已由 bridge 叠加 `AI GENERATED` 水印；界面保留 AI 生成角标与非商业科研预览声明。

## 遗留（P2，不阻塞）

- 首包延迟约 10–13s（正确性优先；后续 TTS/FlashHead 分块流式下发优化）。
- `VoiceSocket` 对 closed session 不再重连（ready 后重连必 4400）、`connectRealtime` 加 `connectingRef` 防双击、bridge 错误 message 进一步通用化、token query 日志脱敏。
- 长期运行依赖本机隧道保活（已配置 `.local/keep_tunnels.ps1`）。
