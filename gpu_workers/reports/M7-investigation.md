# MUSE-M7-01 排查报告：音色克隆不像 / 实时模式不显示视频

- 任务：`MUSE-M7-01`（Muse-captain -> Muse-model）
- 范围：`gpu_workers/`（另按授权写 `docs/guides/` 供 M7-02 指南）
- 结论摘要：
  1. **音色克隆**：bridge 传参与文件转换正常，`prefill(cnt=0)` 已把参考音频正确注入 omni 多模态 system prompt 的 ref voice 位置；**根因在推理引擎**——pinned `llama.cpp-omni` 的 `server-omni.cpp` 忽略 `voice_audio` 参数，且 `omni.cpp` 的 Token2Wav 只加载固定 `token2wav-gguf/prompt_cache.gguf`（固定说话人 `spk_cb`），从不按会话参考音频重建/切换 prompt cache。模型输出音色固定为默认女声，与用户参考音色无关。bridge 无法单独修复，已评估两条引擎级修复路线及工作量。
  2. **实时模式视频**：bridge 生成的 `0x03` JPEG 全部有效（512×512 RGB、可解码、帧间唯一、无黑帧、与 `0x02` 时间戳对齐 0 错误），后端原样转发；本地平滑链路下前端 Canvas 渲染 120 帧正常。**公网链路**的 WS 帧到达严重成簇/滞后（96 帧/3.84s 媒体实际跨度约 7.7s，簇间隔 200–720\,ms），前端 `RealtimePlayback` 的 `maxStaleFrameMs=120ms` 丢弃策略把滞后帧全部判为 stale，导致画布停在黑屏/首帧；叠加“整轮生成完才下发首帧”（公网首帧约 15–25\,s）与线上占位粉色肖像，用户感知为“实时模式没有视频”。定位为**公网传输抖动/带宽 + 前端播放缓存策略**问题，不是 bridge JPEG 生成问题。

## 1. 证据链：音色克隆

### 1.1 数据链路逐层核对

| 层 | 行为 | 验证结果 |
| --- | --- | --- |
| 前端/后端 | persona 参考录音保存到 `MediaAsset`，`POST /v1/sessions` multipart 带 `portrait_file`/`ref_audio_file` | Muse-back 核查字段正确；服务端文件存在（真实用户底档：48k 5.22s WAV；另有测试占位 6.52s 22.05k WAV） |
| bridge `/v1/sessions` | 保存 `ref_audio.raw`，`ffmpeg` 转 16k mono s16le，截断到 15s 写入 `ref_audio_16k.wav` | 近期测试会话 ref 5.28s/12.36s 正常转换；早期测试 persona 有 0.02s（684B，320 samples）的无效参考录音，APM `n_pos=1`，属素材问题，不是本次线上用户主因 |
| bridge `omni_client.init_context` | `POST /v1/stream/omni_init`：`{"media_type":1,"use_tts":true,"duplex_mode":false,"tts_gpu_layers":99,"token2wav_device":"gpu:0","output_dir":...,"voice_audio":<ref_wav>}`；随后 `POST /v1/stream/prefill {"audio_path_prefix":<ref_wav>,"cnt":0,"text":""}` | `server-omni.cpp` L153 解析 `voice_audio` 后**未使用**（全文件仅此一处出现）；`omni_init` 内不调用 `stream_prefill` |
| llama.cpp-omni 系统提示 | `stream_prefill(index=0)` 在 `voice_clone_prompt` 与 `assistant_prompt` 之间嵌入 `omni_audio_embed_make_with_filename(ref_audio)` | omni 日志实测：`system prompt ref_audio: .../ref_audio_16k.wav`、`ref_audio embedding: n_pos=53`、`n_keep=122`；每会话仅一次 `stream_prefill(index=0)`，无双重 prefill（`system_prompt_initialized` 也会阻止二次 index=0） |
| llama.cpp-omni Token2Wav | `omni_init` 固定执行 `token2wav_session->init_from_prompt_cache_gguf(..., prompt_cache.gguf, ...)`（`omni.cpp` L4314/L4370/L4403） | `tools/omni/token2wav/readme.txt` 明确：`init_from_prompt_cache_gguf` 是“固定样例声音”；更换示例音频必须用 `init_from_prompt_bundle`。`prompt_cache.gguf` 内含 192 维说话人 `spk_cb` 与流式缓存，`Token2Mel` 用它做说话人条件，代码中无任何路径用 session ref wav 重建/替换它 |

