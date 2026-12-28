# MUSE-M2-01 交付报告（Muse-model）

- 任务：M2 GPU 推理服务接线上线（node-3 2×RTX3090：GPU0 MiniCPM-o 4.5 + GPU1 FlashHead Lite）
- 状态：**两个常驻服务已上线并通过 3 轮真机 `turn-mp4` 实测**；bridge 已通过 SSH 隧道映射到后端主机 `127.0.0.1:18092`，待 Muse-back 后端联调
- 修改范围：仅 `gpu_workers/`（远端部署在仓库外 `$HOME/code`、`$DATA/Muse`）
- Commit：`7eeecc8`（M2 实现与报告）；报告回填见紧随其后的文档小提交
- 连接信息：按用户要求不写入仓库；跳板机/节点地址/账号/私钥见本地 `gpu-agent-context.md`。本文用 `$HOME` 指远端家目录、`$DATA` 指 `$HOME/data`（实际为共享数据目录软链）。

## 1. 远端环境与兼容性决策

| 项 | 实测/决策 |
| --- | --- |
| 主机 | node-3：CentOS 7，kernel 3.10，glibc 2.17，64 vCPU / 251 GiB RAM；`/` xfs 可用 557G，`$DATA` GlusterFS 可用 6.3T |
| GPU/驱动 | 2 × RTX 3090 24GB（24576 MiB）；NVIDIA 535.309.01（驱动支持 CUDA 12.2） |
| Web 网络 | node-3 无外网（安装期用 SSH RemoteForward 17897 → 本地代理，仅安装期）；权重/依赖主要本地下载后经跳板 scp 传入 |
| 构建环境 | `$HOME/conda-envs/muse-build`（micromamba 离线装配）：Python 3.10、gcc/g++ 12.4、CMake 4.5.1、Ninja 1.13.2、nvcc 12.1.105、CUDA runtime/cublas/cccl 12.1 |
| FlashHead 环境 | `$HOME/conda-envs/flashhead`（Python 3.10）：**torch 2.6.0+cu118 + torchvision 0.21.0+cu118**（官方要求 2.7.1+cu128 在当前驱动 535/glibc 2.17 不可用；实测 `torch.cuda.is_available()=True`，可见 RTX 3090）；transformers 4.57.3、diffusers 0.39.0、accelerate 1.15.0、**xfuser 0.4.3**（0.8.0 的 `torch.Tensor | None` 签名与 torch 2.6 `infer_schema` 不兼容）、av 14.2.0（xfuser 依赖；15+ 无 cp310 manylinux2014 轮子）、pillow 10.4.0、sentencepiece 0.2.0、numpy 2.2.6、scipy 1.15.3、opencv-headless 5.1.0.95、fastapi/uvicorn/httpx 等 |
| 兼容垫片 | `mediapipe` 未安装（`flashhead_pipeline.py` 导入期会带出 `facecrop`，我们用最小 module stub 顶过导入；`use_face_crop=False` 不实际使用）；`triton`/`hf-xet` 为满足 pip 元数据合的 compatibility stub（triton 模块不存在 → 关闭 `torch.compile`；hf-xet 不存在 → huggingface_hub 走 HTTP 回退；模型均本地加载） |
| 权重目录 | `$DATA/Muse/models/MiniCPM-o-4_5/`（Q4_K_M + audio + tts + token2wav + 空 vision 占位）、`SoulX-FlashHead/{Model_Lite,VAE_LTX}`、`wav2vec2-base-960h`；日志 `$DATA/Muse/logs/`、输出 `$DATA/Muse/outputs/`、运行期 `$DATA/Muse/runtime/` |

## 2. 权重完整性问题与修复（关键）

- 首次下载的 `MiniCPM-o-4_5-Q4_K_M.gguf` 文件大小正确但 **sha256 错误**（`4497350d…`，HF LFS 期望 `1237a97ee081b8abebc47aa7dad565701e8f5f904cdc92f6723ac4281bbc0932`），导致模型输出退化（token id 30 `?` 无限循环、TTS 生成上百个 wav）。
- 逐文件核对 sha256：audio / tts / projector / token2wav 5 个 gguf、FlashHead `Model_Lite`、`VAE_LTX` 均与 HF LFS 一致，**仅 Q4_K_M 损坏**。
- 处理：本地 8 并发 range 重新下载干净 Q4_K_M（约 4 分钟），本地/远端双重 sha256 校验一致 `1237a97e…`；重新加载后 3 轮生成均输出正常中文回复，问题消除。
- 经验：M2 下载/传输必须加 sha256 校验（`download_parallel.py` 当前校验字节数，后续可在 manifest 加 sha256）。

