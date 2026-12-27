# M0 模型与权重下载清单（MUSE-M0-03）

- 核对日期：2026-12-27
- 可机读清单：`gpu_workers/scripts/download_manifest.json`
- 下载脚本：`gpu_workers/scripts/download_models.py`（断点续传 + 字节数校验 + `--dry-run` / `--check-urls` / `--verify-only`）
- 官方依据：
  - `OpenBMB/llama.cpp-omni` `main` @ `a64932ec615e1463158129feaf2f0752d0c07a2e`（tag `main-b281-a64932e`）README 与 `tools/server/CMakeLists.txt`
  - `openbmb/MiniCPM-o-4_5-gguf` HF revision `47eeee5b877167846601d816a192f9a2ee62fc25`
  - `Soul-AILab/SoulX-FlashHead` `main` @ `8ca0f753181ec972eb6eff8455638f0878a74317` README，`Soul-AILab/SoulX-FlashHead-1_3B` HF revision `74d81686a7bd750b276ec1ade295bc4077c5868a`
  - `facebook/wav2vec2-base-960h` HF revision `22aad52d435eb6dbaf354bdad9b0da84ce7d6156`
- 下载源：国内优先 **ModelScope**（`https://www.modelscope.cn/models/{repo}/resolve/master/{path}`）；备选 **hf-mirror**（`https://hf-mirror.com/{repo}/resolve/{sha}/{path}`）与 HuggingFace 原始站。三个源均已在 2026-12-27 用 `--check-urls` 逐文件验证通过（ModelScope 17/17、hf-mirror 17/17，0 失败）。

## 1. 目录规划（仓库外，与根 `.env.example` 对齐）

```text
D:\Sentiluna\models\                     (download_models.py --models-root)
├─ MiniCPM-o-4_5\                        <- MINICPMO_MODEL_DIR
│  ├─ MiniCPM-o-4_5-Q4_K_M.gguf          默认 INT4 (Q4_K_M)
│  ├─ MiniCPM-o-4_5-F16.gguf             可选 FP16
│  ├─ MiniCPM-o-4_5-Q8_0.gguf            可选 Q8_0
│  ├─ audio\MiniCPM-o-4_5-audio-F16.gguf
│  ├─ tts\MiniCPM-o-4_5-tts-F16.gguf
│  ├─ tts\MiniCPM-o-4_5-projector-F16.gguf
│  ├─ token2wav-gguf\encoder.gguf
│  ├─ token2wav-gguf\flow_matching.gguf
│  ├─ token2wav-gguf\flow_extra.gguf
│  ├─ token2wav-gguf\hifigan2.gguf
│  ├─ token2wav-gguf\prompt_cache.gguf
│  └─ vision\MiniCPM-o-4_5-vision-F16.gguf
├─ SoulX-FlashHead\                      <- SOULX_FLASHHEAD_DIR
│  ├─ config.json
│  ├─ model_index.json
│  ├─ Model_Lite\config.json
│  ├─ Model_Lite\diffusion_pytorch_model.safetensors
│  ├─ VAE_LTX\config.json
│  └─ VAE_LTX\diffusion_pytorch_model.safetensors
├─ wav2vec2-base-960h\                   <- gpu_workers/config/workers.example.env: FLASHHEAD_WAV2VEC_DIR
│  ├─ config.json
│  ├─ feature_extractor_config.json
│  ├─ preprocessor_config.json
│  ├─ model.safetensors
│  ├─ vocab.json
│  ├─ special_tokens_map.json
│  └─ tokenizer_config.json
└─ faster-whisper-small\                <- M1: CONSENT_ASR_MODEL_DIR
   ├─ config.json
   ├─ model.bin
   ├─ tokenizer.json
   └─ vocabulary.txt
```

代码 checkout 同样放仓库外：`D:\Sentiluna\code\llama.cpp-omni`、`D:\Sentiluna\code\SoulX-FlashHead`（见 `config/workers.example.env`）。

> 说明：根 `.env.example` 当前有 `MINICPMO_MODEL_DIR`、`SOULX_FLASHHEAD_DIR`、`FLASHHEAD_VARIANT=lite`，尚无 wav2vec 目录变量；`gpu_workers` 侧用 `FLASHHEAD_WAV2VEC_DIR=D:/Sentiluna/models/wav2vec2-base-960h`，建议 captain 在 M1/M2 时补入根 `.env.example`（接口/配置变更走 captain）。

## 2. ⑤ MiniCPM-o 4.5（`openbmb/MiniCPM-o-4_5-gguf`，Apache-2.0）

以 `llama.cpp-omni` README 的 `MiniCPM-o-4_5-gguf/` 目录结构为准。基础包共 10 个文件，**8,872,297,088 字节（约 8.26 GiB / 8.87 GB）**：

