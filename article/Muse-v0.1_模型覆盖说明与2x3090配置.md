# Muse-v0.1 模型覆盖说明与 2×3090 硬件配置（最高优先级工程约束）

> **文档作用**：本文档专门用于给编码 Agent 团队修正旧版 PRD 中已过时的模型选型。  
> **冲突优先级**：**① 本文档（模型与硬件配置） ＞ ②《Muse-v0.1_多Agent协作与接口契约规范.md》（目录与接口规范） ＞ ③《Sentiluna门户与Muse模型体验_PRD.md》（下称 PRD v2.3） ＞ ④ 其他参考 PDF**。  
> **非商用科研前提**：本系统为中国地质大学（CUG）课题组内部及非商业科研预览使用，禁止接入任何真实支付或充值收费逻辑。

---

## 1. 对 PRD v2.3 的覆盖与保留范围

| PRD v2.3 内容 | 在 Muse-v0.1 中如何处理 |
| --- | --- |
| **Ch11.9 / D1 中「Muse 第一个模型 = CTEG（53 维 FLAME 系数 + Three.js 灰模 3D 头）」** | **作废，Muse-v0.1 不实现 CTEG 管线**，不安装 PyTorch3D、不下载 FLAME albedo、不跑 53 维 PCA 回归器。接口枚举中预留 `engine_type` 扩展位即可 |
| **模式 1 级联链（外部 ASR → 文本 LLM → 独立 TTS → 2D）** | **不进 P0 实现**，只在接口枚举中预留 `interaction_mode = 'cascade'`（P0 只实现并验收 `interaction_mode = 'voice_direct'`） |
| PRD 其余内容（品牌 5 系列 `Mirror / Muse / Mind / Sense / World`、美学色板与字重、移动端竖屏规范、登录/角色/通行票权限、数据库命名规范 Ch15、后端架构 Ch21、安全与同意弹窗、非商用审计） | **继续有效，必须遵守**（与本文档冲突的模型细节除外） |
| 第 5 个系列命名 | 固定为 **`World`**，不改名 |

---

## 2. Muse-v0.1 P0 必须交付的产品能力

1. **角色底档（`bg` / `persona_profiles`）定制与管理**
   - 用户可创建角色底档：上传 **1 张参考肖像图**（JPG/PNG/WebP）+ **1 段参考录音**（WAV/MP3/OGG，建议 3～15 秒清晰人声）。
   - 字段必须包含肖像文件键、参考录音文件键、`is_voice_consent_verified`（布尔，默认 `false`）、`voice_consent_at` 等（命名遵循 PRD Ch15）。
   - **音色克隆安全闸（P0 最小实现）**：`is_voice_consent_verified = false` 的角色底档**禁止开启参考录音音色克隆**。P0 验证流程最小闭环：前端展示一段系统随机生成的授权句（含随机 4 位数字）→ 用户现场录音朗读 → 后端 ASR（可用轻量 Whisper / SenseVoice / faster-whisper 模型）比对授权句文本相似度达标 → 置 `is_voice_consent_verified = true`。（声纹同人嵌入比对可作为 P1 增强，不阻塞 P0，但授权文本核验 P0 必须有。）
   - 用户只能查看/修改/删除**自己的**角色底档（防 IDOR 越权）；删除角色时级联删除存储中的肖像与参考录音。
2. **语音直通对话工作台（`interaction_mode = 'voice_direct'`）**
   - 主链路严格为：**用户聊天音频 → ⑤ MiniCPM-o 4.5 → 数字人回复语音流 → ④ SoulX-FlashHead Lite（绑定该角色的参考肖像）→ 2D 视频帧流 + 回复语音**。
   - **无中间文字接缝**：主生成链路中不得出现外部 ASR 文本字符串接力、不得外部接独立 TTS；不得把文字输入给 ④。文字仅作为只读旁路（前端可选显示实时字幕、后端写只读审计日志）。
   - **交付形态**：P0 同时支持两种 `delivery_type`：
     - `realtime_stream`：实时流式会话（语音进、2D 视频流 + 语音出；默认半双工流式语音模式 + 用户打断按钮/语音打断检测）。
     - `turn_mp4`：按轮生成 MP4 降级档（用户发一段语音 → 后台跑完一轮 → 返回带音轨的 MP4 和回复文字，便于弱网或实时链路调试时使用）。若两种形态工期冲突，`turn_mp4` 优先打通作为保底，再接 `realtime_stream` 流式增强，两者共用模型引擎。
   - 生成结果页面必须带「AI 生成」可见标识/水印；默认 `is_download_allowed = false`（后台可配置）；页面显著标注非商业科研预览。

---

## 3. 两个核心模型的精确技术规格（Muse-model 必读）

