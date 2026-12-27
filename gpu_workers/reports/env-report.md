# M0 环境探测报告（MUSE-M0-03）

- 探测时间：2026-12-27 21:36 (+08:00)
- 探测脚本：`gpu_workers/scripts/probe_env.ps1`
- 原始输出：`gpu_workers/reports/env-probe.txt`（UTF-8）
- 探测位置：当前 Muse-v0.1 工作目录所在主机（`D:\Sentiluna\Muse\Muse-v0.1`）

## 1. 主机与运行环境实测

| 项 | 实测结果 |
| --- | --- |
| 操作系统 | Microsoft Windows 11 家庭版中文版，Version 10.0.26300，Build 26300（原生 Windows） |
| CPU / 内存 | Intel Core Ultra 5 125H，14 核 18 线程；内存 15.5 GB（探测时可用约 0.5 GB） |
| 磁盘 | D: 可用 140.2 GB（已用 591.4 GB）；C: 可用 7.9 GB（已用 192.1 GB）→ 权重必须放 D: |
| GPU | **仅 1 块核显 Intel(R) Arc(TM) Graphics，驱动 32.0.101.9033，共享显存约 4 GB** |
| NVIDIA GPU | `Win32_PnpDevice` 未发现任何 NVIDIA/GeForce/RTX 显示设备 |
| NVIDIA 驱动 / nvidia-smi | **不存在**；`C:\Windows\System32\nvidia-smi.exe`、`C:\Program Files\NVIDIA Corporation` 均不存在，PATH 中也无 `nvidia-smi` |
| CUDA Toolkit | 未安装（`nvcc` 不在 PATH；`C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA` 不存在） |
| Python | 系统 Python 3.12.4（`C:\Users\lings\AppData\Local\Programs\Python\Python312\python.exe`）；Miniconda Python 3.13.13（`D:\Miniconda3`），conda 可用；`py -0p` 仅有 3.12 / 3.14，**无 Python 3.10**（需 conda 新建 3.10 环境） |
| C++ 工具链 | `cmake`、`ninja` 均不在 PATH；`C:\Program Files\Microsoft Visual Studio\2022` 与 `18` 目录存在，但未找到标准 `VC\Auxiliary\Build\vcvars64.bat` 与 `vswhere.exe`，**当前不可直接编译 CUDA 工程** |
| FFmpeg | `ffmpeg` / `ffprobe` 不在 PATH（FlashHead 合成 MP4 需要，可用 `imageio-ffmpeg` 自带二进制或单独安装） |
| Git / curl | git 可用；curl.exe 在 `C:\Windows\System32\curl.exe`（Python 脚本已实测可调用） |
| WSL2 | 已启用 WSL2，存在两个发行版：`Ubuntu-20.04`（默认，探测时 Stopped，version 2）与 `Ubuntu`（探测时 Running，version 2）；未验证 CUDA 透传（本机无 NVIDIA GPU） |

**结论 1（关键）**：当前主机是 Intel Arc 核显笔记本，**不是 2× RTX 3090 部署主机**，无法在本机完成 GPU 模型实测、显存/RTF 测量与 `nvidia-smi` 验证。M0 的环境与下载清单已完成；M2 的引擎实测必须切换到实际 2×3090 主机（或由 captain 提供可访问的 GPU 主机/远程执行方式），这是 M2 的前置阻塞项。

## 2. `llama.cpp-omni` 目标环境可编译性结论

### 2.1 官方仓库与构建目标核对

- 官方仓库：`https://github.com/OpenBMB/llama.cpp-omni`（默认分支 `main`，核对提交 `a64932ec615e1463158129feaf2f0752d0c07a2e`，2026-10-19，tag `main-b281-a64932e`）。
- 该提交包含 `tools/server/server-omni.cpp` 与 `tools/server/CMakeLists.txt` 的 `llama-omni-server` 目标（独立 omni HTTP API），以及 `tools/omni/omni-cli.cpp` 的 `llama-omni-cli`。**构建目标必须是指定 `llama-omni-server` 与 `llama-omni-cli`**（仅构建默认目标不一定产出 server）。
- 官方 README 的 HTTP 集成章节引用了 `tc-mb/llama.cpp-omni` 的 `feat/web-demo` 分支；该分支当前已不存在（仓库现有 `master`/`app/comni-*` 等分支）。官方的 `OpenBMB/llama.cpp-omni@a64932ec` 自身已带 `llama-omni-server`（`/v1/stream/omni_init`、`/v1/stream/prefill`、`/v1/stream/decode`、`/v1/stream/break`），**M2 以 OpenBMB 仓库该提交的 `server-omni.cpp` 路由与字段为准**，不切换到原版 llama.cpp，也不依赖第三方 fork。

### 2.2 原生 Windows + CUDA 编译方式