## 3. llama.cpp-omni 编译与 GPU0 服务

- 源码：`$HOME/code/llama.cpp-omni`，固定 OpenBMB 官方提交 `a64932ec615e1463158129feaf2f0752d0c07a2e`（tag `main-b281-a64932e`）。
- 编译补丁（对固定提交的最小修复，已记录）：
  1. `tools/server/server-omni.cpp`：`svr.listen("0.0.0.0", ...)` → `svr.listen(params.hostname, ...)`（满足只绑 127.0.0.1）；局部函数 `res_error` 与头文件同名符号冲突 → 重命名为 `omni_http_error`（13 处）。
  2. `src/llama-moe-slot.cpp`：`F_NOCACHE` 是 macOS 专有常量，Linux 编译失败 → 用 `#ifdef F_NOCACHE` 包住两处 fcntl 调用。
- CMake（`muse-build` env，CUDA 12.1，conda gcc 12.4）：`-G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_CUDA=ON -DLLAMA_BUILD_SERVER=ON -DGGML_NATIVE=OFF -DLLAMA_CURL=OFF -DGGML_RPC=OFF -DGGML_CCACHE=OFF -DLLAMA_OPENSSL=OFF`（`LLAMA_OPENSSL` 必须 OFF：否则 server-omni 使用 `SSLServer` 且未配置证书，`listen` 失败进程立即退出）；`CMAKE_CUDA_COMPILER=nvcc`、`CMAKE_CUDA_HOST_COMPILER=x86_64-conda-linux-gnu-g++`、`CUDAToolkit_ROOT=$HOME/conda-envs/muse-build`；链接加 `-Wl,--allow-shlib-undefined` 与 rpath-link。
- 产物：`build/bin/llama-omni-server`、`llama-omni-cli`；运行时需 `LD_LIBRARY_PATH=$HOME/conda-envs/muse-build/{lib,targets/x86_64-linux/lib}:.../build/bin`（已写入 `scripts/run_omni_remote.sh`）。
- 启动：`CUDA_VISIBLE_DEVICES=0`，`--host 127.0.0.1 --port 18090 --model $DATA/Muse/models/MiniCPM-o-4_5/MiniCPM-o-4_5-Q4_K_M.gguf --ctx-size 8192 -ngl 99`；当前以 `nohup setsid` 常驻（PID 记录 `$DATA/Muse/logs/omni.pid` = 58197，日志 `$DATA/Muse/logs/omni.log`）。
- 实测：`GET /health` 200 `{"engine":"comni","status":"ok"}`；首次 `omni_init` 约 21.6s（GPU0 显存 10.1GB），模型页缓存热后约 5s；`media_type=1`（audio-only）不加载 vision，但 server 启动检查要求 vision 文件存在，因此放了一个 0 字节占位文件（不下载 1.1GB vision 权重）；参考音频 > 15s（65s 测试）会使 APM prefill 抛异常，bridge 已将 `ref_audio_file` 截断到前 15s。
- TTS/Token2Wav：使用 C++ Token2Wav（`use_python_token2wav=false`），沿用下载的 `token2wav-gguf/*`；实测 `wav_*.wav` 24kHz 单声道，T2W 单块 RTF 0.07–0.15，首响约 0.5s。

## 4. FlashHead Lite 常驻 bridge（GPU1，127.0.0.1:18091）

