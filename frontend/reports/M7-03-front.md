# MUSE-M7-03 交付报告：实时播放抗成簇滞后 + 全站小字收进「?」+ 音色文案中性化

- 任务：`MUSE-M7-03`
- 修改范围：仅 `frontend/`
- 关联排查：`reviews/M7-review.md`、`backend/reports/M7-investigation.md`（Muse-back / Muse-model 排除 bridge 帧问题）

## 1. 实时模式「无法显示视频」修复

### 1.1 根因
- bridge 0x03 全部为有效 512×512 JPEG、时间戳严格 `ts_audio+30ms`；本地 dev 前端 + 本地后端可正常绘制 120 帧真实人像。
- 公网路径 WS 到达成簇/严重滞后：首帧相对偏移约 1s，后续 lag 1–2s，簇间隔 200–720ms；旧逻辑首帧音频以 `now+80ms` 锚定音频主时钟，迟到音频 >35ms 直接丢弃，视频队列 `maxStaleMs=120ms` 将所有滞后帧当 stale 丢弃，画布停在黑/首帧/占位粉图。
- 线上演示底档 `4584df7d` 肖像为 1504B 纯粉色占位 PNG，即使绘制也呈粉色渐变+水印（非渲染 bug）；真实人像底档 `fdfab2a4` 输出清晰人脸。

### 1.2 修复（`src/lib/media/realtimePlayback.ts`）
- **jitter buffer**：默认 `leadSeconds` 由 80ms 提升至 160ms。
- **音频重锚定**：`MediaClock.reanchor()`；迟到音频不再丢弃——停止重叠旧音频源、将主时钟重锚定到当前帧（`now + 30ms`）并立即排程；统计 `lateAudioFrames`/`reanchoredAudioFrames`。
- **视频最新帧必绘**：
  - `VideoFrameQueue.takeDue()` 额外返回 `staleNewest`；队列全部 stale 时仍选最新 stale 帧绘制，保持过期清理但画布不停留黑/旧帧。
  - `VideoFrameQueue.takeLatest()`；音频时钟未锚定或 `AudioContext.state !== 'running'` 时立即绘制最新到达帧。
  - 仍保留 `maxStaleMs=120` 防队列堆积，最新到期帧绘制优先。
- **解码/音频健壮性**：`createImageBitmap` 失败自动回退 `Image` 元素解码；`ctx.resume()` 改为非阻塞，不再因浏览器自动播放策略挂起时钟锚定。
- **等待态**：首包前仍保持「生成中…」（静音 ≥700ms 或 `reply.start` 早到均保持，35s 看门狗，实测 10s 等待仍显示等待态）；不改变首包 15–25s 用户提示。
- `scripts/m3_live_ws_smoke.py` 的触发音频由静音改为 1.0s 220Hz tone + 1.0s silence（满足 bridge VAD），真实公网 WS 冒烟已通过（`M3 LIVE WS SMOKE PASSED`，audio=60/video=30/interrupt ok）。

### 1.3 验证证据
- **成簇滞后回归（`scripts/m3_realtime_smoke.py` 新增 `run_bursty_flow`）**：base ts=12000；先发 8 tick 红帧，等 900ms 使时钟越过下一簇时间戳；再整簇发送 30 tick 蓝帧（全部音频迟到、视频全部 stale）；画布由红更新为蓝（最新帧绘制），音频重锚定后继续排程；`realtime bursty/lagged flow PASS`。截图 `m7-bursty-lag-latest-frame.jpg`。
- **真实桥帧回放（真实浏览器）**：用真实人像帧 `m7-real-frames/b_1_8612.jpg` / `b_2_8652.jpg`（512×512 人脸）通过 Playwright 假 WS 以 base ts=8612、40ms 节奏、`reply.start` 后等待 10s 再发帧；`生成中…` 保持 10s；canvas 中心像素 `[231,174,155]`、左上/右上白底、下方西装深色，`errors=[]`（脚本 `D:/tmp/replay_m7.py` 本地执行，截图 `m7-replay-real-frames.jpg`）。
- 平滑流成功链路（桌面/390×844）继续 PASS，打断 0.201s / 0.221s；REST 503 / WS close 回退 PASS。
- 备注：公网静态站需部署本次提交后做最终线上浏览器复测；演示账号 `front-demo` 建议更换真实人像底档（当前 `4584df7d` 为纯粉占位图），并在角色页对纯色/占位肖像给出提示。

## 2. 全站小字收进「?」图标