- 官方 Windows CUDA CI（`.github/workflows/build-cuda-windows.yml`）在 `windows-2022` runner 上验证：
  - CUDA Toolkit 矩阵：`12.4` 与 `13.3`；
  - Visual Studio 2022 `vcvarsall.bat x64`；生成器 `Ninja Multi-Config`；`-DCMAKE_BUILD_TYPE=Release`；
  - 关键开关：`-DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_BORINGSSL=ON -DGGML_NATIVE=OFF -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON -DGGML_CUDA=ON -DGGML_RPC=ON`（CUDA 13.3 额外加 `-DGGML_CUDA_CUB_3DOT2=ON`）；
  - 构建命令：`cmake --build build --config Release --target llama-omni-server --target llama-omni-cli -j`。
- 已固化到 `gpu_workers/scripts/build_llama_omni.ps1`（固定提交 `a64932ec...`，自动定位 VS2022 `vcvars64.bat`）。目标主机需准备：NVIDIA 驱动、CUDA Toolkit 12.4 或 13.3、VS2022 C++ 桌面工具链、CMake 3.29+、Ninja、Git。
- 预计耗时：首次配置 + 编译约 10–30 分钟（笔记本/低核数 CPU 更久；启用 ccache 可显著缩短二次编译）。官方另在 `tc-mb/llama.cpp-omni` Releases 提供 Windows Comni 一键安装包，但本项目按约束从 OpenBMB 官方源码编译，不依赖预编译包。
- 显存预算（官方 README + 论文）：Full Omni Q4_K_M 模型文件约 8 GB、预计显存约 9–11 GB；Q8_0 约 11 GB 文件 / 约 13 GB 显存；F16 约 18 GB 文件 / 约 20 GB 显存。默认 INT4(Q4_K_M) + `n_ctx=8192` 在 24 GB 的 RTX 3090 上余量充足；FP16 需限制 8k–12k 上下文。

### 2.3 本机可编译性

**不可编译/不可运行**：本机无 NVIDIA GPU、无 NVIDIA 驱动、无 CUDA Toolkit、无 CMake/Ninja、无完整 MSVC Build Tools。`build_llama_omni.ps1` 未在本机实际构建，仅完成脚本语法与官方 CI 参数核对；实际编译与运行留待 2×3090 目标主机。

## 3. SoulX-FlashHead Lite 环境要求逐条对照

官方 GitHub README（`Soul-AILab/SoulX-FlashHead` main @ `8ca0f753181ec972eb6eff8455638f0878a74317`，2026-12-08）与 `requirements.txt` 要求：

| 官方要求 | 版本/命令 | 本机现状 | 目标主机计划 |
| --- | --- | --- | --- |
| Python | `conda create -n flashhead python=3.10` | 无 3.10（有 3.12/3.13/conda） | conda 创建 `gpu_workers/.venv-flashhead`（Python 3.10），见 `scripts/setup_flashhead_venv.ps1` |
| PyTorch / torchvision | `torch==2.7.1 torchvision==0.22.1`，`--index-url https://download.pytorch.org/whl/cu128` | 未安装 | 与官方一致，装在独立 venv，不污染 `backend/` |
| requirements.txt | `diffusers>=0.34.0`、`transformers==4.57.3`、`tokenizers>=0.20.3`、`accelerate>=1.8.1`、`xfuser>=0.4.3`、`mediapipe==0.10.9`、`opencv-python-headless`、`imageio`、`imageio-ffmpeg`、`librosa`、`pyloudnorm`、`scikit-image`、`loguru`、`easydict`、`ftfy` 等 | 未安装 | 见 `requirements/flashhead-worker.txt`（裁剪掉 gradio/flask/decord/xformers/nvidia-nccl-cu12 等 worker 不需要或仅 Linux 的包） |
| FlashAttention | `flash_attn==2.8.0.post2 --no-build-isolation`（或下载 wheel） | 未安装 | **Windows 无官方 wheel**；代码 `flash_head_model.py` 在 `flash_attn` 与 `sageattention` 均缺失时回退 `torch.nn.functional.scaled_dot_product_attention`，M2 先走 SDPA 回退并实测速度；SageAttention 2.2.0 可选 |
| FFmpeg | `apt-get install ffmpeg` 或 conda `ffmpeg==7` | 无 | 目标主机安装 FFmpeg（或 worker 仅用 `imageio-ffmpeg` 自带二进制做 MP4 封装） |
| 权重 | `SoulX-FlashHead-1_3B`（Model_Lite + VAE_LTX）与 `facebook/wav2vec2-base-960h` | 未下载 | `download_models.py` 下载（约 7.6 GB） |
| 硬件 | 单卡 RTX 4090 可实时（Lite 最高 96 FPS / 3 路 25+ FPS 流式） | 无 NVIDIA GPU | RTX 3090 24GB 单独跑 Lite，目标 25fps 流式；官方参数量 1.3B，显存预计 6–10 GB |
| 预热 | 代码默认 `COMPILE_MODEL=True`、`COMPILE_VAE=True`（`flash_head_pipeline.py` 内 `torch.compile`），官方第三方基准首启含编译约 155.7 s | 不适用 | 常驻进程启动做一次 warmup 并触发编译；`/health/ready` 在 warmup 完成前返回 503 |

