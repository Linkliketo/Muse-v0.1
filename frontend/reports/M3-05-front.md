# MUSE-M3-05 交付报告：按轮页离线横幅误报修复 + 实时可连接文案更新

- 任务：`MUSE-M3-05`（P0-UX）
- 修改范围：`frontend/src/pages/StudioPage.tsx`、`frontend/src/lib/i18n/translations.ts`、`frontend/scripts/m2_turn_smoke.py`、`frontend/scripts/m3_realtime_smoke.py`、`frontend/README.md`、报告
- 根因：`modelServiceOnline` 初始为 `USE_MOCK=false`，真实模式 `turn_mp4` 页在首次成功前始终显示「模型服务待接入 / 高算力服务暂未上线」。

## 修复

- 用 `modelServiceFailed`（初始 `false`，即未知/可连接）替换布尔在线状态；仅在真实请求失败时置为 `true`：错误码 `MODEL_UNAVAILABLE`/`QUEUE_BUSY`/`QUEUE_FULL`/`NETWORK_ERROR`/`WS_ERROR`、HTTP `>=500` 或网络层 `status=0`；`session.ready`/`reply.start`/turn 成功后清除。
- `turn_mp4` 离线横幅仅在 `!USE_MOCK && modelServiceFailed && mode === 'turn_mp4'` 时显示，标题「模型服务暂不可用」、正文「模型服务暂不可用，请稍后重试。登录、角色底档、授权朗读与通行票功能不受影响；服务恢复后可在此重试，不会伪造生成结果。」；不再默认显示「模型服务待接入 / 高算力服务暂未上线」。
- 实时空状态提示默认显示可连接引导（`realtimeReadyHint`），失败后显示回退提示；移除全部界面「开发中」文案，实时标签与连接按钮按已上线可连接展示；失败回退条仍引导至「按轮生成视频（MP4）」，且不含「模型服务暂不可用/模型服务待接入」。
- 测试更新：`m2_turn_smoke.py` 断言默认无离线横幅（且无旧「高算力服务暂未上线」），502 MODEL_UNAVAILABLE 真实失败后显示「模型服务暂不可用，请稍后重试」且无旧文案；`m3_realtime_smoke.py` 断言更新为新实时失败文案。

## 验证

- `npx tsc --noEmit`：零报错
- `npm test`：14 文件 / 56 条通过
- `npm run build`：通过；产物不含「高算力服务暂未上线」「模型服务待接入」「正在开发中」，包含「模型服务暂不可用，请稍后重试」「实时语音直通暂不可用」
- `m2_turn_smoke.py`：PASS
- `m3_realtime_smoke.py`：PASS（桌面/移动端成功链路、REST 503 与 WS close 回退；打断 0.168s / 0.174s）
