# REVIEW — MUSE-M9-03（Muse-back：重复 reply.start / reply 期间上行保护 + 长回复连续性 e2e）

- 结论：**APPROVE（通过；附 2 条 P2 建议，不阻塞）**
- 审查范围：commit `03f85b6`（`backend/app/api/v1/realtime_ws.py`、`backend/reports/M9-realtime-continuity.md`、`backend/scripts/m8_realtime_e2e.py`、`backend/tests/test_realtime_ws.py`）
- 审查日期：2026-12-31
- 审查人：Muse-PR
- 独立验证：`backend/.venv/Scripts/python.exe -m pytest tests/test_realtime_ws.py -q -o addopts=""` → **8 passed**（全量 155 passed 为报告数据）。

## 1. 核对结果

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| reply 期间丢弃 0x01 上行 | PASS | `realtime_ws.py` 在转发 0x01 前检查 `state["current_reply_id"] is not None`，计数 `dropped_uplink_while_reply` 并不转发 bridge；防止回声/积压 PCM 在 reply 边界被消费；reply.done/interrupted 清 current 后恢复转发 |
| 重复/已见 reply.start 忽略 | PASS | `seen_reply_ids` 与 `current_reply_id` 双重检查；重复时 `duplicate_reply_starts += 1` 并 warning 日志（不打印用户内容/凭据），不向浏览器转发；新 reply_id 正常放行 |
| 生命周期日志 | PASS | `reply.start`/`reply.done`/`reply.interrupted` 日志带 reply_id、duration_ms、dropped_uplink_frames，不记录音频/字幕内容 |
| 单测 | PASS | 新增 `test_realtime_ws_guards_duplicate_reply_start_and_drops_uplink_during_reply` 覆盖 active 期间上行丢弃、并行 reply.start 被忽略、done 后恢复上行、复用已完成 reply_id 被忽略；独立运行 8 passed |
| 连续性 e2e / 报告 | PASS | 报告实测服务器直连 65.28s 音频（3264 audio/1632 video）与公网 62.4s 音频（3120 audio/1560 video）：0x02 逐帧 +20ms、duration==frames*20、RMS 非静音、512×512 JPEG 异常 0、仅 1 次 reply.start、打断直连 36.1ms/公网 708.8ms、0 后续帧无 done；`m8_realtime_e2e.py` 增加 `reply_start_count==1` 断言与真实长语音 `M8_SPEECH_WAV` 支持；凭据仅环境变量 |
| 契约/范围 | PASS | 未改 `contracts/`/字段；仅 `backend/` 4 文件；无密钥/凭据入库 |
| 归因 | PASS | 后端无额外缓冲/合批；卡顿归因 bridge slice 节拍 + 公网成簇，超出旧前端播放缓冲；M9-01/M9-02 修复对应责任已落实 |

## 2. P2 建议（不阻塞 APPROVE）

1. **报告脱敏**：`backend/reports/M9-realtime-continuity.md` §2 含完整会话 ID `652a55fe-10c1-43b4-ab95-4b4bc11e7cc1` 及多处真实 reply/session 短 ID（`7b557fdd…`、`7e...`、`7d...`），建议按 M7/M8 标准脱敏为 `<SESSION_A>`/`<REPLY_ID>`；不影响功能/凭据安全。
2. **`seen_reply_ids` 生命周期与测试边界**：`seen_reply_ids` 仅在单 WS 连接内增长（长时间多轮会话会累积小字符串，量级可控）；`dropped_uplink_while_reply` 为连接累计值，日志在 done/interrupted 打印的是累计而非本轮值，建议需要按轮统计时在 reply.start 重置本轮计数；另 e2e 仍依赖真实 node-3/隧道，长回复测试期间 bridge 重启导致 2 次中断（报告已记录），建议配合隧道 keepalive/监控。

## 3. 结论

**MUSE-M9-03 APPROVE。** 后端对 reply 活动期间上行与重复/复用 `reply.start` 的保护逻辑正确、测试通过，长回复连续性 e2e 证据完整并明确归因前端缓冲/bridge 节拍/隧道稳定性；与 M9-01/M9-02 修复闭环。M9 最终结论见 `reviews/M9-review.md`。