| 相对路径 | 大小（字节） | 约 | 作用 | 是否默认下载 |
| --- | ---: | ---: | --- | --- |
| `MiniCPM-o-4_5-Q4_K_M.gguf` | 5,026,714,400 | 4.68 GiB | LLM 主干（INT4 / Q4_K_M，默认） | 是 |
| `audio/MiniCPM-o-4_5-audio-F16.gguf` | 660,167,904 | 630 MiB | Whisper 架构 APM 音频编码器 | 是 |
| `tts/MiniCPM-o-4_5-tts-F16.gguf` | 1,157,244,416 | 1.08 GiB | TTS 解码器 | 是 |
| `tts/MiniCPM-o-4_5-projector-F16.gguf` | 14,948,640 | 14.3 MiB | TTS 语义投影层 | 是 |
| `vision/MiniCPM-o-4_5-vision-F16.gguf` | 1,095,113,184 | 1.02 GiB | SigLip2 VPM 视觉编码器（full omni 需要；纯语音可后续实测是否可省） | 是 |
| `token2wav-gguf/encoder.gguf` | 151,339,008 | 144 MiB | Token2Wav 编码器 | 是 |
| `token2wav-gguf/flow_matching.gguf` | 458,250,240 | 437 MiB | Flow Matching 声码器 | 是 |
| `token2wav-gguf/flow_extra.gguf` | 13,663,328 | 13.0 MiB | Flow 附加权重 | 是 |
| `token2wav-gguf/hifigan2.gguf` | 83,242,816 | 79.4 MiB | HiFiGAN2 声码器 | 是 |
| `token2wav-gguf/prompt_cache.gguf` | 211,613,152 | 202 MiB | Prompt cache | 是 |

可选 LLM 精度变体（默认不下载，`--with-optional` 才拉取）：

| 相对路径 | 大小（字节） | 约 | 说明 |
| --- | ---: | ---: | --- |
| `MiniCPM-o-4_5-Q8_0.gguf` | 8,707,877,536 | 8.11 GiB | Q8_0，官方预计显存约 13 GB |
| `MiniCPM-o-4_5-F16.gguf` | 16,384,959,136 | 15.26 GiB | FP16，官方预计显存约 20 GB；需 `n_ctx` 限制 8k–12k |

其他说明：

- 官方仓库还含 `vision/coreml_*.mlmodelc`（macOS ANE 专用）与 `README.md`，本项目**不需要**，清单中不下载；`openbmb/MiniCPM-o-4_5` 的 PyTorch safetensors（4 片，约 18.7 GB）仅作 Transformers/论文复现参考，本项目强制使用 llama.cpp-omni GGUF，**默认不下载**。
- 协议：Apache-2.0。
- 与论文差异：模型覆盖说明引论文 Table 12“INT4 约 11 GB 显存”；官方 llama.cpp-omni README 按 Q4_K_M 给出约 8 GB 文件 / 约 9 GB 显存。目标机以 `/health/ready` 与 `nvidia-smi` 实测为准，两者都在 RTX 3090 24 GB 安全范围内。

## 3. ④ SoulX-FlashHead Lite（`Soul-AILab/SoulX-FlashHead-1_3B`）

仅下载 Lite 所需文件（不下载 `Model_Pro/`（约 6.03 GB）、`VAE_Wan/`（约 0.51 GB）、`assets/` 示例视频）：

| 相对路径 | 大小（字节） | 约 | 作用 |
| --- | ---: | ---: | --- |
| `config.json` | 99 | 99 B | 根配置 |
| `model_index.json` | 77 | 77 B | 模型索引 |
| `Model_Lite/config.json` | 357 | 357 B | Lite DiT 配置 |
| `Model_Lite/diffusion_pytorch_model.safetensors` | 6,107,542,048 | 5.69 GiB | Lite DiT 权重（1.3B） |
| `VAE_LTX/config.json` | 501 | 501 B | LTX-VAE 配置 |
| `VAE_LTX/diffusion_pytorch_model.safetensors` | 1,676,798,532 | 1.56 GiB | LTX-VAE 权重 |

小计：**7,784,341,614 字节（约 7.25 GiB / 7.78 GB）**。

### 3.1 Wav2Vec 音频编码器（`facebook/wav2vec2-base-960h`，Apache-2.0）

| 相对路径 | 大小（字节） | 约 | 作用 |
| --- | ---: | ---: | --- |
| `config.json` | 1,596 | 1.6 KB | 模型配置 |
| `feature_extractor_config.json` | 158 | 158 B | 特征抽取配置 |
| `preprocessor_config.json` | 159 | 159 B | 预处理配置 |
| `model.safetensors` | 377,607,901 | 360.1 MiB | Wav2Vec2 权重（safe tensors，不下载 pytorch_model.bin/tf_model.h5） |
| `vocab.json` | 291 | 291 B | 词表 |
| `special_tokens_map.json` | 85 | 85 B | 特殊 token |
| `tokenizer_config.json` | 163 | 163 B | tokenizer 配置 |

