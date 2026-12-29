# MUSE-M7-01 排查报告：音色克隆不像参考声音 / 实时模式不显示视频

- 任务：MUSE-M7-01（Muse-captain -> Muse-back）
- 排查范围：后端 `POST /sessions` 到 bridge 的底档上传、公开 WS 对 `0x02/0x03` 的转发；并与 Muse-model（引擎/bridge）核对、向 Muse-front 同步前端核对项
- 结论摘要：
  1. **音色克隆不像参考声音**：**根因在 C++ 推理引擎 Token2Wav 固定音色**（`server-omni.cpp` 加载模型目录固定 `prompt_cache.gguf`，`voice_audio` 字段解析后未使用），**不在后端上传/转发，也不在 bridge 的 ref_audio 注入逻辑**。后端与 bridge 都已把用户参考录音正确送到模型系统提示。
  2. **实时模式不显示视频**：**后端 WS 对 `0x03` JPEG 原样转发、不丢帧；bridge 帧内容有效（512×512、唯一、非空）**。线上最后一次实时会话 `a9d0fb19-d4ca-4583-80be-9bdfb1bd5b55` 使用的是演示底档 `4584df7d-...`，其 `portrait` 是 **1504 字节的纯粉色占位 PNG**，bridge 输出必然是“粉色渐变 + AI GENERATED 水印”（我已直连 bridge 复现并看图确认），因此看起来像“没有视频/不显示视频”。换真实人像输入后首帧即清晰人脸。后端/ bridge 无需修复；建议更换演示底档肖像，前端可加“占位图/纯色图”提示。
- 本轮**无后端代码修复**（结论均为非后端根因）；本报告为唯一提交。

---

## 1. 音色克隆链路排查

### 1.1 后端传到 bridge 的内容（逐层核对）

| 层 | 位置 | 核对结果 |
| --- | --- | --- |
| 读底档文件 | `backend/app/services/session_service.py:93-110` | `portrait_path = storage.existing_path(profile.portrait_file_key)`、`audio_path = storage.existing_path(profile.ref_audio_file_key)`，`read_bytes()` 后经 `detect_image_type`/`detect_audio_type` 识别 MIME，构造 `portrait{N}`/`ref_audio{N}` 文件名 |
| 发 bridge | `backend/app/services/model_bridge.py:179-192` | multipart 字段：`session_id`、`persona_profile_id`、`locale`、`interaction_mode` + `files={"portrait_file": (...), "ref_audio_file": (...)}`；无字段名错位 |
| bridge 接收 | `gpu_workers/services/session_bridge/app.py:176-225` | `form.get("portrait_file")`/`form.get("ref_audio_file")` 与后端字段一致；原始字节落盘 `portrait.png`、`ref_audio.raw`；ffmpeg 转 16k 单声道 s16le WAV；仅超 15s 截止前 15s（契约建议 3–15s） |
| 注入模型 | `gpu_workers/services/session_bridge/app.py:227-230`、`omni_client.py:45-69` | `omni_init(voice_audio=ref_wav)` 后显式 `POST /v1/stream/prefill {cnt:0, audio_path_prefix: ref_wav, text:""}`（Muse-model 确认 `omni_init` 在 server-omni 中不调用 prefill，此步必要；每会话仅一次 `stream_prefill(index=0)`，`n_past=122`，`ref_audio embedding n_pos=53`，无二次/重复注入） |

**服务端实际底档文件**（`/opt/muse/data/uploads/persona_profiles/...`）：

| profile | 用户 | portrait | ref_audio | 说明 |
| --- | --- | --- | --- | --- |
| `fdfab2a4-0a00-4557-80f9-d9652e7817de`（name=111，未核验，真实用户素材） | 2952099047@qq.com | 71918B JPG，真实证件照人像 | 501164B，48k mono s16le，**5.22s**，rms 3924，peak | 真实参考录音；bridge 转换 16k 正常，不触发 15s 截断 |
| `c5aa48e2-071b-40b7-bf4f-aa900a3f4ff8`（name=lsc，已核验） | 3022493043@qq.com | 1331229B PNG，真实人像 | 506924B，48k mono，**5.28s**，rms 1861.8 | 同上 |
| `5d918c7d-5d4e-478f-825d-094be3c08939`（admin 凌诗晨，已核验） | admin@linkling.cn | 2278B WebP，真实证件照 | 1186604B，48k mono，**12.36s**，rms 861.8 | 12.36s < 15s，不截断 |
| `4584df7d-c63d-4e77-a361-878995a9a814`（M2 线上验收角色） | front-demo@example.com | **1504B PNG，纯粉色占位图** | 287450B，22.05k mono，6.52s | 线上最后一次实时会话使用的就是该底档（见 §2.3） |
| 早期测试遗留底档（多份） | 测试账号 | 70B/10B 等占位 PNG | **684B/0.02s 或 44B/0s** | 非真实用户；Muse-model 日志确认 0.02s 素材导致 `n_pos=1`。建议后续在创建底档接口增加最小时长/有效时长校验（P2，本轮不改契约） |

