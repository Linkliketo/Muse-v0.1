# session_bridge - M2 会话桥接服务（已实现）

GPU1 常驻 FastAPI 服务，监听 `127.0.0.1:18091`（远端 GPU 主机；后端经 SSH 隧道映射到 `127.0.0.1:18092`）。同进程内常驻 FlashHead Lite 引擎，并通过本机 HTTP 调用 GPU0 的 `llama-omni-server`（`127.0.0.1:18090`）。与 M1 CPU ASR 服务拆分：ASR 保持在后端 `MODEL_ASR_BASE_URL=127.0.0.1:18091`（本地 Windows），bridge 走 `MODEL_BRIDGE_BASE_URL=127.0.0.1:18092`。

## 接口（对齐 `contracts/internal-model-api.md` v0.2-M2）

- `GET /health/ready`：加载/warmup 完成且 omni `/health` 正常返回 200 `{"status":"ready","service":"session_bridge","ready":true,"model":"SoulX-FlashHead-Lite","model_version":...,"gpu_index":1,"warmup_done":true,"vram_used_mb":...,"vram_total_mb":...,"omni_ready":true,...}`；否则 503。
- `POST /v1/sessions`：multipart `session_id`（幂等）、`persona_profile_id`、`locale`、`interaction_mode=voice_direct`、`portrait_file`、`ref_audio_file`。保存文件，预编码肖像 LTX-VAE 潜变量（会话级缓存），参考音频转 16kHz/截断 15s 后 `omni_init` + `prefill(cnt=0)` 注入音色。返回 `{"session_id","worker_session_id","status":"ready"}`。
- `POST /v1/sessions/{worker_session_id}/turn-mp4`：multipart `audio_file`、可选 `turn_id`。用户音频转 16k 单声道、1s 分块 prefill ⑤ → decode SSE（文字只读旁路）→ 收集 TTS wav 重采样 16kHz → ④ 流式生成 512×512@25fps（每帧 640 采样点、AI GENERATED 水印）→ 合成 H.264+AAC faststart MP4 → 返回 JSON `{reply_text, audio_base64, audio_mime_type:"audio/wav", video_base64, video_mime_type:"video/mp4", duration_ms, latency_ms}`。
- `DELETE /v1/sessions/{worker_session_id}`：释放会话缓存。
- 错误体 `{"code","message"}`：400 `VALIDATION_ERROR`、413 `FILE_TOO_LARGE`、404 `NOT_FOUND`、503 `MODEL_UNAVAILABLE`/`QUEUE_BUSY`、500 `INTERNAL_ERROR`。

## 启动（远端 GPU 主机）

```bash
# 环境：$HOME/conda-envs/flashhead（Python 3.10 + torch 2.6.0+cu118 + xfuser 0.4.3 + ...）
cd "$HOME/code/Muse/gpu_workers"
CUDA_VISIBLE_DEVICES=1 bash scripts/run_bridge_remote.sh
# 实际部署用 screen -dmS muse-bridge ... 常驻，日志 $HOME/data/Muse/logs/bridge.log
```

配置全部来自环境变量（默认基于 `$HOME/data/Muse`）：`RUNTIME_DIR`、`MINICPMO_MODEL_DIR`、`SOULX_FLASHHEAD_DIR`、`FLASHHEAD_WAV2VEC_DIR`、`FLASHHEAD_CODE_DIR`、`OMNI_BASE_URL`、`BRIDGE_HOST/PORT`、`FLASHHEAD_ENABLE_COMPILE=0`、`FLASHHEAD_ADD_WATERMARK=1`、`MAX_UPLOAD_SIZE_MB=50`、`M2_TURN_TIMEOUT_SECONDS=300`。

## 模块

- `app.py`：FastAPI 路由/会话/并发锁/错误码。
- `omni_client.py`：`llama-omni-server` 客户端（omni_init/prefill/decode SSE/收集 TTS wav，清理旧 round 输出后按 flag 收集）。
- `flashhead_engine.py`：FlashHead Lite 常驻引擎（加载一次、warmup、肖像潜变量复用、24 帧/块流式生成、水印、MP4 封装）。
- `audio_utils.py`：ffmpeg 解码转 16kHz 单声道 WAV、`resample_poly` 重采样、640 采样点/帧对齐。
- `config.py`：环境变量配置（默认 `$HOME/data/Muse/...`，不含连接信息）。

## M3 内部实时流 WS（已实现，v0.3.0）

- `WS /v1/sessions/{worker_session_id}/stream`（同端口 18091）：
  - 握手：首条 `session.start{sample_rate:16000}` -> `session.ready{session_id,worker_session_id}`；未知会话 `error{NOT_FOUND}` + close 4404；首条非法 `error{VALIDATION_ERROR}` + close 4400。
  - 二进制帧同公开 `ws-protocol.md`：12 字节大端头 `>B3xQ`，`0x01` 上行 PCM（16k mono s16le 20ms=640B）、`0x02` 下行 PCM、`0x03` 下行 JPEG 512×512@25fps（每帧 640 采样/40ms，AI GENERATED 水印），timestamp_ms 相对 session.ready 单调递增（音频 ts、ts+20；视频 ts+30；下一 tick ts+40）。
  - VAD：20ms 帧 RMS 阈值 350 int16；检测到语音后静音 >=700ms 触发本轮；支持可选内部 `turn.end`；生成期间上行 0x01 忽略。
  - 事件：`reply.start`（触发即发）-> `reply.text_delta`（16 字分片，只读旁路）-> 40ms tick 2×0x02 + 1×0x03 -> `reply.done{audio_duration_ms}`；`session.interrupt` 立即回 `reply.interrupted{reply_id}` 并停止该 reply 后续帧/不发 done（实测 5.6ms，0 后续帧）；`session.ping` -> `session.pong`。
  - 并发：复用 `op_lock` 单路，忙时 `error{QUEUE_BUSY}`；WS 断开取消在途生成、释放锁并清理临时目录；DELETE 释放会话。
  - 测试：`tests/ws_smoke.py`（node-3，httpx + websockets）；实测报告见 `reports/M3-model.md`。