> 关于 `docs/reference/llamaomni.md` L497 的“omni_init 内部已完成 index=0 prefill”：该说明对应旧版 `server.cpp`（其 handler 会主动调用 `stream_prefill(voice_audio, "", 0)`）；pinned 的 `server-omni.cpp` 没有这段逻辑，因此 bridge 显式调用 `prefill(cnt=0)` 是必要且正确的，不会造成双 prefill 或上下文错位。日志中每个会话只有一个 `stream_prefill(index=0)`，随后直接进入 `index=1..N` 的用户音频块。

### 1.2 输出音色实测（客观特征）

对近期两个会话的参考音频与生成的回复 WAV 做 F0 中位数与简化 MFCC 特征（40ms 帧、自相关 F0、26 带 log-mel + DCT，仅用于相对比较；非正式说话人识别模型）：

| 文件 | 时长 | 中位 F0 | 说明 |
| --- | --- | --- | --- |
| `ref_A`（用户参考） | 5.28s | 114.3 Hz | 男声 |
| `out_A`（回复 TTS） | 2.88s | 235.3 Hz | 输出女声 |
| `ref_B`（另一用户参考） | 12.36s | 111.9 Hz | 男声 |
| `out_B`（回复 TTS） | 4.80s | 280.7 Hz | 输出女声 |
| `default_ref`（仓库默认参考音） | 6.02s | 246.2 Hz | 默认女声 |

MFCC 余弦相似度（越高越接近）：`out_A` vs `default_ref` = **0.985**，vs `ref_A` = 0.954；`out_B` vs `default_ref` = **0.990**，vs `ref_B` = 0.918；两个不同男声 ref 的回复彼此相似度 **0.994**。结合源码证据：输出音色锁定在 `prompt_cache.gguf` 的默认说话人，system prompt 中的 ref audio 只能影响语义/部分韵律，无法改变 vocoder 的说话人嵌入。

与 Hugging Face 官方 MiniCPM-o-4.5 用法对照：官方 voice cloning 示例除 `get_sys_prompt(ref_audio=...)` 外，还要求 `model.init_token2wav_cache(ref_audio)`（`docs/reference/minicpmo_hf.md` L1305/L1415）；当前 C++ `server-omni` 缺少的正是“按会话 ref audio 初始化 Token2Wav cache”这一步。

### 1.3 根因判定与修复可行性评估

**根因：引擎能力限制（pinned `llama.cpp-omni` 的 server-omni/Token2Wav 路径），不是 bridge 传参遗漏。** bridge 传给 `/v1/stream/omni_init` 的 `voice_audio` 被 server 忽略，但 bridge 已用 `prefill(cnt=0)` 补偿了 system prompt 的 ref voice 注入；剩余缺口只能在引擎层补。

可行修复方向与工作量评估：

| 方案 | 做法 | 缺失依赖/改动 | 预计工作量与风险 |
| --- | --- | --- | --- |
| A. `prompt_bundle` 方案 | 在 `omni.cpp` 中按每会话 ref wav 计算并加载 `PromptBundle`（`spk_f32.bin`、`prompt_tokens_i32.bin`、`prompt_mel_btc_f32.bin`），或用现有 `Token2WavSession::init_from_prompt_bundle`/`start_stream_with_prompt` 切换 cache | 需要 `campplus.onnx`（说话人编码器，~27MB）、`speech_tokenizer_v2_25hz.onnx`（~474MB）、mel 提取与对应 Python/ONNX 依赖；当前镜像/节点未下载这些文件；需改 `omni.cpp`/`server-omni.cpp` 并重编（或离线生成 prompt_cache.gguf 再替换） | 约 0.5–1.5 人日（含模型下载、构建、会话切换与回归）；需额外验证每会话切换开销与并发安全，显存增加有限 |
| B. Python T2W 路径 | 启用 `use_python_token2wav`，在 `omni_init` 接受 `voice_audio` 并调用 `set_python_t2w_ref_audio(ref_wav)`（当前 `omni.cpp` 固定写死默认 `default_ref_audio.wav`） | 需要 `stepaudio2-minicpmo==0.1.1`、torch/torchaudio 与 `pyt2w/token2wav` 下的 `flow.pt`/`hift.pt`/`campplus.onnx`/`speech_tokenizer_v2_25hz.onnx`（约 1.2GB+）；需在 GPU0 环境装 torch 并补 C++ 参数传递 | 约 1 人日；依赖多、离线安装与显存/启动时间风险较高，需确认与 C++ 路径切换策略 |
| C. 仅改 bridge | 无法改变 Token2Wav `spk_cb`；只能保证 system prompt ref audio 正确注入与素材质量校验 | 不能解决音色克隆 | 不应作为“已修复”宣称 |