结论：**后端 multipart 字段名、文件读取、MIME 检测、字节内容全部正确；没有任何截断（>15s 才截，真实用户 5.2–12.4s 未截）；参考录音确实进入 Omni 系统提示**。

### 1.2 真正根因（与 Muse-model 对齐结论）

Muse-model 对 node-3 pinned `OpenBMB/llama.cpp-omni @ a64932ec` 源码与 `omni.log` 的核查：

- `tools/server/server-omni.cpp` L153 解析 `voice_audio` 到局部变量后**从未使用**（全文件仅此一处出现）；`omni_init` 不调用 `stream_prefill`。
- `omni.cpp` L4314/4370/4403：每次 `omni_init` 的 Token2Wav 只加载模型目录固定 `token2wav-gguf/prompt_cache.gguf`（`init_from_prompt_cache_gguf`）；`token2wav/readme.txt` 明确写该接口“固定样例声音”，更换示例音频需 `init_from_prompt_bundle`。
- `prompt_cache` 内含 192 维说话人 `spk_cb`；**没有任何代码用会话 `ref_audio` 重建/替换 TTS 说话人**。HF 文档同样要求除 system prompt ref audio 外还要 `model.init_token2wav_cache(ref_audio)`。
- 实测：男声参考 F0≈114Hz，模型输出 F0≈235Hz；default_ref F0≈246Hz；输出 MFCC 与 default_ref 相似度 **0.985**（与用户 ref 0.954）；两段不同男声 ref 的输出彼此 MFCC **0.994** → **输出音色固定为默认女声，未克隆**。
- 因此用户听到的“音色不像参考声音”是引擎侧限制；后端和 bridge 的参考音频注入链路是通的（系统提示 ref 位置 `n_pos=53`）。

### 1.3 修复方向（归属 Muse-model / gpu_workers，非 backend）

1. 引擎侧补丁：为 `llama-omni-server` 增加按会话 `ref_audio` 构建/加载 Token2Wav prompt bundle 的能力（`campplus` 说话人编码器 + `speech_tokenizer` 构建 `prompt_bundle`，或改为 `init_token2wav_cache(ref_audio)` / Python stepaudio2 T2W `set_ref_audio`）；当前 node-3 镜像缺这些组件/文件，bridge 单方面改不了。
2. 短期产品降级：在引擎修复前，对外文案不承诺“克隆用户音色”，或明确说明当前仅支持系统提示音色控制/默认音色；避免用户预期落差。
3. 数据治理（backend 侧可选 P2）：底档创建/授权时拒绝 <1s 或空音频，清理早期 0.02s 测试底档；不影响本次真实用户 5.2s+ 结论。

---

## 2. 实时模式视频链路排查

### 2.1 后端公开 WS 转发核对

- 代码：`backend/app/api/v1/realtime_ws.py` `bridge_loop()`：收到二进制 `data`，`len>=12` 且 `data[0] in (0x02,0x03)` 时直接 `await websocket.send_bytes(data)`；**不修改 12 字节头、不改 timestamp、不过滤/丢弃 0x03**；JSON 事件单独转发。
- 本地真实后端+真实 bridge（18092）WS 联调（session `f717bf18-355c-451f-bd05-7ee34e3a377b`，最新 `56912f3`）：
  - `0x02` 432 帧，全部 payload=640B；`0x03` 216 帧，全部 `FF D8 FF` JPEG 头；无异常；
  - timestamp 严格递增；首帧 audio `[9799, 9819, 9839]`，首帧 video `[9829, 9869, 9909]`，即 `video = tick audio + 30ms`（bridge 同 tick 设计，后端原样透传，无偏移/重排）。

### 2.2 bridge 0x03 帧内容核对（直连 bridge 18092）

| 测试 | 输入 | 结果 |
| --- | --- | --- |
| M7 诊断 1 | 演示底档 `ebe0c79b`（**纯粉占位 PNG 1504B**）+ 6.5s 参考录音 | 168 帧 `0x03`，尺寸 **512×512**，大小 7971–10412B，168 帧 payload 全唯一；首帧肉眼查看为**纯粉色渐变 + AI GENERATED 水印**（与输入肖像一致，无人物） |
| M7 诊断 2 | 真实人像 `fdfab2a4`（JPG 71918B）+ 真实 5.22s 参考录音 | 192 帧 `0x03`，全部 **512×512 JPEG**、192 帧全唯一；首帧肉眼查看为**清晰正装人脸 + AI GENERATED 水印** |
| Muse-model `ws_frame_audit.py` | 线上真实素材会话 | 816×`0x02` 全 640B；408×`0x03` 全部 PIL 解码成功 512×512 RGB（32.1–35.9KB，408 帧 hash 全唯一，亮度 std 59.6–60.3，无空/黑帧）；时间戳对齐 0 错误（首 audio 17491ms，首 video 17521=+30ms，末 video 33801，duration 16320ms） |