- 入口：`$HOME/code/Muse/gpu_workers/services/session_bridge/`；启动脚本 `scripts/run_bridge_remote.sh`（`CUDA_VISIBLE_DEVICES=1`，`$HOME/conda-envs/flashhead/bin/python -m services.session_bridge.main`），当前用 `screen -dmS muse-bridge` 常驻（python PID 68064，PID 记录 `$DATA/Muse/logs/bridge.pid`，日志 `$DATA/Muse/logs/bridge.log`）。
- 常驻加载：官方 `flash_head.inference.get_pipeline` 加载一次 Model_Lite + LTX-VAE + Wav2Vec2（约 59s），随后 warmup（合成肖像 + 8s 静音首块）1.04s；`FLASHHEAD_ENABLE_COMPILE=0`（triton stub，不启用 `torch.compile`）；`/health/ready` 在加载+warmup 完成前 503，完成后 200。
- 显存与速度：GPU1 占用 6264 MiB / 24576 MiB；单块 24 帧（0.96s 视频）生成约 1.0–1.1s（denoise 4 步约 0.37s + VAE decode 0.15s + 编辑等），满足 25fps 流式预算。
- 接口（`contracts/internal-model-api.md` v0.2-M2）：
  - `GET /health/ready` → 200 `{status:"ready",service:"session_bridge",ready:true,model:"SoulX-FlashHead-Lite",model_version:"SoulX-FlashHead-1_3B-Lite",gpu_index:1,warmup_done:true,vram_used_mb:6264,vram_total_mb:24259,omni_ready:true,warmup_ms:1042,...}`；未就绪 503。
  - `POST /v1/sessions`（multipart：`session_id`、`persona_profile_id`、`locale`、`interaction_mode=voice_direct`、`portrait_file`、`ref_audio_file`）→ 保存文件、FlashHead 预编码肖像 LTX-VAE 潜变量（会话级缓存）、参考录音转 16kHz/截断 15s 并用 `omni_init` + `prefill(cnt=0)` 注入音色 → `{session_id, worker_session_id, status:"ready"}`；同 `session_id` 幂等。
  - `POST /v1/sessions/{worker_session_id}/turn-mp4`（multipart：`audio_file`、可选 `turn_id`）→ 用户音频转 16k 单声道并切 1s 块送入 ⑤（`prefill(cnt=N)`）→ `decode` SSE（文字只作只读旁路）→ 收集 TTS wav 并 `resample_poly` 到 16kHz → ④ 按 24 帧/块流式生成 512×512 帧，每帧对齐 640 采样点（40ms），加 `AI GENERATED` 水印 → 合成 H.264+AAC faststart MP4 → 返回 `{reply_text, audio_base64(WAV 16k mono s16le), audio_mime_type:"audio/wav", video_base64(MP4), video_mime_type:"video/mp4", duration_ms, latency_ms}`。
  - `DELETE /v1/sessions/{worker_session_id}` → 清理会话缓存；错误统一 `{code,message}`（400 VALIDATION_ERROR / 413 FILE_TOO_LARGE / 503 MODEL_UNAVAILABLE|QUEUE_BUSY / 404 NOT_FOUND / 500 INTERNAL_ERROR）。
- 单路并发：全局 `op_lock`，并发请求返回 503 `QUEUE_BUSY`；M1 CPU ASR 仍在后端 `MODEL_ASR_BASE_URL=127.0.0.1:18091`（本地 Windows 进程 6364），bridge 独立走 18092 隧道，端口拆分已确认。

## 5. 隧道与到达性

- 后端主机已有反向隧道把 `服务器 127.0.0.1:18092` 映射到本地 Windows `127.0.0.1:18092`（现有 ssh `-R 18091/18092` 进程，M1 时建立）。
- 本地 Windows 新增 SSH 端口转发（PID 40412，隐藏窗口常驻）：`127.0.0.1:18092` → node-3 `127.0.0.1:18091`（经跳板机）。本地实测 `http://127.0.0.1:18092/health/ready` 返回 200 ready，后端 `MODEL_BRIDGE_BASE_URL=http://127.0.0.1:18092` 应可直达 bridge。
- 注意：本地 Windows 休眠/重启或隧道进程退出会使 18092 链路断开；恢复时重新启动上述两条 ssh（命令见本地 `gpu-agent-context.md`，不入库）；node-3 上 omni/bridge 为常驻进程，不依赖该隧道。

## 6. 真机 `turn-mp4` 实测（3 轮，同一会话）

测试素材：portrait = FlashHead 示例 `girl.png`（357KB）；ref_audio = 示例 `podcast_sichuan_16k.wav`（65.9s，bridge 自动截断前 15s）；user audio = Windows SAPI 中文语音（16k mono）三段不同问题。HTTP 直连 node-3 `127.0.0.1:18091`（httpx trust_env=False）。

