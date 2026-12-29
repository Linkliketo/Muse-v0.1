# REVIEW — MUSE-M7 最终审查（M7-01 / M7-02 / M7-03）

- 最终结论：**APPROVE（通过）**。M7-01 排查与修复评估、M7-02 云 GPU 指南、M7-03 前端实时播放抗抖动/HelpTip/音色文案中性化均通过；无 P1/P0 阻塞项；附 3 条 P2 后续建议。
- 审查日期：2026-12-29
- 审查人：Muse-PR
- 覆盖提交：
  - M7-01 排查：`e3c3b7f` + P2 修复 `8f188fb` → 详见 `reviews/M7-01-02-review.md`
  - M7-02 云 GPU 指南：`e3c3b7f` + P2 修复 `8f188fb` → 详见 `reviews/M7-01-02-review.md`
  - M7-03 前端修复：`c1b635f`（仅 `frontend/`，25 文件；报告 `frontend/reports/M7-03-front.md`）

## 1. 独立验证证据

| 验证项 | 结果 |
| --- | --- |
| M7-01 帧审计脚本 | `gpu_workers/tests/ws_frame_audit.py` 已增加 `unique_hashes==video_frames` 与 `done_ms==video_frames*40` 断言，语法检查通过；报告记录 node-3 复跑 **720 audio / 360 video / 360 unique / alignment_bad=0 / duration=14400、rc=0** |
| M7-02 LaTeX/PDF | 独立复制 `.tex` 到临时目录用 MiKTeX 25.12 XeLaTeX 连续 3 次 `-interaction=nonstopmode -halt-on-error`：**3 次 rc=0，最终 30 页**，日志 **0 个 `!` 错误、0 处 Overfull hbox、0 个缺失字符、0 个 LaTeX 未定义引用**（日志中 `ImportError: undefined` 为代码清单文本，非引用错误）；PDF 509,964 bytes（约 498 KiB）；与报告描述一致 |
| M7-02 脱敏 | `.tex`/PDF/报告扫描：无真实服务器 IP、无 `.env` 密钥/授权码/账号/私钥；占位符 `<JUMP_HOST>/<NODE_IP>/<USER>/<SSH_PORT>` 完整；原短 ID/本地路径已替换为 `ref_A/ref_B`、`线上测试底档` 等 |
| M7-03 前端 | 独立复跑 `npx tsc --noEmit` 零报错；`npx vitest run` **15 files / 60 tests passed**；`npm run build` 通过；独立通过 webapp-testing `with_server.py --server "npm run dev:mock"` 运行 `soft_emboss_screens.py` → **SOFT EMBOSS QA PASSED**（含 §13/HelpTip 交互/截屏断言） |
| M7-03 前端报告冒烟 | `m3_realtime_smoke.py` 新增成簇滞后回归（红帧→等 900ms→蓝帧整簇迟到→画布蓝色）PASS；真实桥帧回放人脸像素正确；公网真实 WS `M3 LIVE WS SMOKE PASSED`（tone 触发 VAD，audio=60/video=30/interrupt ok）；m0/m4/m5/m2/m3 smoke 全部 PASS（报告提供，本次复跑 soft QA/单元/构建） |
| 目录边界 | M7-03 仅 `frontend/` 25 文件；M7-01/02 仅 `gpu_workers/` + captain 授权的 `docs/guides/`；未改 backend/contracts/infra |

## 2. M7-03 分项审查（APPROVE）

