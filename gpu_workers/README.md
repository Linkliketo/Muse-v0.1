# gpu_workers - Muse-v0.1 模型推理服务（Muse-model 独占）

本目录包含 ⑤ MiniCPM-o 4.5（语直通大脑，GPU 0）与 ④ SoulX-FlashHead Lite（2D 肖像渲染器，GPU 1）的部署脚本、隔离环境规划与常驻推理服务代码。后端 `backend/` 不安装 PyTorch/CUDA，只通过 `127.0.0.1` HTTP/WebSocket 调用本目录启动的常驻进程。

## 目录结构

```text
gpu_workers/
├─ README.md                     本文件
├─ config/workers.example.env    模型服务额外配置（路径/文件名/预热参数）
├─ requirements/flashhead-worker.txt  FlashHead 独立 venv 依赖（Python 3.10 + torch 2.7.1 cu128）
├─ scripts/
│  ├─ download_manifest.json     模型文件清单（路径、字节数、HF/ModelScope 仓库与固定 revision）
│  ├─ download_models.py         可续传下载脚本（ModelScope / hf-mirror / huggingface）
│  ├─ build_llama_omni.ps1       原生 Windows CUDA 编译 OpenBMB/llama.cpp-omni（server + cli）
│  ├─ setup_flashhead_venv.ps1   创建 gpu_workers/.venv-flashhead 并安装依赖
│  └─ probe_env.ps1              环境探测（Windows 版本/GPU/驱动/工具链/WSL2）
├─ services/
│  ├─ omni_client/               M2: 封装 llama-omni-server（18090）的会话客户端（暂缓）
│  ├─ flashhead_worker/          M2: FlashHead Lite 常驻引擎（预热 + LTX-VAE 肖像缓存 + 25fps，暂缓）
│  ├─ session_bridge/            M2/M3: 127.0.0.1:18091 会话桥接服务（HTTP + WS，帧协议，暂缓）
│  └─ asr/                       M1: 授权核验 CPU ASR 常驻服务（faster-whisper，127.0.0.1:18091，已实现）
├─ tests/                        单元/冒烟测试（M1+）
├─ reports/                      env-report.md、model-manifest.md、M0-model.md 及后续测试报告
└─ docs/reference/               官方 README 快照（对照用，不含权重）
```

## 硬件与进程拓扑（2x RTX 3090 24GB）

```text
GPU 0 (CUDA_VISIBLE_DEVICES=0): llama-omni-server.exe 监听 127.0.0.1:18090
        OpenBMB/llama.cpp-omni @ a64932ec, MiniCPM-o 4.5 GGUF Q4_K_M (INT4) + n_ctx 8192
GPU 1 (CUDA_VISIBLE_DEVICES=1): session_bridge (FastAPI/uvicorn) 监听 127.0.0.1:18091
        同进程常驻 FlashHead Lite 引擎（Python 3.10 venv，权重只加载一次，启动做 torch.compile 预热）
        通过本机 HTTP/SSE 调用 18090，只把回复音频 PCM（重采样 16kHz）送 ④
```

- 两模型是独立进程，无跨卡张量并行，不依赖 NVLink，不用 Unix Domain Socket。
- 端口冻结：⑤ `18090`，④/会话桥接 `18091`；前端绝不直连。
- 权重在仓库外：`D:/Sentiluna/models/MiniCPM-o-4_5/`、`D:/Sentiluna/models/SoulX-FlashHead/`、`D:/Sentiluna/models/wav2vec2-base-960h/`，由 `scripts/download_models.py` 下载，绝不入 git。
- `/health/ready` 规则：常驻引擎 warmup（含 torch.compile 首块推理）完成前返回 503，完成后 200，并带 GPU 编号、显存占用与模型版本。

## 快速开始（在目标 2x3090 主机上）

所有命令在 `gpu_workers/` 目录下执行（PowerShell 或 Git Bash 均可）。根目录 `.env` 从 `.env.example` 复制，路径与本文件的 `config/workers.example.env` 对齐。

### 1. 探测环境

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\probe_env.ps1
```

输出写入 `reports/env-probe.txt`（UTF-8）。要求：Windows 11 或 WSL2 Ubuntu 22.04/24.04、NVIDIA 驱动 >= 570（CUDA 12.8 运行时）、两张 RTX 3090 在 `nvidia-smi -L` 中依次编号 0/1。

### 2. 下载模型权重（约 15.9GB）

```powershell
# 国内优先 ModelScope（默认）；也可用 --source hf-mirror
python scripts\download_models.py --source modelscope --dry-run
python scripts\download_models.py --source modelscope
python scripts\download_models.py --verify-only

# 可选：额外下载 FP16 / Q8_0 LLM 文件以做音质对比
python scripts\download_models.py --source modelscope --only omni --with-optional
```

脚本按 `scripts/download_manifest.json` 校验文件字节数，失败可重跑（`curl -C -` 断点续传）。详细清单见 `reports/model-manifest.md`。

### 3. 编译官方 llama.cpp-omni（GPU 0）

要求：Visual Studio 2022 C++ 工具链、CMake、Ninja、CUDA Toolkit 12.4 或 13.3（官方 Windows CI 矩阵）。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_llama_omni.ps1 `
    -SrcRoot D:\Sentiluna\code\llama.cpp-omni
```

产物：`build\bin\Release\llama-omni-server.exe` 与 `llama-omni-cli.exe`（固定提交 `a64932ec615e1463158129feaf2f0752d0c07a2e`，即 tag `main-b281-a64932e`）。首次编译预计 10-30 分钟（取决于 CPU 核数与是否启用 ccache）。

### 4. 创建 FlashHead 独立 venv（GPU 1）

要求：Python 3.10（`conda create -p .venv-flashhead python=3.10` 或 `py -3.10`），torch 2.7.1 + torchvision 0.22.1 cu128。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_flashhead_venv.ps1
```

