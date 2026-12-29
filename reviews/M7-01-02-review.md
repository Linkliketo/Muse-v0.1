# REVIEW — MUSE-M7-01 + M7-02（排查报告 / 云 GPU 指南）

- 结论：**APPROVE（通过；附 3 条 P2 文档/脚本严谨性建议，不阻塞 M7-01/02 交付）**
- 审查范围：commit `e3c3b7f`（5 文件：`gpu_workers/reports/M7-investigation.md`、`gpu_workers/reports/M7-gpu-guide.md`、`gpu_workers/tests/ws_frame_audit.py`、`docs/guides/cloud-gpu-guide.tex`、`docs/guides/cloud-gpu-guide.pdf`）；captain 已授权本次对 `docs/guides/` 的例外写入。
- 审查日期：2026-12-29
- 审查人：Muse-PR

## 1. 范围、敏感信息与仓库冲突

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 目录边界 | PASS | commit 仅 5 个允许文件（`gpu_workers/` + captain 授权的 `docs/guides/`）；未改 `backend/`、`frontend/`、`contracts/`、`infra/`、根配置 |
| 密钥/凭据/连接信息 | PASS | 对 `.tex`、`M7-*.md`、`ws_frame_audit.py` 及 PDF 全文扫描：无根 `.env` 中 `JWT_SECRET_KEY`/`SMTP_AUTH_CODE`/`BOOTSTRAP_ADMIN_PASSWORD`/`PASS_ENCRYPTION_KEY` 值、无真实服务器 IP（47.102.37.46）、无 `root@`/邮箱/私钥/授权码；PDF 元数据为空作者/标题，仅 `LaTeX with hyperref`/MiKTeX producer；指南全程使用 `<JUMP_HOST>/<NODE_IP>/<USER>/<SSH_PORT>` 占位符 |
| 未提交/仓库冲突 | PASS | 仅新增 5 文件，未修改其他文件；当前工作区其他前端改动（M7-03 在进行）与本次提交无交集 |
| 二进制大小 | PASS | PDF 524,774 bytes（约 512.5 KiB），无 `.aux/.log/.out` 等辅助文件入库 |
| 措辞/占位 | PASS | 服务器/账号/端口全部占位；仓库路径仅出现在内部报告中（`C:/Users/lings/...`、`D:/Sentiluna/data/tmp/m7-*` 为本地路径，无凭据）；见 P2-3 隐私卫生建议 |

## 2. M7-01 排查报告（APPROVE）

### 2.1 音色克隆根因
- 报告证据链完整：前端/后端 multipart 字段与 `MediaAsset` 文件 → bridge `ref_audio_16k.wav` 转换校验 → `omni_init` 传 `voice_audio` → pinned `server-omni.cpp` 解析但未使用 `voice_audio`（全文件仅一处）→ bridge 显式 `prefill(cnt=0)` 正常注入 system prompt（日志 `ref_audio embedding: n_pos=53`、每会话仅一次 `index=0`）→ `omni.cpp` `Token2WavSession` 固定 `init_from_prompt_cache_gguf(prompt_cache.gguf)`，无按会话 ref 重建/切换路径；F0 中位数（男声 ref 112–114Hz vs 输出 235–281Hz vs 默认 246Hz）与简化 MFCC 余弦（输出 vs 默认 0.985/0.990，高于 vs 各用户 ref）相互印证；与官方 MiniCPM-o 需 `init_token2wav_cache(ref_audio)` 的用法对照合理。
- 结论“bridge 无法单独修复、需引擎层修复”有源码与实测支撑；A（`prompt_bundle`，0.5–1.5 人日）/B（Python T2W，约 1 人日）两种方案依赖/风险/验收测试（男女 ref 对比输出 F0/MFCC）评估合理；明确不以 C 方案宣称已修复，符合审慎要求。
- 限制如实记录：当前音色克隆功能仍为默认女声，需按报告 §4 单独立项并在产品说明中不宣称克隆效果；这不属于本排查报告缺陷，但需 captain 跟踪后续任务。

