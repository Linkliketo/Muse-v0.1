# MUSE-M0-03 Muse-model：环境探测与模型清单

- 优先级：P0
- 里程碑：M0
- 独占目录：`gpu_workers/`
- 依据：模型覆盖说明 §3、§4、§5；接口契约规范 §4、§6 M0 行

## 交付物

1. `gpu_workers/reports/env-report.md`：环境探测报告
   - 原生 Windows 还是 WSL2（是否有可用 WSL 发行版）、Python 版本、CUDA/驱动版本、GPU 数量/型号/显存（`nvidia-smi` 实测输出）。
   - `llama.cpp-omni` 在目标环境的可编译性结论（CUDA offload / 编译方式 / 预计耗时）。
   - SoulX-FlashHead Lite 所需 Python/PyTorch/CUDA 版本与官方 README 要求逐条对照。
   - 结论：推荐部署方式（原生 Windows 或 WSL2）与风险点。
2. `gpu_workers/reports/model-manifest.md`：模型与权重下载清单
   - ⑤ `openbmb/MiniCPM-o-4_5` 的 GGUF 文件清单（以 `llama.cpp-omni` 官方 README 为准）、预估大小、下载来源（HF/ModelScope）。
   - ④ `Soul-AILab/SoulX-FlashHead`（Lite 变体）代码与权重清单：FlashHead Lite 权重、LTX-VAE、Wav2Vec 音频编码器，逐文件列出路径与大小。
   - 目录规划（仓库外，如 `D:\Sentiluna\models\...`），与根 `.env.example` 中 `MINICPMO_MODEL_DIR`、`SOULX_FLASHHEAD_DIR` 对齐。
   - 明确许可：Apache-2.0，非商用科研预览。
3. `gpu_workers/` 目录骨架与 `gpu_workers/README.md`（独立 venv 规划、GPU0/GPU1 进程隔离、127.0.0.1 端口 18090/18091）。
4. `gpu_workers/reports/M0-model.md`：交付报告（上述文件路径 + 关键结论 3-5 行）。

## 约束

- 只在 `gpu_workers/` 写文件；不得把权重或大文件放仓库内。
- 强制使用 OpenBMB 官方 `llama.cpp-omni`，非原版 llama.cpp；不得为 ④ 每次请求 subprocess 重跑 inference.py。
- 不实现 cascade 模式；不实现 CTEG。
- 提交前用 `gpu_workers/.git-lock` 互斥；只 `git add gpu_workers/`。