### 5. 启动服务（M2 起提供）

```powershell
# GPU 0: llama-omni-server（令牌/路径从 .env 读取）
$env:CUDA_VISIBLE_DEVICES="0"
& $env:LLAMA_OMNI_SERVER_BIN --host 127.0.0.1 --port 18090 `
    --model "$env:MINICPMO_MODEL_DIR\MiniCPM-o-4_5-Q4_K_M.gguf" --ctx-size 8192 -ngl 99

# GPU 1: 会话桥接 + FlashHead 常驻引擎
$env:CUDA_VISIBLE_DEVICES="1"
& .venv-flashhead\Scripts\python.exe -m services.session_bridge.main
```

具体启动入口、接口与测试命令在 M2/M3 交付后更新到本节及 `services/*/README.md`。

## 关键工程约束（实现时必须遵守）

1. ⑤ 必须使用 OpenBMB 官方 `llama.cpp-omni`，编译目标 `llama-omni-server` / `llama-omni-cli`；禁止原版 llama.cpp；默认 INT4（Q4_K_M，约 11GB 显存），上下文 8192（范围 8192-12288），FP16 可选但不默认。
2. ④ 必须常驻进程加载一次权重并预热（含 `torch.compile`，首启可能数分钟）；禁止每轮请求 subprocess 重跑 `inference.py`。
3. 音频统一高质量重采样为 16kHz 单声道（`scipy.signal.resample_poly` 或 `torchaudio.transforms.Resample`），禁止直接抽点；25fps 下每帧精确对应 640 个 16kHz 采样点（40ms）。
4. 肖像 LTX-VAE 潜变量在会话初始化时编码一次并缓存，多轮复用；参考录音音色通过 `omni_init.voice_audio` 注入，不要求用户提供文字稿。
5. 主链路无文字接缝：文字 token 只作只读字幕/审计旁路，不送入 ④；不实现 cascade 模式，不实现 CTEG/Three.js 53 维管线。
6. Windows 规则：全部用 `pathlib` 与显式 `encoding='utf-8'`；服务绑定 `127.0.0.1`；`max_concurrency` 默认 1。
7. 权重与密钥不入 git；`.env`、venv、third_party、日志均在 `.gitignore` 中。

## M2 会话桥接与 turn-mp4（已实现，2026-12-28 上线）

- 远端 GPU 主机（node-3）：GPU0 `llama-omni-server`（`127.0.0.1:18090`）常驻 + GPU1 `session_bridge`（FlashHead Lite，`127.0.0.1:18091`）常驻；后端经 SSH 隧道把 `127.0.0.1:18092` 映射到 bridge（M1 ASR 独立保留在 `127.0.0.1:18091`）。
- 启动脚本：`scripts/run_omni_remote.sh`（GPU0，读 `$HOME/code/llama.cpp-omni/build/bin/llama-omni-server` 与 `$HOME/data/Muse/models`）与 `scripts/run_bridge_remote.sh`（GPU1，`$HOME/conda-envs/flashhead`）。
- 接口：`GET /health/ready`、`POST /v1/sessions`、`POST /v1/sessions/{worker_session_id}/turn-mp4`（JSON base64 WAV/MP4 + reply_text）、`DELETE /v1/sessions/{worker_session_id}`，字段对齐 `contracts/internal-model-api.md` v0.2-M2；详见 `services/session_bridge/README.md` 与 `reports/M2-model.md`。
- 远端环境要点：FlashHead 用 `torch 2.6.0+cu118 + xfuser 0.4.3 + av 14.2.0`（驱动 535 / glibc 2.17 兼容，替代官方 2.7.1+cu128）；`llama.cpp-omni` 固定提交 `a64932ec` 并带 3 处最小构建补丁（见 `reports/M2-model.md` §3）；`miniCPM-o Q4_K_M` 必须 sha256 校验（`1237a97e…`）。
- 3 轮实测：create 5.0s；turn 6.2–21.8s；输出 512×512@25fps H.264+AAC MP4；显存 GPU0 11.96GB / GPU1 6.26GB。

## M1 授权核验 CPU ASR 服务（已实现）

- 位置：`services/asr/`（FastAPI + faster-whisper small int8），独立环境 `.venv-asr`（Python 3.12），模型权重 `D:/Sentiluna/models/faster-whisper-small`（`download_models.py --only asr` 下载，约 464 MB）。
- 端口：`127.0.0.1:18091`（`GET /health/ready` 加载前 503/完成后 200；`POST /v1/verify-consent` 支持 multipart 与 JSON base64）。
- 一条命令启动：`powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_asr.ps1`（首次先跑 `scripts\setup_asr_venv.ps1` 与 `download_models.py --source modelscope --only asr`）。
- 详细字段、错误码与测试命令见 `services/asr/README.md`，交付记录见 `reports/M1-model.md`。

## 里程碑

- M0（已完成）：环境探测、官方下载清单核对、可复现下载/编译/建环境脚本与目录骨架。
- M1（已完成）：授权核验 CPU ASR 常驻服务（127.0.0.1:18091）；`contracts/internal-model-api.md` v0.1-M1 对齐并通过 PR 审查。
- M2（已完成）：node-3 GPU0 llama.cpp-omni + GPU1 FlashHead Lite 常驻 bridge，跑通 `turn-mp4` 3 轮真机链路，记录显存/延迟/RTF（见 `reports/M2-model.md`）。
- M3：§5.2 对齐的实时流式接口与打断取消（12 字节大端头 `>B3xQ`，frame_type 0x01/0x02/0x03），会话亲和、空闲超时释放、打断清队列。
