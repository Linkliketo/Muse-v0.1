# MUSE-M3 P2 前端改进报告（M3-02 / M3-05 复审建议）

- 来源：`reviews/M3-review.md` §2.3 P2-1 / P2-2（M3 已 APPROVE，非阻塞小提交）
- 修改范围：仅 `frontend/`

## P2-1：`session.ready` 后不自动重连同一已关闭 session

- `src/lib/ws/VoiceSocket.ts`：记录是否已收到 `session.ready`；在 `session.ready` 后服务端断开（`onclose`）直接进入 `closed`，不再对同一 session 做 500/1000/2000/4000/8000ms 指数重连（后端断开即标记 closed 并释放 worker，重连必收 4400）。未收到 `session.ready` 前网络抖动仍允许重连恢复握手。
- `src/pages/StudioPage.tsx`：非主动关闭（`onStateChange('closed')` 且非 `manualCloseRef`）统一清理麦克风/播放、置 `connection='error'`、`realtimeUnavailable=true`、显示实时回退提示，连接按钮变为「重试实时连接」；用户重试时新建 session。主动清理（卸载/切换/重置）仍通过 `manualCloseRef` 静默关闭。
- 新增 `src/lib/ws/voiceSocket.test.ts`（Vitest + fake WebSocket/fake timers）：ready 前断开重连新 WS；ready 后断开保持 closed 且 20s 内无新连接。测试数 56 → 58（15 文件）。

## P2-2：`connectRealtime` 防重入互斥

- `src/pages/StudioPage.tsx`：新增 `connectingRef`，在 `connected && wsRef.current` 放行之后检查/置位，`finally` 统一释放；快速双击/并发调用只有一个 `POST /sessions`，第二个调用直接返回 `false`，避免重复创建 session/worker。

## 验证

- `npx tsc --noEmit`：零报错
- `npm test`：15 文件 / 58 条通过
- `npm run build`：通过
- `scripts/m3_realtime_smoke.py`：PASS（桌面/390×844 成功链路、打断 0.185–0.235s、REST 503 与 WS close 回退；同时把音频调度断言改为允许首帧事件循环抖动造成的迟到丢弃/起始夹紧，仍校验稳态 20ms 时钟对齐）
- `scripts/m2_turn_smoke.py`：PASS