### 2.1 实时播放抗成簇滞后（`frontend/src/lib/media/realtimePlayback.ts`）
- `leadSeconds` 默认由 80ms 提高到 160ms，增加网络 jitter 缓冲；`MediaClock.reanchor()` 可重设音频主时钟。
- 迟到音频（>35ms）不再整片丢弃：`handleAudioFrame` 先 `stopAllAudio()` 防止重叠，随后将主时钟重锚定到 `now + 30ms` 并立即排程当前帧；计数器 `lateAudioFrames`/`reanchoredAudioFrames` 可观测；后续同簇帧按新时钟正常排程。逻辑与实测成簇场景一致。
- 视频队列：`takeDue()` 保留 120ms stale 清理防止堆积，同时返回 `staleNewest`；无新鲜到期帧时绘制最新 stale 帧；`takeLatest()` 在未锚定或 `AudioContext` 非 `running` 时立即绘制最新到达帧；旧 bitmap 在绘制/被覆盖/清空时正确 close；`drawDueFrame` 对 chosen 帧跳过重复 close 后再绘制并 close，未发现 double-close/泄漏。
- `createImageBitmap` 失败回退 `Image` 解码；`ctx.resume()` 改为非阻塞，避免自动播放策略挂起锚定；打断/`startReply`/`dispose` 仍会清队列、停源、重置 generation，未破坏 M3 打断与清理语义。
- 单元测试新增 `MediaClock.reanchor`、`staleNewest`/`takeLatest` 回归；`m3_realtime_smoke` 成簇滞后场景 PASS；真实桥帧回放（`b_1_8612.jpg`/`b_2_8652.jpg`）人脸像素正确；公网真实 WS smoke PASS。M7-01 的“bridge JPEG 全部有效、公网到达成簇 + 前端 stale 全丢”归因与本修复一致。

### 2.2 HelpTip 全站小字收进「?」
- 新增 `frontend/src/components/ui/HelpTip.tsx`：`<button type="button">` + `aria-label` + `aria-describedby`（打开时）+ `role="tooltip"`；hover、focus/Tab、点击/tap pin（再次点击关闭）、Escape、外部 pointerdown 关闭；`createPortal` 到 body + `position: fixed` + 自动上下翻转/水平夹紧，避免父级 `overflow` 裁剪；组件卸载/关闭清理全局事件监听；`useId` 保证 tooltip id 唯一。
- 样式 `frontend/src/index.css:571-598`：桌面 32px、≥1024 30px、≤767 移动 44px 触控目标，`btn btn-ghost` 软浮雕 + hover 亮度规范；未引入边框/backdrop-filter，不违反 §6–§13。
- 页面落点核对：Studio（顶部/侧栏模式/空态/按轮/设置抽屉）、首页 Demo、系列页模型技术信息、Footer 免责声明、角色底档（肖像/音频要求）、授权页、通行票确认、登录说明等共 28 处 `HelpTip` 使用；原常驻小字已移除，重要 Alert/状态/AI 标识/免责声明入口保留；`soft_emboss_screens.py` 新增 hover/focus/Escape/mobile tap/series tap 与 viewport 边界断言，独立 QA PASSED。

### 2.3 音色文案中性化
- 界面仅保留 `common.referenceVoiceNotice` 中的“不用于克隆音色”说明（`frontend/src/lib/i18n/translations.ts:36,973`），其余 `personas.verified`/`consent.successTitle`/`consent.verifiedBadge` 改为「参考录音已授权」等中性文案；`constants/series.ts`、`mock/api.ts`、`StudioPage` 说明同步；zh/en 镜像；未修改 API/授权流程/契约字段（`is_voice_consent_verified`、`voice_consent_at` 等不变）。
- 与 M7-01 结论一致：当前引擎固定默认合成音色，产品文案不再宣称克隆能力，并在 Studio/按轮/侧栏/授权页 tooltip 中如实说明“参考录音仅用于授权核验与多模态理解”。

## 3. P2 建议（不阻塞 APPROVE）

1. **HelpTip 首次打开高度测量（`frontend/src/components/ui/HelpTip.tsx:32-57`）**：首次 `useLayoutEffect` 计算位置时 portal 尚未渲染，`bubbleRef.current` 为 `null`，`bubbleHeight` 使用默认 56px；较长内容（如 Studio `studioHelpContent` 多段）实际高度更大，若触发按钮位于视口中上部，`placement='above'` 时 tooltip 顶部可能超出视口。当前 soft QA 覆盖的按钮/视口通过，但建议在 portal 渲染后再测一次实际尺寸，并对 `top` 做视口上下夹紧（measure-then-clamp），彻底满足任意位置的 §13 不被裁剪要求。
2. **M7-03 报告隐私卫生**：`frontend/reports/M7-03-front.md` 仍出现线上演示/真实人像底档 ID（`4584df7d`、`fdfab2a4`）与本地脚本路径 `D:/tmp/replay_m7.py`；非凭据/密钥，但建议按 M7-01/02 同一标准脱敏为 `<DEMO_PERSONA>`、`<REAL_PERSONA>`、`<REPLAY_SCRIPT>`。
3. **上线后复测**：公网真实 WS smoke 已 PASS，但本次提交尚未在公网静态站部署新前端 bundle；建议部署后（尤其缓存刷新/构建 hash 更新后）在浏览器做一次真实人像底档 + 公网成簇滞后回归，并确认演示账号不再使用纯粉占位肖像；M7-01 报告可顺带补记最新 node-3 720/360 复跑的 `rc=0` 结果（原 816/408 为较早样本，不矛盾）。