建议：将 A（优先）或 B 作为后续独立任务排期，并增加验收测试：用两个音色差异明显的 ref（男/女）分别建会话，对比输出 F0/MFCC 或说话人嵌入余弦相似度，要求输出更接近对应 ref 而不是默认女声。当前 bridge 侧不改接口；若引擎修复需要后端透传/契约字段（例如显式 ref 选择或质量告警），Muse-back 已表示可随时配合。

## 2. 证据链：实时模式视频

### 2.1 bridge 侧帧审计（`gpu_workers/tests/ws_frame_audit.py`）

在 GPU 节点直连 bridge `127.0.0.1:18091` 运行真实一轮（真实人像 + 参考录音 + 用户语音），结果 `rc=0`：

| 指标 | 实测值 |
| --- | --- |
| 0x02 音频帧 | 816 帧，全部 payload=640 字节 |
| 0x03 JPEG 帧 | 408 帧，全部 PIL 解码成功；`512×512`、RGB、`format=JPEG` |
| JPEG 大小 | 32,059–35,861 字节，平均 33,698 字节 |
| 帧内容 | 408 帧 SHA-1 全唯一；像素标准差 59.58–60.26（无空帧/全黑帧） |
| 数量对齐 | 816:408 = 2:1；`audio_duration_ms=16320` = 408×40 |
| 时间戳 | 严格递增；第一音频 ts=17491，第一视频 ts=17521（=+30ms），最后视频 ts=33801；对齐错误 0 |

P2 修复后复跑（加入 `unique_hashes == n_video` 与 `done_ms == n_video*40` 断言）：720 音频帧 / 360 视频帧 / 360 唯一 hash / `alignment_bad=0` / `audio_duration_ms=14400`，`rc=0`。

此前 `tests/ws_smoke.py` 亦得到 512×512 JPEG、576 音频/288 视频、打断 5.6ms/0 后续帧；Muse-back 独立直连 bridge 也测得 168–192 帧全部 512×512 有效 JPEG（8–22KB），真实人像首帧为清晰人脸+`AI GENERATED` 水印；占位肖像（纯粉色）输出粉色渐变属素材内容而非丢帧。样本保存于 GPU 节点 `$DATA/Muse/outputs/m7-frames/`。

### 2.2 本地平滑链路：前端渲染正常

用 Playwright（Chromium，fake mic）实测：

- **本地 dev 前端（`127.0.0.1:5174`）+ 本地后端（`127.0.0.1:8000`）+ GPU 节点 bridge（18092 隧道）**，选真实人像底档：
  - 收到 120×`0x03`；`createImageBitmap` 成功 120 次、失败 0；Canvas `drawImage` 调用 120 次；画布像素 `mean≈181.3, std≈70.4`（人像内容，非黑屏），说明前端 `RealtimePlayback`/Canvas 渲染路径本身正常。
- 公网 `https://sentiluna.linkling.cn`（同一套前端源码/构建）：
  - 能收到 `0x02`/`0x03`，`createImageBitmap` 成功（120 帧），但 Canvas `drawImage` 仅 0–1 次，像素停在黑屏或首帧粉色；即帧已到浏览器但几乎不再绘制。

### 2.3 公网传输时序：成簇/滞后导致前端丢弃