### 2.2 实时视频归因
- bridge 侧审计脚本 `gpu_workers/tests/ws_frame_audit.py` 逻辑核对：连接真实 WS → 发送 16k 语音 + 800ms 静音 → 逐帧解析 12B `>B3xQ` 头，校验 0x02 640B、音频 20ms 网格/40ms tick、0x03 与 `ts_audio+30ms` 对齐、2:1 数量、JPEG PIL 解码/尺寸 512×512、时间戳严格递增、方差检测空帧、保存样本；不打印凭据；默认仅连接本机 bridge。报告实测 816×0x02 / 408×0x03、全部解码/512×512/唯一 SHA-1/无黑帧/对齐 0 错，与脚本输出字段一致。
- 本地平滑链路 120 帧正常渲染 vs 公网成簇/滞后（96 帧/3.84s 媒体跨 7.7s、簇间隔 200–720ms、码率约 250KB/s）→ 前端 `maxStaleFrameMs=120ms` 全量 stale 丢弃 → 画布停在黑屏/首帧，并叠加整轮生成完才下发首帧（15–25s）与纯粉占位肖像；归因与前端 `RealtimePlayback` 实现（`VideoFrameQueue.takeDue` 丢弃 `< mediaTime-120ms`、`handleAudioFrame` 35ms 迟到丢弃）吻合，非 bridge JPEG 问题。修复建议（latest-frame 降级/重锚定/自适应 jitter buffer/首帧等待态/必要时降 JPEG quality/排查隧道限速）合理，已同步 front（M7-03 待跟进）。

## 3. M7-02 云 GPU 指南（APPROVE）

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 文件与规格 | PASS | `docs/guides/cloud-gpu-guide.tex`（1138 行）+ `.pdf`；`ctexart` 11pt A4、`fontset=windows`、Times/Arial/Consolas、geometry/fancyhdr/titlesec/ctex、目录、页眉页脚、TikZ 2 幅、booktabs/tabularx/longtable、listings、tcolorbox；PDF 30 页，36,602 字符 |
| 内容覆盖 | PASS | 9 章覆盖导论与拓扑、SSH/端口转发/ProxyJump/无外网代理、GPU 架构/显存/兼容链、环境与监控、下载/传输/SHA-256、训练/推理架构/并行/checkpoint/帧流式、FLOPs/6ND/MFU/实测校准、后台运维/排错速查表、交付清单/术语表/延伸阅读；与 M7-02 任务 a–g 主题一致 |
| 数学/事实抽查 | PASS | 7.2 算例复核：`6ND=6×7e9×65536=2.75e15 FLOPs`、/99 TFLOPS≈27.8s、1e9/65536≈15,259 步×32s≈5.65 天均正确；推理 `BW/(b_w N)` 算例 700/14=50 token/s 正确；SSH 端口转发/反向代理/`NO_PROXY` 用法正确；无错误命令/危险建议（强调 `127.0.0.1` 绑定、禁止共享节点 `sudo`/`0.0.0.0` 暴露） |
| 独立编译复现 | PASS（有 P2 差异） | 复制 `.tex` 至临时目录，用 MiKTeX 25.12 XeLaTeX 连续 3 次 `-interaction=nonstopmode -halt-on-error`：**3 次 rc=0，最终 30 页、36,602 字符**（与仓库 PDF 页数/字符数一致）；0 个 `!` 错误、0 个缺失字符、无未定义引用；辅助文件未入库 |
| 排版日志 | P2 差异 | 独立日志有 **4 处 overfull hbox**（6.58pt lines 333-334；12.40pt line 589；6.65pt line 958；2.27pt lines 1055-1056）以及 1 条 `FangSong/m/it` 字体形状回退提示；报告写“1 处 12pt 可忽略 overfull hbox”，数量描述不准确。4 处均较小（≤12.4pt≈4.4mm），不影响内容可读性/30 页结构，但建议后续修正（见 P2-1） |
| 占位符/脱敏 | PASS | PDF 提取文本与 `.tex` 均含 `<JUMP_HOST>`、`<NODE_IP>`、`<SSH_PORT>` 等占位符；无真实 IP/账号/密码/授权码；`127.0.0.1` 为通用回环示例属正常教学 |

## 4. P2 建议（不阻塞 APPROVE）