小计：**377,610,353 字节（约 360 MiB）**。

### 3.3 授权核验 CPU ASR（M1，`Systran/faster-whisper-small`，MIT）

ModelScope 镜像 `pengzhendong/faster-whisper-small`，HF revision `536b0662742c02347bc0e980a01041f333bce120`。组名 `asr`（`--only asr`），共 4 个文件，**486,212,372 字节（约 464 MiB）**：

| 相对路径 | 大小（字节） | 约 | 作用 |
| --- | ---: | ---: | --- |
| `config.json` | 2,370 | 2.3 KB | CTranslate2 配置 |
| `model.bin` | 483,546,902 | 461.1 MiB | Whisper small CTranslate2 权重（CPU int8） |
| `tokenizer.json` | 2,203,239 | 2.1 MiB | tokenizer |
| `vocabulary.txt` | 459,861 | 449.1 KB | 词表 |

### 3.2 代码仓库（不入权重下载，clone 到仓库外）

| 仓库 | 固定提交 | 用途 |
| --- | --- | --- |
| `https://github.com/Soul-AILab/SoulX-FlashHead.git` | `8ca0f753181ec972eb6eff8455638f0878a74317` | 官方推理代码 `flash_head/inference.py`、`FlashHeadPipeline`（常驻封装复用，不直接跑 `generate_video.py`） |
| `https://github.com/OpenBMB/llama.cpp-omni.git` | `a64932ec615e1463158129feaf2f0752d0c07a2e` | 编译官方 `llama-omni-server` / `llama-omni-cli` |

## 4. 总下载量

| 组 | 文件数 | 字节 | 约 |
| --- | ---: | ---: | ---: |
| omni（默认） | 10 | 8,872,297,088 | 8.26 GiB |
| flashhead | 6 | 7,784,341,614 | 7.25 GiB |
| wav2vec | 7 | 377,610,353 | 360 MiB |
| asr（M1，已下载） | 4 | 486,212,372 | 464 MiB |
| **合计（默认）** | **27** | **17,520,461,427** | **16.32 GiB** |

D: 现有可用约 140.2 GB，可覆盖默认包 + 可选 F16（15.26 GiB）+ Q8_0（8.11 GiB）+ 后续输出。

## 5. 许可与使用边界

- MiniCPM-o 4.5 代码与权重：Apache-2.0（HF `openbmb/MiniCPM-o-4_5` / `-gguf` 标注）。
- SoulX-FlashHead 代码仓库 LICENSE 为 Apache-2.0；组件许可按官方 HF 模型卡（`flashhead_hf.md` 第 166-175 行）：
  1. SoulX-FlashHead-1.3B transformer DiT 权重：Apache-2.0；
  2. VAE_WAN（Wan-2.1 VAE，Pro 用）：Apache-2.0；
  3. **VAE_LTX（LTX-Video-0.9 VAE，Lite 用）：OpenRAIL-M**，再分发时必须保留 OpenRAIL-M 许可，不得重许可为 Apache-2.0；
  4. wav2vec2-base-960h：Apache-2.0。
- 本项目定位 CUG 课题组内部非商用科研预览（见模型覆盖说明），不接入支付/充值；UI 需显示 AI 生成标识，默认禁止下载。

## 6. 复现命令与 M0 实测

```powershell
cd D:\Sentiluna\Muse\Muse-v0.1\gpu_workers
python scripts\download_models.py --source modelscope --dry-run
python scripts\download_models.py --source modelscope --check-urls
python scripts\download_models.py --source hf-mirror --check-urls
python scripts\download_models.py --source modelscope            # 目标 2x3090 主机执行，约 15.9 GB
python scripts\download_models.py --verify-only
```

2026-12-27 本机实测结果：

- `--dry-run`：23 个默认文件全部 `missing`，合计 `15.9GB (17034249055 bytes)`，与清单一致。
- `--source modelscope --check-urls`：23/23 成功（大文件 HTTP 206 范围响应，小配置 HTTP 200），`failed=0`（M1 新增 asr 组 4/4 亦通过）。
- `--source hf-mirror --check-urls`：23/23 成功，`failed=0`。
- M1 实际下载：`--source modelscope --only asr` 4/4 成功，落盘 `D:/Sentiluna/models/faster-whisper-small`（486,212,372 字节，字节数校验通过）。
- 其余模型权重（omni/flashhead/wav2vec）的 15.86 GiB 实际下载未在本机执行（M2 暂缓，等高算力主机）。