| 步骤 | HTTP | 耗时 | 回复文本（前 110 字） | duration_ms | latency_ms | MP4 大小 |
| --- | --- | ---: | --- | ---: | ---: | ---: |
| create session | 200 | 5.0s | —（会话 0cc72b89b540400e） | — | — | — |
| turn 1（自我介绍） | 200 | 15.0s | 你好，我是面壁小钢炮，一个乐于助人的大模型，随时准备为你解答疑惑和提供帮助。相信自己，你比想象中更强大！ | 12480 | 14831 | 680,250 B |
| turn 2（重庆美食） | 200 | 6.2s | 重庆的美食麻辣鲜香，让人吃了停不下来！ | 4800 | 6101 | 302,567 B |
| turn 3（讲笑话） | 200 | 21.8s | 有一天，小明问妈妈：“妈妈，为什么我长不高？”…（完整约 80 字） | 19200 | 21693 | 954,088 B |

- 输出文件（node-3 `$DATA/Muse/outputs/`）：`turn-final-1/2/3.mp4` 与 `turn-final-1/2/3.wav`；FFmpeg 校验 3 个 MP4 均为 **512×512、25fps、H.264 High yuv420p + AAC 16kHz mono**，时长 12.48s / 4.80s / 19.20s，faststart；音频 WAV 16kHz mono s16le。
- 更早直连测试还有 1 轮（`turn-test-1.mp4`，11.52s，同样规格），合计 4 轮成功生成。
- 显存稳态：GPU0 11956 / 24576 MiB（MiniCPM-o 4.5 Q4_K_M + TTS/T2W），GPU1 6264 / 24576 MiB（FlashHead Lite），均远低于 24GB；空闲 util 0%。
- 服务健康：`18090/health` 200；`18091/health/ready` 200（`warmup_done=true, omni_ready=true`）；通过本地 18092 隧道访问同样 200。
- 中间问题与修复：首版 `omni_client` 按 `round_idx` 等 `round_001/tts_wav/generation_done.flag`，第二轮时 C++ TTS 线程仍写 `round_000` 导致 180s 超时；已改为每轮 decode 前清理所有 `round_*/tts_wav` 的旧 wav/flag，然后扫描任意 `round_*/tts_wav/generation_done.flag` 取新输出，修复后 3 轮连续通过。

## 7. 复现/运维命令（远端，连接信息按本地规约执行）

```bash
# GPU0 MiniCPM-o 4.5
CUDA_VISIBLE_DEVICES=0 nohup setsid bash $HOME/code/Muse/gpu_workers/scripts/run_omni_remote.sh \
  > $HOME/data/Muse/logs/omni.log 2>&1 < /dev/null & echo $! > $HOME/data/Muse/logs/omni.pid

# GPU1 FlashHead bridge（当前用 screen 常驻）
screen -dmS muse-bridge bash -c 'cd $HOME/code/Muse/gpu_workers && bash scripts/run_bridge_remote.sh > $HOME/data/Muse/logs/bridge.log 2>&1'

# 健康检查（node-3 的 /usr/bin/curl 缺特性，建议用 python/httpx）
# GET http://127.0.0.1:18090/health
# GET http://127.0.0.1:18091/health/ready

# 权重注意事项：MiniCPM-o Q4_K_M 必须校验
# sha256 = 1237a97ee081b8abebc47aa7dad565701e8f5f904cdc92f6723ac4281bbc0932
```

## 8. 已知限制与后续

1. 官方 FlashHead 要求 torch 2.7.1+cu128，本机受驱动 535（CUDA 12.2）与 glibc 2.17 限制改用 torch 2.6.0+cu118 + xfuser 0.4.3，功能已跑通；若后续升级驱动/系统可切回官方组合。
2. `torch.compile` 未启用（triton 无 glibc2.17 轮子），当前 3090 单块约 1.0–1.1s / 0.96s 画面（近实时）；若需更高吞吐可评估 triton-windows/新环境或编译版 triton。
3. 会话创建会重新 `omni_init`（首次约 21.6s，缓存热后约 5s），当前单路并发；并发/多会话调度在 M3 完善。
4. 水印为帧上 ASCII `AI GENERATED` 文字（PIL 叠加）；后端另有 `is_ai_generated` 标识。
5. 权重下载器当前校验字节数；Q4_K_M 损坏教训说明应在 manifest/脚本加入 sha256 强制校验，建议 M2 后续迭代补上。
6. `download_parallel.py`（本地并行 range 下载）与 `scripts/run_*_remote.sh` 已入库；远端实际路径/日志/输出/临时文件均在仓库外。