结论：**bridge 输出的 `0x03` 是合法、非空、逐帧变化的 512×512 JPEG；后端原样转发无误**。

### 2.3 线上“没有视频”的直接原因：演示底档肖像是纯粉色占位图

数据库最近会话（按创建时间倒序）：

```
a9d0fb19-d4ca-4583-80be-9bdfb1bd5b55 realtime_stream closed 4584df7d-c63d-4e77-a361-878995a9a814 2026-12-29 12:40:37
b8d0e381-2483-4374-8cc3-026110bc3e01 turn_mp4          created c5aa48e2-071b-40b7-bf4f-aa900a3f4ff8 2026-12-28 16:29:55
...
```

- 线上最后一次实时会话 `a9d0fb19` 来自 `front-demo@example.com` 的 **`4584df7d`（M2 线上验收角色）**；该底档 `portrait.png` 仅 1504B，是一张**上半粉红、下半淡粉的纯色占位图**（无人物）。
- FlashHead 实时视频是“以肖像为条件的说话头生成”，输入纯色占位图时输出只能是粉色渐变 + AI 水印（见 §2.2 诊断 1 实拍帧），所以用户看到的就是“没有人物视频/不显示视频”。
- 同一账号下真实用户底档 `fdfab2a4`（JPG 真实人像）用相同 bridge 直连测试，首帧即清晰人脸（见 §2.2 诊断 2），证明链路本身能出人脸视频。

### 2.4 前端侧核对

- 生产构建 `frontend/dist/assets/index-DJpBu7Bh.js` 已包含 `handleVideoFrame` / `"Invalid JPEG video frame"`（与源码一致）；`VoiceSocket.binaryType='arraybuffer'`，`parseBinaryFrame` 正确取 `frameType/timestampMs/payload`；`StudioPage.onBinary` 将 0x03 交给 `RealtimePlayback.handleVideoFrame`。
- `frontend/reports/M3-front.md` 记载其假 WS Playwright 冒烟已断言 512×512 JPEG 解码后 canvas 中心像素为帧颜色（桌面/移动端 PASS）。
- 我已同步 Muse-front 复核真实浏览器 0x03 收帧/canvas 渲染、以及确认用户使用的 profile；截至本报告完成，后端证据链已可解释用户现象（占位肖像）。若 Muse-front 在真实浏览器发现额外渲染问题，另行跟进，不归因于后端转发。

---

## 3. 结论与后续行动

| 问题 | 根因 | 归属 | 本轮处理 |
| --- | --- | --- | --- |
| 音色克隆不像参考声音 | C++ Token2Wav 固定音色 `prompt_cache.gguf`；`voice_audio` 被忽略，无会话 ref 说话人注入 | Muse-model / gpu_workers 引擎 | 已与 Muse-model 对齐并写入其 M7 报告；需引擎补丁（campplus/speech_tokenizer prompt_bundle 或 `init_token2wav_cache(ref_audio)`）；backend 无改动 |
| 实时模式不显示视频 | 线上最后实时会话使用 `4584df7d` 纯粉占位肖像（1504B PNG），bridge 只能输出粉色渐变；后端/ bridge 帧转发与 JPEG 均正常 | 数据/演示底档（captain 可更换演示肖像）；Muse-front 继续核对真实浏览器 | backend 无改动；建议将演示底档 `4584df7d` 的 portrait 换为真实人像（如 `fdfab2a4` JPG），或在角色页标注“占位肖像仅演示渐变视频” |

- 本次报告提交：见 commit `docs(m7): backend investigation report`（仅 `backend/reports/M7-investigation.md`）。
- 复现素材：本地 `D:\Sentiluna\data\tmp\m7-frames\frame_1_7605.jpg`（占位肖像输出粉图）、`D:\Sentiluna\data\tmp\m7-real-frames\b_1_8612.jpg`（真实人像输出人脸）、`D:\Sentiluna\data\tmp\m7-ab\`（ref 对照实验音频）；node-3 上 Muse-model 侧 `data/Muse/outputs/m7-frames/` 与 `gpu_workers/tests/ws_frame_audit.py` 可复跑。
