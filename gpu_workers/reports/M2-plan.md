# M2 部署方案（node-3，2×RTX3090 分卡部署，当前只准备不占卡）

- 日期：2026-12-28
- 状态：方案准备完成；本轮未安装环境、未下载远端权重、未启动任何 GPU 进程，未占用 GPU（只做了只读检查）。
- 连接信息按用户要求仅保存在本地 `C:\Users\lings\gpu-agent-context.md`，本文件不记录跳板机/节点 IP、账号、私钥路径。下文用 `$HOME` 指代远端家目录、`$DATA` 指代 `/data/users/<user>`（节点共享 GlusterFS 数据目录）。

## 1. node-3 只读摸底结论（2026-12-28）

| 项 | 实测 |
| --- | --- |
| OS / 内核 | CentOS 7（VERSION_ID=7），kernel 3.10.0-1160，**glibc 2.17**，x86_64 |
| CPU / 内存 | 64 vCPU；251 GiB 内存（探测时可用约 241 GiB） |
| GPU | **2 × RTX 3090 24GB（24576 MiB）**；驱动 535.309.01（驱动支持 **CUDA 12.2**）；探测时两卡均为 0 MiB / 0% util、无计算进程（可用） |
| 磁盘 / 挂载 | `/` xfs 888G，已用 332G，**可用 557G**；`$HOME` 在本地 `/`（非共享）；`$DATA` 为 GlusterFS 7.0T，已用 739G，**可用 6.3T**（跨节点共享）；`$HOME/data -> $DATA` |
| Slurm / 调度器 | 无（无 sbatch/squeue/module） |
| Conda / Python | `$DATA/miniconda3` 为 base（Python 3.9.18）；无共享 envs；conda 配置 Tsinghua 镜像；pip 配置 Tsinghua 镜像 |
| 系统工具 | 有 gcc 4.8.5、make、curl、wget、tar、screen、pkg-config；**无 g++、cmake、ninja、git、nvcc、ffmpeg、tmux**；无 `/usr/local/cuda*`、无 devtoolset；docker 服务为 root 运行，普通用户无权限使用 |
| 外网 | **node-3 访问外网超时**（modelscope / github / pypi 原站 / Tsinghua 镜像均超时）→ 需要本地下载后 scp 传入，或安装阶段临时用 SSH RemoteForward 借本地代理 |
| 已有目录 | `$DATA` 下尚无 Muse/model 相关目录；本次不触碰他人文件；未发现 `$DATA` 下自建 CUDA 环境 |

> 重要兼容性发现（M2 最大风险）：
> 1. **驱动 535 仅对应 CUDA 12.2**：官方 FlashHead 要求的 `torch 2.7.1 + cu128` 运行时通常需要更新驱动（>= 560/570），大概率启动报 "CUDA driver version is insufficient"；且 CentOS 7 的 **glibc 2.17** 无法安装 manylinux_2_28 的 PyTorch 2.7 官方 wheel。
> 2. **node-3 无 g++/cmake/ninja/git/nvcc/ffmpeg**：`llama.cpp-omni` 编译与 FlashHead 视频封装依赖需在用户空间 conda 环境补齐（禁 sudo）。
> 3. **node-3 无外网**：权重（约 16.3 GiB 默认包）与依赖包需从本地传入。

## 2. 目录与环境规划（全部用户空间，不改 base，不 sudo）

```text
$HOME/
├─ conda-envs/
│  ├─ muse-build/          # 构建工具链：python 3.10 + cmake + ninja + git + gxx_linux-64 + cuda-nvcc(11.8/12.1/12.2，匹配驱动535)
│  └─ flashhead/           # FlashHead 运行时：python 3.10 + torch/torchvision（cu118/12.x 兼容驱动535与glibc2.17）+ 其余依赖
├─ code/
│  ├─ llama.cpp-omni/      # git checkout 固定 commit a64932ec615e1463158129feaf2f0752d0c07a2e，原地 build
│  └─ SoulX-FlashHead/     # 固定 commit 8ca0f753181ec972eb6eff8455638f0878a74317（供 import，不直接跑 generate_video.py）
└─ .cache/                 # 构建缓存

$DATA/Muse/
├─ models/
│  ├─ MiniCPM-o-4_5/                 # GGUF bundle：Q4_K_M + audio/tts/token2vae/vision（8.26 GiB）
│  ├─ SoulX-FlashHead/               # Model_Lite + VAE_LTX + config（7.25 GiB）
│  ├─ wav2vec2-base-960h/            # 360 MiB
│  └─ faster-whisper-small/          # 464 MiB（M1 已有；node-3 本地如需要可复用）
├─ logs/                   # 服务日志（screen/nohup 重定向）
├─ outputs/                # 会话输出（MP4/临时音频/帧）
├─ runtime/                # 运行期 scratch（每轮 tts_wav、临时 wav）
└─ config/workers.env      # 远端 worker 配置（路径/端口/模型文件名，不入 git）
```

