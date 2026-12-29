# M7 验收记录（Bug 排查、实时播放修复、HelpTip、云 GPU 指南）

- 验收人：Muse-captain
- 日期：2026-12-29
- 结论：**M7 通过**

## 依据

- Muse-PR 最终 APPROVE：`reviews/M7-review.md`；分项 `reviews/M7-01-02-review.md`。
- 交付提交：
  - Muse-back：`efaeb87`（排查报告 `backend/reports/M7-investigation.md`；后端/bridge 传参正常）。
  - Muse-model：`e3c3b7f`（`gpu_workers/reports/M7-investigation.md`、`docs/guides/cloud-gpu-guide.tex/.pdf` 30 页、`gpu_workers/reports/M7-gpu-guide.md`）+ `8f188fb`（P2 修复：审计断言、指南排版、脱敏）+ `b13cf6d`（复跑记录）。
  - Muse-front：`c1b635f`（报告 `frontend/reports/M7-03-front.md`：实时播放抗成簇滞后、HelpTip 收拢小字、音色文案中性化）。

## 结论要点

1. **音色克隆不像参考声音**：根因在 `llama.cpp-omni` 引擎能力限制（`server-omni.cpp` 忽略 `voice_audio`，Token2Wav 固定加载 `prompt_cache.gguf` 默认音色；bridge prefill/ref audio 注入正常）。产品文案已如实说明当前为默认合成音色、参考录音用于授权核验与多模态理解（前端旧“克隆”文案已移除）。引擎修复需另立项（A：campplus+speech_tokenizer 构建 prompt_bundle + 改 omni.cpp 重编约 0.5–1.5 人日；B：stepaudio2 T2W `set_ref_audio` 约 1 人日）。
2. **实时模式无视频**：bridge 帧全部正常（360/408 JPEG 有效、512×512、无黑帧、ts 对齐 0 错）；实际是公网 WS 成簇滞后触发前端 120ms stale 丢弃 + 演示底档肖像为 1504B 纯粉占位 PNG。前端已修复（160ms jitter lead、迟到音频重锚定主时钟、视频 staleNewest 必绘最新到期帧、Image 解码回退）；`m3_realtime_smoke` 成簇滞后回归 PASS、公网真实 WS `M3 LIVE WS SMOKE PASSED`（audio=60/video=30/interrupt ok）。演示底档需更换真实人像。
3. **奇怪小字**：全站常驻说明小字收进「?」HelpTip（桌面 32px/移动 44px，hover/focus/tap 显示，Escape/点外关闭，portal 不被裁剪）；AI 徽标/状态胶囊/错误提示保留。
4. **云 GPU 全过程详解**：`docs/guides/cloud-gpu-guide.tex` + `.pdf`（30 页、xelatex 3 次通过、0 错误/0 缺字/0 overfull、脱敏通过），涵盖连接原理与实操、GPU 架构基础、环境/编译、模型与数据集下载、训练架构注意点、训练时间估算、后台运维与共享规范。
5. **Sentiluna-edu**：用户明确暂缓，后续立项。

## 线上状态

- `https://sentiluna.linkling.cn` 已部署 `assets/index-Be5EV4y5.js` + `index-CeDIjVkv.css`（commit c1b635f 构建产物），首页 200。
- GitHub `https://github.com/Linkliketo/Muse-v0.1` main 已同步（c1b635f）。

## 遗留（P2，不阻塞）

- HelpTip 首开高度测量/上下夹紧、M7-03 报告短 ID/路径脱敏、部署后公网浏览器复测。
- 音色克隆引擎修复待立项（M8 可选）。
