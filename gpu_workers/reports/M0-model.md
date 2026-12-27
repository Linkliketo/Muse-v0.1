# MUSE-M0-03 交付报告（Muse-model）

- 任务：M0 环境探测与模型清单（`docs/tasks/M0-03-model.md`）
- 状态：M0 交付物完成；**M2 真机实测存在前置阻塞（当前工作机无 NVIDIA GPU，见关键结论 2）**
- 修改范围：仅 `gpu_workers/`

## 交付文件

| 文件 | 说明 |
| --- | --- |
| `gpu_workers/reports/env-report.md` | 环境探测报告（OS/CPU/GPU/驱动/Python/CUDA/工具链/WSL2、llama.cpp-omni 可编译性、FlashHead 要求逐条对照、部署建议与风险） |
| `gpu_workers/reports/model-manifest.md` | 模型与权重下载清单（23 个默认文件逐文件路径/字节数/来源、可选 F16/Q8_0、目录规划、许可） |
| `gpu_workers/scripts/download_manifest.json` | 可机读下载清单（固定 HF revision 与仓库） |
| `gpu_workers/scripts/download_models.py` | 可复现下载脚本（ModelScope / hf-mirror / hf，`-C -` 断点续传、字节数校验、`--dry-run`/`--check-urls`/`--verify-only`） |
| `gpu_workers/scripts/build_llama_omni.ps1` | 原生 Windows CUDA 编译 OpenBMB/llama.cpp-omni（固定提交 `a64932ec`，目标 `llama-omni-server` + `llama-omni-cli`） |
| `gpu_workers/scripts/setup_flashhead_venv.ps1` + `gpu_workers/requirements/flashhead-worker.txt` | Python 3.10 + torch 2.7.1/torchvision 0.22.1 cu128 独立 venv 安装脚本与裁剪依赖 |
| `gpu_workers/scripts/probe_env.ps1` + `gpu_workers/reports/env-probe.txt` | 环境探测脚本与实测输出（UTF-8） |
| `gpu_workers/README.md` | 目录说明、2×3090 拓扑、快速开始、硬约束与里程碑 |
| `gpu_workers/config/workers.example.env` | 与根 `.env.example` 对齐的额外路径/文件名/预热参数 |
| `gpu_workers/services/{omni_client,flashhead_worker,session_bridge,asr}/README.md`、`gpu_workers/tests/README.md` | 目录骨架与 M1–M3 实现边界规划 |
| `gpu_workers/docs/reference/*.md` | 官方 README 快照（UTF-8；已删除此前 `reports/arch.txt`，不再保留非 UTF-8 文件） |
| `gpu_workers/.gitignore` | 本地 venv、third_party、weights、日志忽略规则 |

## 关键结论（3-5 行）

1. 当前工作机是 Windows 11 家庭版 + Intel Core Ultra 5 125H + 15.5 GB RAM + **仅 Intel Arc 核显**，无 NVIDIA 设备/驱动/`nvidia-smi`/CUDA/CMake/Ninja/FFmpeg；D: 可用 140.2 GB，C: 仅 7.9 GB。WSL2 可用（Ubuntu-20.04 默认 Stopped、Ubuntu Running）。**当前机器不是 2×3090 部署主机，M2 GPU 实测需切到真实 2×3090 主机。**
2. 官方 `OpenBMB/llama.cpp-omni` @ `a64932ec`（tag `main-b281-a64932e`）自身含 `llama-omni-server`（`tools/server/server-omni.cpp`）与 `llama-omni-cli`；README 引用的 `tc-mb feat/web-demo` 分支已不存在，固定以 OpenBMB 该提交为准。Windows CUDA CI 矩阵为 CUDA 12.4/13.3 + VS2022 + Ninja Multi-Config，参数已写入 `build_llama_omni.ps1`；首次编译预计 10–30 分钟。
3. 下载清单默认 23 个文件共 17,034,249,055 字节（约 15.86 GiB）：MiniCPM-o 4.5 GGUF（Q4_K_M 默认 + audio/tts/token2wav/vision，8.26 GiB）、FlashHead Lite（Model_Lite + VAE_LTX，7.25 GiB）、wav2vec2-base-960h（360 MiB）；与根 `.env.example` 的 `MINICPMO_MODEL_DIR=D:/Sentiluna/models/MiniCPM-o-4_5`、`SOULX_FLASHHEAD_DIR=D:/Sentiluna/models/SoulX-FlashHead` 对齐，wav2vec 放 `D:/Sentiluna/models/wav2vec2-base-960h`（建议后续由 captain 补入根 `.env.example`）。
4. FlashHead Lite 官方要求 Python 3.10 + torch 2.7.1/torchvision 0.22.1 cu128 + transformers 4.57.3 + xfuser 0.4.3+ + mediapipe 0.10.9 + FFmpeg；原生 Windows 风险为 flash_attn 无官方 wheel（代码可回退 SDPA）、`torch.compile` 依赖 Triton、`mediapipe` 在导入期即被加载；建议 GPU0 native Windows（llama-omni CI 支持），GPU1 若原生 Windows 不达 25fps 则切 WSL2 Ubuntu。
5. 许可注意：MiniCPM-o 4.5 Apache-2.0、wav2vec2 Apache-2.0、FlashHead 代码/DiT 权重 Apache-2.0，但 **Lite 使用的 VAE_LTX 为 OpenRAIL-M**，再分发必须保留该许可；项目定位非商用科研预览。

## 自测输出摘要

```text
python scripts/download_models.py --source modelscope --dry-run
  -> 23 个默认文件 missing，合计 15.9GB (17034249055 bytes)
python scripts/download_models.py --source modelscope --check-urls
  -> omni 10 + flashhead 6 + wav2vec 7 = 23/23 OK (HTTP 200/206), failed=0
python scripts/download_models.py --source hf-mirror --check-urls
  -> 23/23 OK (HTTP 206), failed=0
python -m py_compile scripts/download_models.py -> OK
PowerShell Parser: build_llama_omni.ps1 / probe_env.ps1 / setup_flashhead_venv.ps1 -> PARSE_OK
UTF-8 扫描 gpu_workers/ 全部文件 -> non_utf8_files=[]
powershell -File scripts/probe_env.ps1 -> reports/env-probe.txt 生成成功
```

未执行项（受环境限制）：模型实际下载（约 15.9 GB）、llama.cpp-omni 编译、FlashHead venv 安装与 GPU 推理；均需在 2×3090 主机执行。已知 `M0` 只需环境与清单，以上不影响 M0 验收。

## 待确认 / 风险

- 需 captain/Muse-back 明确 2×3090 主机的访问方式（M2 实测前置）。
- 根 `.env.example` 缺 `FLASHHEAD_WAV2VEC_DIR`，请 captain 评估是否补充。
- `contracts/` 尚无 M0 模型接口定义；M1 需与 Muse-back 对齐 `/health/ready`、`/v1/sessions`、`/v1/verify-consent` 等字段。