### 3.1 关键风险：FlashHead 在原生 Windows 上的兼容性

1. `flash_attn` 无官方 Windows cu128 轮子；虽可回退 SDPA，但会损失部分吞吐（需在 3090 实测 25fps 是否够用）。
2. `torch.compile` 在原生 Windows 需要 Triton 支持（官方 Triton 不支持 Windows，需社区 `triton-windows` 或设置 `COMPILE_MODEL=False` / `COMPILE_VAE=False`）。关闭编译会拉长首块/单块耗时，需实测；若不可接受，建议把 GPU1 Worker 放到 WSL2 Ubuntu 22.04/24.04。
3. `requirements.txt` 含 `nvidia-nccl-cu12`（Linux-only，单卡用不到）、`decord`（示例/读视频用不到）、`mediapipe==0.10.9`（`flash_head/utils/facecrop.py` 在模块导入时即 `import mediapipe`，即使 `use_face_crop=False` 也会被 `flash_head_pipeline.py` 导入，**必须安装 mediapipe 或做延迟导入补丁**）、`gradio/flask`（仅 Demo 需要）。
4. 官方脚本面向 Linux（`inference_script_*.sh`），`generate_video.py` 每次启动重新加载权重；按约束我们在 M2 把它封装为常驻引擎，不直接调用该脚本。

## 4. 推荐部署方式与风险点

**推荐拓扑（目标 2×3090 主机）**：

- GPU 0（`CUDA_VISIBLE_DEVICES=0`）：原生 Windows 编译的 `llama-omni-server.exe`，监听 `127.0.0.1:18090`，MiniCPM-o 4.5 GGUF Q4_K_M，`n_ctx=8192`，`-ngl 99`，使用 `omni_init.voice_audio` 注入角色参考录音。
- GPU 1（`CUDA_VISIBLE_DEVICES=1`）：`gpu_workers/.venv-flashhead` 中运行的常驻 `session_bridge`（FastAPI，`127.0.0.1:18091`）内嵌 FlashHead Lite 引擎；只做 16kHz 重采样、25fps/640 采样点对齐、肖像 LTX-VAE 潜变量会话缓存、warmup 门控 `/health/ready` 与打断清队列。
- 备选：若原生 Windows 上 FlashHead 的 `torch.compile`/依赖（mediapipe/flash_attn）无法满足 25fps，则 **GPU 1 侧切到 WSL2 Ubuntu 22.04/24.04 运行 FlashHead Worker**（WSL2 已确认存在；需目标主机 NVIDIA 驱动支持 WSL2 CUDA 透传），保持 `127.0.0.1:18091` TCP 接口不变，后端无感知。是否跨 Windows/WSL2 边界调用 18091 需在目标主机验证 `localhost` 转发；必要时两模型都放 WSL2，或都放原生 Windows。
- 无论哪种方式，均遵守：两模型独立进程、只绑 `127.0.0.1`、不用 Unix Domain Socket、不做跨卡张量并行。

**风险点**：

1. **本机无 NVIDIA GPU**：以上 Windows/WSL2 选型在 M0 无法实测；M2 需 2×3090 主机实际执行 `scripts/probe_env.ps1`，以真实 `nvidia-smi -L`/CUDA 版本为准再定稿。
2. **官方 README 与分支漂移**：README 引用的 `tc-mb/llama.cpp-omni feat/web-demo` 已不存在；我们固定 OpenBMB `main @ a64932ec`。M2 需以该提交 `tools/server/server-omni.cpp` 实际路由/字段为准（`omni_init`/`prefill`/`decode` 等）再写客户端。
3. **FlashHead 原生 Windows 依赖**：见 §3.1；优先在目标主机验证，必要时 WSL2 兜底。
4. **FlashHead 首启预热**：`torch.compile` 编译可能需要数分钟（第三方 L40S 实测冷启动含编译约 235 s）；`/health/ready` 必须严格等 warmup 完成后才返回 200，启动脚本/后端超时需预留 ≥ 900 s。
5. **磁盘**：C: 仅剩 7.9 GB，所有模型、代码 checkout、venv 需放 D:（D: 剩余 140 GB，权重总计约 15.9 GB，另需 FP16 实验空间约 16 GB）。
6. **显存**：GPU0 Q4_K_M ~9–11 GB（24 GB 卡安全），FP16 ~20 GB 需 `n_ctx ≤ 12288`；GPU1 Lite ~6–10 GB；两卡独立，互不竞争。
