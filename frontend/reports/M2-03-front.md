# MUSE-M2-03 交付报告：Studio `turn_mp4` 录音/上传/MP4 播放与降级

- 任务：`MUSE-M2-03`（用户要求上线 GPU 效果 turn_mp4 链路；前端侧）
- 负责角色：Muse-front
- 修改范围：仅 `frontend/`
- 契约基线：`contracts/openapi.yaml` v0.3.0（`POST /sessions`、`POST /sessions/{id}/turn-mp4` 字段未变；multipart `audio_file`，响应 `TurnMp4Response`）

## 1. 实现内容

- **真实模式录音 -> 上传 -> 播放闭环**（`src/pages/StudioPage.tsx`）：
  - 「按轮生成视频（MP4）」模式新增「录音」按钮（`#turn-record-button`，与「选择聊天音频」并列）；首次点击调用既有 `useRecorder` 打开麦克风并采集，再次点击停止采集并将录制的音频封装为 `File`（支持 WebM/OGG/WAV/M4A 扩展识别）写入 `turnFile`，显示音频预览后自动调用生成流程；仍保留本地音频文件选择 +「生成回复视频」手动路径。
  - 生成流程严格按契约调用：`POST /api/v1/sessions`（`{ persona_profile_id, interaction_mode: 'voice_direct', delivery_type: 'turn_mp4', locale }`）→ `POST /api/v1/sessions/{id}/turn-mp4`（multipart 字段 `audio_file`）→ 成功后展示 `TurnMp4Response` 的回复文字、用户语音消息气泡（带录制时长）、`audio_url`/`video_mp4_url`。
  - 播放器：`<video controls playsInline preload="metadata">`（ref 设置 `webkit-playsinline`），带原生播放/暂停/进度/音量（含音轨）同步控件；`src` 经 `withMediaToken()` 附加媒体 token；`key={turn_id}` 保证新一轮重新挂载；`controlsList="nodownload"` 禁止原生菜单下载；`aria-label="生成的回复视频（带音轨）"`；下载禁止时禁用右键菜单。
  - AI 标识与非商业声明：舞台右上角固定「AI 生成」角标（`.stage-chip`）；播放器下方展示 `TurnMp4Response.is_ai_generated` 对应的「AI 生成」淡彩提示与后端 `non_commercial_notice`（缺省回退到 `studio.nonCommercialFull`）；顶部/侧栏仍保留完整非商业科研预览声明。
  - 下载控制：读取 `GET /models` 中 Muse 模型的 `is_download_allowed`；为 `true` 且非 Mock 时展示「下载视频」链接（`withMediaToken(video_mp4_url)`，`download`）；为 `false` 时隐藏下载链接并显示「暂不支持下载」，视频原生控件强制 `nodownload`。
  - 取消/超时/错误：保留 120 秒超时、`AbortController` 取消、`MODEL_UNAVAILABLE` / `QUEUE_BUSY` / `QUEUE_FULL` / 5xx 时 `setModelServiceOnline(false)`；捕获 `CONSENT_NOT_VERIFIED` 引导授权核验；错误码本地化。
- **bridge 不可用降级**：真实模式下初始 `modelServiceOnline=false` 显示「模型服务待接入 / 高算力服务暂未上线」告警；首次 turn_mp4 成功自动置 true 并隐藏告警（在线状态以实际成功调用为准）；若 `/sessions` 或 `/turn-mp4` 返回 `MODEL_UNAVAILABLE`/5xx，则保持/恢复离线告警并显示本地化错误，绝不渲染伪造视频或音频。
- **文案**：新增 `studio.turnRecord`、`studio.turnStopRecord`、`studio.turnPlaybackLabel`（zh-CN/en-US），`studio.turnNoFile` 更新为「请先选择或录制一段聊天音频。」；遵守软质压膜浮雕 §6/§7/§8（新按钮复用现有组件样式）。

## 2. 验证证据

### 2.1 `scripts/m2_turn_smoke.py`（真实前端模式 `npm run dev` + Playwright 网络拦截 + Chromium 伪麦克风）

脚本在 `VITE_USE_MOCK=false` 下用路由拦截模拟后端契约响应（不改动生产代码、不直连 Worker），真实驱动浏览器麦克风录音链路：

```text
M2 TURN SMOKE PASSED
  screenshot: m2-turn-01-recorded-result-no-download.jpg
  screenshot: m2-turn-02-download-allowed.jpg
  screenshot: m2-turn-03-bridge-unavailable.jpg
```

覆盖断言：
1. **录音/上传**：点击 `#turn-record-button` 开始录音（按钮变为「结束录音并生成」），1.3s 后再点停止；自动发起 `POST /api/v1/sessions`（`delivery_type=turn_mp4`、`interaction_mode=voice_direct`、`persona_profile_id` 正确）及 `POST /api/v1/sessions/{id}/turn-mp4`；multipart 请求包含 `name="audio_file"` 且字节数 >500、`Content-Type: multipart/form-data`。
2. **播放器/标识/声明/下载控制（is_download_allowed=false）**：渲染 `<video controls playsinline controlsList=nodownload>`，`src` 为受控 `/api/v1/media/...play?token=...`；页面出现「AI 生成」与后端非商业声明；显示「暂不支持下载」且无「下载视频」链接；成功 turn 后「模型服务待接入」自动消失并提示「回复视频已生成」。
3. **下载允许（is_download_allowed=true）**：重新进入后出现「下载视频」链接，href 带媒体 token；「暂不支持下载」隐藏；视频保持 `controlsList=nodownload` 由自定义按钮控制下载。
4. **bridge 不可用**：turn-mp4 返回 502 `MODEL_UNAVAILABLE` 时，保持显示「模型服务待接入」告警与本地化错误提示，不渲染任何 `<video>`/伪造结果，并保留已录制音频预览供重试。
5. **无未捕获 pageerror**。

### 2.2 回归

- `npx tsc --noEmit`：零报错。
- `npm test`：11 文件 / 43 条通过（M5 报告 §5.1 同）。
- `npm run build` 与无 `.env.local` 的 clean build：通过（无 Mock 数据/无硬编码地址/无 Worker 端口，见 M5 报告 §5.2）。
- `scripts/m0_smoke.py`、`scripts/m4_smoke.py`、`scripts/m5_smoke.py`、`scripts/soft_emboss_screens.py`（Mock）：全部 PASS。

## 3. 说明

- 当前本地 GPU bridge / 2×3090 推理服务尚未接入（Muse-back 的 `model_bridge.py` / `turn_service.py` 路由已在本地后端加载），无法在真实 GPU 上跑完一轮推理；前端已按冻结契约完成并通过真实前端模式 + 网络拦截脚本 `scripts/m2_turn_smoke.py` 验证录音/上传/MP4 播放器/标识/声明/下载控制及 `MODEL_UNAVAILABLE` 降级。待 GPU Worker 上线后，按同一断言即可做真实推理验收（前端无需改动）。
- 实时流 `realtime_stream`（WebSocket `/ws/v1/sessions/{id}`）仍属 M3；真实模式下点击实时语音麦克风继续提示「模型服务待接入」/M3 待接入，不伪造结果。
- 截图位于 `reports/screenshots/m2-turn-*.jpg`（本地忽略，`scripts/m2_turn_smoke.py` 可复现）。