| 项 | ⑤ MiniCPM-o 4.5（语音直通核心） | ④ SoulX-FlashHead Lite（2D 肖像渲染器） |
| --- | --- | --- |
| 参数量与论文 | 9.34B；arXiv:2604.27393（https://arxiv.org/abs/2604.27393） | 1.3B；arXiv:2602.07449（https://arxiv.org/abs/2602.07449） |
| 权重与代码来源 | HuggingFace / ModelScope `openbmb/MiniCPM-o-4_5`（Apache-2.0） | GitHub / HF `Soul-AILab/SoulX-FlashHead`（代码 Apache-2.0；Lite 用 LTX-VAE） |
| **推理引擎强制要求** | **必须使用 OpenBMB 官方 `llama.cpp-omni` 分支/框架**（不是原版 llama.cpp！）。论文 Table 12 实测 RTX 4090 上：PyTorch INT4 全双工 RTF 1.26 不能实时；`llama.cpp-omni` INT4 RTF 0.21、显存 11GB；FP16 RTF 0.27、显存 19GB。下载 GGUF 与编译步骤先读官方仓库 README 的 `llama.cpp-omni` 章节，核实确切模型文件清单后再下载 | **必须常驻进程加载一次权重并预热**（禁止每次请求 subprocess 重跑 `inference.py`）。封装 `SoulX-FlashHead` 官方推理类为常驻引擎，输出 512×512 @ 25fps 帧。Lite 需 LTX-VAE 权重与 Wav2Vec 音频编码器权重，严格按官方 README 配置路径准备 |
| 输入处理 | 用户 16kHz 单声道语音；`ref_voice` 放在多模态系统提示的音频提示位置（与文本人设提示配合）。无需外部 ASR 文本稿传入主链路 | 音频输入**统一重采样为 16kHz 单声道**（用 `torchaudio.transforms.Resample` 或 `scipy.signal.resample_poly`，禁止直接抽点降采样）。参考肖像在会话开始时预编码一次 LTX-VAE 潜变量缓存，多轮复用 |
| 输出处理 | 回复语音波形流（输出采样率以推理配置为准，送 ④ 前重采样到 16kHz）；并行文字 token 流仅作只读字幕/日志 | 输出 25fps 图像帧（JPEG 编码下发或 numpy/Tensor 帧）；以音频时钟对齐：25fps 下每帧精确对应 **640 个 16kHz 音频采样点（40ms）** |

---

## 4. 本地 2× RTX 3090（各 24GB，共 48GB）部署拓扑

- **GPU 0（`CUDA_VISIBLE_DEVICES=0`）**：只跑 ⑤ MiniCPM-o 4.5 推理服务（`llama.cpp-omni` server）。
  - 默认配置：`llama.cpp-omni` **INT4**（权重大约 11GB，剩余显存极充裕）；若实测音质不足且上下文限制在 8k～12k token，可改 **FP16**（约 19GB + KV cache 每 1k token 约 0.14GB）。建议上下文 `n_ctx` 设 8192～12288，禁止默认拉满 40k。
- **GPU 1（`CUDA_VISIBLE_DEVICES=1`）**：只跑 ④ SoulX-FlashHead Lite 常驻 Python Worker 服务（独立 Python 虚拟环境，见下）。
- **两个模型之间是独立进程，禁止跨卡张量并行**：⑤ 进程只把**回复语音 PCM 分块 + session_id + 相对时间戳**通过本机回环 TCP（`127.0.0.1`）发送给 ④ 进程或后端转发。**不使用 NVLink 假设，不使用 Unix Domain Socket**（Windows 原生环境不兼容）。
- **Python 虚拟环境隔离（强制）**：
  - 后端 `backend/` 用独立轻量虚拟环境（Python 3.12，纯 FastAPI/DB/httpx，**不安装 PyTorch / CUDA**），模型 Worker 作为后端调用（或通过队列/流桥接）的独立网络服务。
  - 模型 Worker `gpu_workers/` 用独立的模型虚拟环境（严格按 FlashHead 官方 README 要求的 Python / PyTorch / CUDA 版本建环境；如 `llama.cpp-omni` 用 C++ 编译二进制，则直接编译运行，避免与 FlashHead 的 PyTorch 依赖互相冲突）。
- **Windows 开发环境特别约束**：项目路径为 `D:\Sentiluna\Muse\Muse-v0.1`。
  - 所有代码读写文件必须显式写 `encoding='utf-8'`（中文 Windows 默认 cp1252/GBK 会导致 JSON/字幕乱码崩溃）。
  - 路径一律使用 `pathlib.Path`，禁止硬编码 Linux 路径或字符串拼接 `\\`。
  - 所有服务默认绑定 `127.0.0.1`（内网跨机测试再改为配置项），前端不直接访问模型 Worker 端口，只访问后端。
- **预热与健康检查**：Worker 启动后必须跑一次预热推理（含 torch.compile 编译与首块生成），预热未完成前健康检查 `/health/ready` 返回 **503**，完成后才返回 **200**（带 GPU 编号、当前显存占用、模型版本）。单路实时会话并发上限默认 `max_concurrency = 1`（避免多会话上下文混叠与显存超限）。

---

## 5. 模型权重与密钥不要放进 `article`

- `article/` 只放**给 Agent 阅读的 Markdown / PDF 文档**。
- 模型权重统一放在仓库外目录（如 `D:\Sentiluna\models\MiniCPM-o-4_5\`、`D:\Sentiluna\models\SoulX-FlashHead\`），路径通过根目录 `.env` 配置（`.env.example` 提交占位，`.env` 加入 `.gitignore`）。
- 密码、JWT 密钥、初始管理员密码一律只写本地 `.env`，严禁写入 `article` 或任何提交进 git 的文件。