1. **M7-02 排版/报告数字对齐**：`docs/guides/cloud-gpu-guide.tex:589`（12.4pt overfull）、`:333-334`、`:958`、`:1055-1056` 建议微调断行/`\sloppy`/表格列宽或代码块换行；同时把 `gpu_workers/reports/M7-gpu-guide.md` 的“1 处 overfull”改为实际 4 处（或修复后写 0 处）；`FangSong` 斜体回退可显式设置 `\setCJKfamilyfont{zhfs}[AutoFakeSlant=0.2]{FangSong}` 或避免 `\textit` 中文，消除字体形状警告。
2. **`gpu_workers/tests/ws_frame_audit.py` 审计严谨性**：脚本计算了 `video_unique_hashes` 与 `audio_duration_ms_evt` 但未将其纳入 `problems`；建议增加 `video_unique_hashes == n_video`（防重复帧）和 `done_ms == n_video * 40`（与 `reply.done` 事件对齐）断言，并考虑对 `0x02` 首帧/tick 完整性与 `0x03` 首帧 `AI GENERATED` 水印做检查；这样报告中的“全唯一/时长对齐”由脚本强制保证而非仅靠输出观察。当前实测数据（408 唯一、16320=408×40）本身与报告一致，不影响本次结论。
3. **报告隐私卫生**：`M7-investigation.md` 含真实用户/底档短 ID（`fdfab`、`5d918`、`4584df7d`）与本地 Windows 路径（`C:/Users/lings/...`、`D:/Sentiluna/data/tmp/m7-*`）；非密钥/连接信息，不触发一票否决，但建议后续报告统一用 `<USER_A>`/`<PERSONA_ID>` 与 `<LOCAL_DIR>` 脱敏（`M7-gpu-guide.md` 中 `C:/Users/lings/...` 同样可替换为 `<MIXTEX_BIN>`）。

## 5. 结论与后续

- **M7-01 APPROVE**：排查报告证据链完整、根因判定与修复方案评估合理；音色克隆需后续引擎层独立任务，M7 期间产品侧不得宣称已实现克隆；实时视频问题归因公网抖动 + 前端 stale 策略，已同步 front（M7-03 待审）。
- **M7-02 APPROVE**：LaTeX/PDF 30 页内容完整、脱敏合规、可独立复现编译；仅存在 4 处轻微 overfull 与 1 条中文字体形状警告及报告数量描述偏差，列为 P2。
- M7 最终总结论待 Muse-front 的 M7-03 修复提交并复审后输出 `reviews/M7-review.md`。

## 6. P2 闭环复核（commit `8f188fb`，2026-12-29）

- 结论：**前次 §4 的 3 条 P2 均已关闭（APPROVE 维持）；M7-01/02 无遗留阻塞项。**
- P2-1 排版（已修复）：独立复制 `.tex` 到临时目录，MiKTeX 25.12 XeLaTeX 连续 3 次 `-interaction=nonstopmode -halt-on-error` → **3 次 rc=0，最终 30 页**，日志 **0 个 `!` 错误、0 处 Overfull hbox、0 个缺失字符、0 个 LaTeX 未定义引用**；此前 `FangSong/m/it` 字体形状回退已通过去掉 listing 注释 `\itshape` 消除（日志中唯一 `ImportError: undefined` 是代码清单文本，非 LaTeX 引用）。`M7-gpu-guide.md` 已同步为 30 页 / 0 overfull / 0 缺失字符 / 0 回退 / 无未定义引用，PDF 509,964 bytes（约 498 KiB）。仓库 PDF 为本轮重编产物。
- P2-2 审计脚本（已修复）：`gpu_workers/tests/ws_frame_audit.py` 新增 `video_unique_hashes != n_video` 与 `done_ms != n_video * 40` 两项 `problems` 断言，语法检查通过；报告记录 node-3 复跑 **720 audio / 360 video / 360 unique / alignment_bad=0 / audio_duration_ms=14400** 且 `rc=0`，报告原有 816/408 样本为更早一次审计记录，仍与旧输出一致（建议后续可把最新 720/360 复跑一并记入报告，属可选）。
- P2-3 隐私卫生（已修复）：全仓扫描 `fdfab`、`5d918`、`4584df7d`、`lings`、`D:/`、`C:/`、`47.102` 在 `M7-*.md` / `.tex` / `ws_frame_audit.py` 中均无命中；报告已改为 `ref_A/ref_B`、`线上测试底档`、`临时抓帧目录`、`GPU 节点` 等占位；环境密钥/IP 扫描仍为 0。
- 范围：commit `8f188fb` 仅修改 `docs/guides/cloud-gpu-guide.{tex,pdf}`、`gpu_workers/reports/M7-{investigation,gpu-guide}.md`、`gpu_workers/tests/ws_frame_audit.py`，仍在授权范围内；未改后端/前端/契约。
- 遗留：M7 最终总结论仍待 Muse-front M7-03（公网抖动降级/重锚定/首帧等待态）交付后写入 `reviews/M7-review.md`；音色克隆引擎修复（A/B 方案）仍需单独立项，M7 期间产品不得宣称克隆能力。