用 Python WS 直连公网后端 `/ws/v1/sessions/{id}` 实测（线上测试底档，合成 1s 220Hz 语音 + 1s 静音触发 VAD）：

- `0x03` 的帧内时间戳本身严格相差 40ms（正常），但**到达时间**成簇且平均滞后增长：首视频到达相对媒体时间已有约 1.0s 偏移，后续 lag 到 1–2s；相邻到达间隔出现 200–720ms 的簇间隔；96 帧（3.84s 媒体）从首帧到 `reply.done` 实际跨度约 7.7s（有效吞吐约 250KB/s，而 512×512 JPEG@25fps 的码率约 0.5–0.85MB/s）。本地 dev 通过本地后端到同一 bridge 的路径则接近匀速（120 帧在约 6s 内完成，draws=120）。
- 前端 `RealtimePlayback` 逻辑：首个 `0x02` 到达时把媒体时间戳锚定到 `AudioContext.currentTime + 80ms`；`VideoFrameQueue.takeDue` 把早于 `mediaTime - 120ms` 的帧全部丢弃；`handleAudioFrame` 对晚于计划时间 35ms 的音频帧也直接丢弃。公网突发/滞后下，首帧有时被丢，后续帧经常整体落在 stale 窗口之外，于是画布停在黑屏或第一帧（且线上测试底档的肖像是纯粉占位图，第一帧也只是粉色渐变）。
- 叠加体验因素：当前实现是“整轮 omni + FlashHead 生成完成后才按 40ms tick 下发”，公网首帧实测约 15–25s；在首帧到达前画布保持黑色，用户容易判断为“没有视频”。

### 2.4 归因与修复建议

- **不是 bridge JPEG 生成问题**：帧数量、尺寸、可解码性、时间戳对齐、唯一性均通过审计；也不是后端丢帧/改帧（Muse-back 核查原样转发）。
- **直接原因**：公网链路（浏览器↔后端 / 后端↔bridge 隧道）的突发/带宽限制 + 前端播放缓冲对迟到帧的硬丢弃策略。前端修复建议（已同步 Muse-front）：
  1. 当队列中帧全部晚于媒体时钟时，不要全部丢弃；应绘制最新收到的帧（latest-frame 降级）或对超过阈值（如 300–500ms）的滞后重新锚定时钟，避免 canvas 永远空白/停在首帧；
  2. 增大/自适应 jitter buffer 与 `maxStaleFrameMs`，并允许音频迟到重排或加大容忍；对突发流做平滑；
  3. 首帧前在 UI 上显示生成进度/占位，避免黑屏被误认为失败；
  4. 后端/基础设施排查服务器↔bridge 反向隧道与公网代理是否限速/缓冲；必要时降低 bridge JPEG quality（例如 85→70–75）以降低 0x03 码率，但这只是辅助，不能替代前端抖动处理。
- 另：线上验收请使用真实肖像底档；纯粉占位底档本身不会产生人脸视频（属数据问题）。

## 3. 交付物与复现

- `gpu_workers/tests/ws_frame_audit.py`：bridge WS 帧审计脚本（逐帧验证 0x02/0x03、时间戳对齐、保存样本）。
- 复现命令（GPU 节点 flashhead 环境）：`python tests/ws_frame_audit.py --sample-dir $DATA/Muse/outputs/m7-frames`（`rc=0` 表示全部通过）。
- `gpu_workers/tests/ws_smoke.py`：上一里程碑的真实轮次 + 打断测试。
- Muse-back 独立报告：`backend/reports/M7-investigation.md`（已采纳音色根因与占位肖像说明）。
- 已同步 Muse-front：临时抓帧与公网到达时序证据（本地临时目录，不纳入仓库）、前端修复建议；同步 Muse-captain 进展。

## 4. 后续待办

1. 引擎音色克隆修复（A 方案优先）单独立项；修复前在文档/产品说明中明确当前实时音色为默认模型音色，不宣称克隆效果。
2. Muse-front 实现公网抖动下的降级绘制/重锚定，并回归公网实时视频；Muse-back/基础设施确认公网 WS 通道带宽与隧道稳定性。
3. bridge 可选：JPEG quality 降到 70–75 做实测对比（不改变契约的 512×512@25fps）。