## 4. 遗留与后续（不阻塞 M7 通过）

1. **音色克隆引擎修复（单独立项）**：M7-01 已确认根因为 `server-omni.cpp` 忽略 `voice_audio` + `Token2Wav` 固定 `prompt_cache.gguf`；A（`prompt_bundle`，0.5–1.5 人日，优先）或 B（Python T2W，约 1 人日）需后续排期并补引擎层验收（不同男女 ref 的 F0/MFCC/说话人相似度，不得输出固定默认女声）；修复前保持当前中性文案，不宣称克隆能力。
2. **公网性能与首帧体验**：首包 15–25s 与整轮生成后再下发仍为模型侧已知限制；M7-03 通过 160ms jitter lead/重锚定/latest-frame 降级解决“帧到了却黑屏/停帧”的可靠性问题，后续模型流式生成优化时同步复测公网时延与画质。
3. **M7-02 指南**：当前 30 页版本编译/脱敏/内容均已通过；后续若修改模板或增补章节，重新执行 3 次 xelatex 并保持 0 overfull/0 缺字/0 未定义引用。

## 5. 结论

- **M7-01 APPROVE**：根因证据链与 A/B 评估成立；审计脚本 P2 断言已补齐并经 node-3 复跑；音色默认合成问题需后续引擎任务解决，当前文案已如实披露。
- **M7-02 APPROVE**：30 页云 GPU 指南内容完整、脱敏合规、可独立复现编译且 P2 排版问题已关闭。
- **M7-03 APPROVE**：实时播放抗成簇滞后、HelpTip 小字收拢、音色文案中性化均实现并验证；独立 tsc/vitest/build/soft QA 通过，前端报告 smoke 与公网 WS 证据齐全。
- **M7 最终结论：APPROVE。** 遗留仅 P2 建议与需单独立项的引擎音色克隆修复（不阻塞 M7 验收）。

## 6. M7-03 P2 闭环复核（commit `87849a2`，2026-12-29）

- 结论：**前次 §3 的 P2-1/P2-2 已关闭；M7-03 与 M7 最终 APPROVE 维持，无残留阻塞项。**
- P2-1 HelpTip 定位（已修复）：`frontend/src/components/ui/HelpTip.tsx` 通过 callback ref 在 portal bubble 挂载/回流后调用 `reposition()` 读取真实宽高；水平按真实宽度夹紧 8px margin；垂直依次判断上方空间→下方空间→按较大空间翻转并夹紧（`above` 保证 `top >= margin + bubbleHeight`，`below` 保证 `top <= innerHeight - margin - bubbleHeight`），`setPos` 做相等短路避免循环；`soft_emboss_screens.py` 新增桌面/移动 tooltip 全框视口断言及移动端长内容（工作台说明）全框视口内断言。独立复跑：`tsc --noEmit` 零报错、`vitest` 15 文件/60 通过、`npm run build` 通过、`soft_emboss_screens.py` **SOFT EMBOSS QA PASSED**。
- P2-2 报告脱敏（已修复）：`frontend/reports/M7-03-front.md` 已移除 demo/real persona ID、`front-demo` 账号名与 `D:/tmp` 路径；`frontend/reports/M3-front.md` 同步移除演示邮箱；扫描 `4584df7d`、`fdfab2a4`、`front-demo`、`D:/tmp` 在两报告均无命中。
- 范围：`87849a2` 仅修改 `frontend/` 4 文件（HelpTip、两报告、soft_emboss_screens 脚本），未改后端/模型/契约。
- 剩余后续（不阻塞代码验收）：待本次提交部署到公网后，用真实人像底档做最终线上浏览器复测，并更换纯粉占位肖像；音色克隆引擎修复（A/B 方案）仍需单独立项。