- 代码与构建放 `$HOME`（本地 xfs 快，规避 GlusterFS 大量小文件读取慢）；权重、日志、输出放 `$DATA`（大文件、跨节点共享、持久化）。
- 环境创建一律用显式前缀：`conda create --prefix $HOME/conda-envs/<name> ... -y`，运行时直接调用 `$HOME/conda-envs/<name>/bin/python`，不依赖交互式 conda activate。
- 权重下载优先本地 Windows 用 `gpu_workers/scripts/download_models.py --source modelscope`（模型清单固定 revision，字节校验）到本地仓库外目录，再 tar/rsync 经 SFTP/SCP 传到 `$DATA/Muse/models`。依赖包如 node-3 无外网，可先在本地下载 wheel/conda 包清单，或安装阶段用 SSH RemoteForward 临时借本地代理（仅安装期使用，不长期依赖）。

## 3. 两卡分进程部署（端口与硬约束沿用 M0/契约）

### GPU 0：⑤ MiniCPM-o 4.5（OpenBMB/llama.cpp-omni）

- 构建：在 `$HOME/conda-envs/muse-build`（gxx_linux-64 + cmake + ninja + cuda-nvcc；CUDA 版本按驱动 535 选 11.8/12.1/12.2 实测，必要时用 conda 提供的 CUDA runtime，不改系统）执行：
  ```bash
  cmake -S $HOME/code/llama.cpp-omni -B $HOME/code/llama.cpp-omni/build \
    -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_CUDA=ON \
    -DLLAMA_BUILD_SERVER=ON -DGGML_NATIVE=OFF \
    -DCMAKE_C_COMPILER=$HOME/conda-envs/muse-build/bin/x86_64-conda-linux-gnu-gcc \
    -DCMAKE_CXX_COMPILER=$HOME/conda-envs/muse-build/bin/x86_64-conda-linux-gnu-g++
  cmake --build $HOME/code/llama.cpp-omni/build --target llama-omni-server --target llama-omni-cli -j 32
  ```
  （若 CUDA 12.x 在 conda 下路径探测失败，追加 `-DCUDAToolkit_ROOT=$CONDA_PREFIX` 或设置 `PATH=$CONDA_PREFIX/bin` + `LD_LIBRARY_PATH=$CONDA_PREFIX/lib`；最终以实测为准。）
- 权重：`$DATA/Muse/models/MiniCPM-o-4_5/MiniCPM-o-4_5-Q4_K_M.gguf` + `audio/` + `tts/` + `token2wav-gguf/` + `vision/`（INT4 默认；`n_ctx=8192`，`-ngl 99`；FP16 仅在音质需要时评估，且 `n_ctx<=12288`）。
- 启动（screen 或 nohup+setsid，后台常驻；不绑死 SSH 会话）：
  ```bash
  CUDA_VISIBLE_DEVICES=0 $HOME/code/llama.cpp-omni/build/bin/llama-omni-server \
    --host 127.0.0.1 --port 18090 \
    --model $DATA/Muse/models/MiniCPM-o-4_5/MiniCPM-o-4_5-Q4_K_M.gguf \
    --ctx-size 8192 -ngl 99 >> $DATA/Muse/logs/omni.log 2>&1
  ```
  轮询 `http://127.0.0.1:18090/health`，就绪后按 `omni_init`/`prefill`/`decode` 编排（代码中的 HTTP 字段以固定提交 `tools/server/server-omni.cpp` 实测为准）。

### GPU 1：④ SoulX-FlashHead Lite 常驻引擎 + 会话桥接（127.0.0.1:18091）