- 新增 `src/components/ui/HelpTip.tsx`：
  - 小圆形 `?` 按钮（桌面 32px / ≥1024 30px、移动 390×844 44px 触控目标）；`btn btn-ghost` 软浮雕 + hover 亮度规范。
  - hover 显示、键盘 focus/tab 显示、移动端/点击 pin 显示（再次点按关闭）；Escape / 点击外部关闭；`aria-label` + `aria-describedby` + `role="tooltip"`。
  - 气泡通过 `createPortal` 挂到 body、`position: fixed` 自动上/下翻转并夹紧视口，避免被任何父级 overflow 裁剪（§13）；样式使用 `soft-chip` 信息提示。
- 收拢位置（页面常驻小字已删除，原 i18n 文案保留在 tooltip 内容中）：
  - **Studio**：非商业/技术/下载/模式说明（`studio.nonCommercialFull`、`studio.downloadDisabledNote`、`studio.modeRealtimeDesc`、`studio.turnQueueHint`、`studio.modeTurnDesc`、`studio.micHint`、`studio.mockRealtimeHint`/`mockChatHint`、`studio.chatEmptyDesc`/`chatWelcome`）分别收进模式栏/侧栏/空态/底栏/设置抽屉的 `?`；按轮面板 `turnDesc`/`turnQueueHint`/结果 `non_commercial_notice`/下载禁用说明收进 `?`；设置抽屉开关说明收进 `?`；`AI 生成`、状态胶囊、错误/等待态保留。
  - **首页**：Demo 区 `home.demoNote` 收进标题旁 `?`。
  - **系列页**：模型卡片 `model_key`/版本/输入输出模态/维护说明收进「模型技术信息」`?`；删除重复字段 hint。
  - **Footer**：`home.footerDisclaimer` 收进「外观与语言」旁「免责声明」`?`；保留 footer 描述、联系方式、CUG 署名。
  - **其他**：角色底档肖像/音频要求、授权页朗读/授权/提交说明、通行票确认幂等说明、登录说明收进各自 `?`；申请页重复小字移除（保留重要 info Alert）。
- i18n 新增 16 个 tooltip label 键（zh/en 镜像），`translations.test.ts` 通过。
- 测试：`m4_smoke` / `m2_turn_smoke` / `m3_realtime_smoke` 断言常驻小字已删除、点击 `?` 后 tooltip 含对应文案；`soft_emboss_screens.py` 新增 HelpTip 交互断言（桌面 hover 显示/移出隐藏、focus 显示、Escape 关闭、移动端 tap 开关、系列页模型详情 tap、tooltip 不超出 390px 视口），并产出截图 `m7-emboss-desktop-helptip.jpg`、`m7-emboss-mobile-helptip.jpg`。

## 3. 音色文案中性化（不宣称克隆音色）

- 更新 zh/en 文案：
  - `personas.verified` / `consent.successTitle` / `consent.verifiedBadge`：`已授权音色克隆` → `参考录音已授权`（EN `Reference recording authorised`）。
  - `personas.subtitle`、`personas.verifiedHint/unverifiedHint`、`consent.subtitle`、`consent.consentNotice`、`studio.consentNeededDesc` 改为「参考录音 / 语音直通 / 授权核验」表述，去除「音色克隆」宣称。
  - `studio.nonCommercialFull`：`2D 肖像 + 克隆音色语音` → `2D 肖像 + 参考录音`（EN `2D portrait + reference recording`）。
  - `home.heroLede`、`home.ecosystemMuseDesc`、`auth.brandPoint2`、`constants/series.ts` Muse 视觉描述同步中性化。
  - 新增 `common.referenceVoiceNotice`（中英）：`当前引擎使用默认合成音色；参考录音仅用于授权核验与多模态理解，不用于克隆音色。` 收入 Studio `?`、按轮 `?`、角色侧栏 `?`、授权页 `?` 说明。
  - `mock/api.ts` Mock 授权句同步改为「使用我的参考录音进行授权核验与多模态理解」；授权流程/API 字段（`is_voice_consent_verified`、`voice_consent_at` 等）未变。
  - `m0_smoke.py` / `m1_live_smoke.py` 期望标签同步更新为「参考录音已授权」。

## 4. 验证汇总

- `npx tsc --noEmit`：零报错
- `npm test`：**15 文件 / 60 条通过**（新增 MediaClock reanchor、staleNewest/takeLatest 测试）
- `npm run build`：通过
- `soft_emboss_screens.py`：**QA PASSED**（含 §13 与新增 HelpTip 交互断言/截图）
- `m0_smoke.py`、`m4_smoke.py`、`m5_smoke.py`、`m2_turn_smoke.py`、`m3_realtime_smoke.py`：全部 PASS
- 公网真实 WS：`M3 LIVE WS SMOKE PASSED`（tone 触发 VAD、audio=60 / video=30 / interrupt ok）