- 环境：`$HOME/conda-envs/flashhead`（Python 3.10）。先验证 `import torch; torch.cuda.is_available()`，确认 CUDA 版本与驱动 535 兼容；`torch/torchvision` 优先选与 CUDA 12.2/11.8 兼容且能装到 glibc 2.17 的 conda 包或 manylinux2014 wheel（不套用官方 cu128 wheel）；`flash_attn` 不装（代码自动回退 SDPA），`xformers` 可选，`mediapipe`/`opencv`/`ffmpeg` 用 conda-forge 或已验证可用的 wheel；`torch.compile` 在 CentOS 7 若 Triton 不可用则配置关闭 `COMPILE_MODEL/COMPILE_VAE`（改配置/补丁，不改官方源码语义），仍保留 warmup 首块推理。
- 权重：`$DATA/Muse/models/SoulX-FlashHead/{Model_Lite,VAE_LTX}` + `$DATA/Muse/models/wav2vec2-base-960h`。
- 启动：`CUDA_VISIBLE_DEVICES=1` 启动 `gpu_workers` 的 session_bridge（FastAPI，`127.0.0.1:18091`），进程内常驻加载一次 FlashHead Lite 与 Wav2Vec，启动时完成预热（含首块生成；`/health/ready` 预热完成前 503、完成后 200 并带 GPU/显存/版本）；固定 512×512@25fps，输入音频统一重采样到 16kHz，每帧对齐 640 采样点；肖像 LTX-VAE 潜变量会话级缓存；主链路不把文字送入 ④。
- 后台运行使用 `screen -dmS muse-flashhead` 或 `nohup setsid`，日志写 `$DATA/Muse/logs/flashhead.log`。

## 4. M2 执行顺序（等 M5 交付后启动）

1. 现场复核：`nvidia-smi` 确认 GPU0/GPU1 空闲、`free -h`、`df -hT $HOME $DATA`、无他人新任务；若被占则向 captain/用户报告等待，不 kill 他人进程。
2. 传输准备：本地下载权重（约 16.3 GiB）+ 依赖包/源码；打包 scp 到 `$HOME/code` 与 `$DATA/Muse/models`，校验文件字节数。
3. 建环境：`muse-build`、`flashhead` 两套前缀 env（不装 base）。
4. 编译 `llama.cpp-omni`（`llama-omni-server` + `llama-omni-cli`）；冒烟 `--help` / 模型加载。
5. 启动 GPU0 服务并验证 `/health` 与 `omni_init.voice_audio`；启动 GPU1 bridge/FlashHead，验证 `/health/ready` 503→200、首块生成与显存。
6. 跑通 `turn_mp4` 保底链路（≥3 轮不同测试音频），记录两卡显存、RTF、首包耗时、音色/口型效果与日志到 `gpu_workers/reports/`。
7. M3 流式（12 字节大端头 `>B3xQ`、打断清队列）在 M2 稳定后推进。

## 5. 待 captain/back 确认的 M2 集成事项

- **网络接入**：node-3 在内网、仅校园网可达，且我们的服务按约束绑 `127.0.0.1`；线上后端（sentiluna.linkling.cn）访问 node-3 的 18090/18091 需经 SSH 隧道/内网跳转方案（或反向隧道到后端主机）。不动防火墙、不加公网暴露，需 captain 在 M2 启动前明确隧道由谁维护。
- **端口复用/路由**：M1 CPU ASR 目前在现有服务主机 `127.0.0.1:18091` 常驻并服务线上授权核验；M2 的 bridge 在 node-3 也用 `18091`。两端不是同一台机器，但后端 `MODEL_BRIDGE_BASE_URL` 只有一个（或经隧道映射到本地端口）；M2 时需要区分 ASR 与 bridge 的访问路径/配置项（建议 back 增加独立 base URL，或把 ASR 路由挂到同一 bridge 入口并经隧道转发，具体走 contracts 与 captain 批准）。
- **CUDA/torch 版本兜底**：若 node-3 驱动 535 无法跑通官方 FlashHead 依赖（最可能卡在 cu128/glibc），需批准按"功能等价、版本兼容"原则降级到 cu118/12.x 可运行组合并实测 25fps；若性能/功能不达标再请用户升级驱动或换节点。
- **共享 GPU 使用纪律**：node-3 两张 3090 当前空闲但为组内共享；M2 启动前再次 `nvidia-smi` 确认，长期占用期间避免他人误用（不修改系统配置/不改权限），任务放 screen 并写日志，M2 结束或暂停时可按 captain 指示停止自己的进程。
