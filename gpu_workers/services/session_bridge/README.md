# session_bridge (M2/M3)

127.0.0.1:18091 常驻会话桥接服务（FastAPI/uvicorn，运行于 FlashHead 的 `.venv-flashhead`），是后端 `backend/` 唯一调用的模型服务入口：

- `GET /health/ready`：warmup 完成前 503，完成后 200（含 GPU 编号、显存占用、模型版本、omni 健康状态）。
- `POST /v1/sessions`：创建 worker 会话，绑定 `persona_profile_id`/肖像/参考录音，预编码肖像潜变量与 ⑤ 音色系统提示。
- `POST /v1/sessions/{id}/turn-mp4`（M2 保底）：上传/传入用户语音 -> ⑤ 克隆音色回复 -> ④ 逐帧渲染 -> 合成带音轨 MP4（512x512@25fps，H.264 + AAC，`-movflags +faststart`）。
- `WS /v1/sessions/{worker_session_id}/stream`（M3 内部流）：帧格式与契约 §5.2 对齐：12 字节大端头 `struct.pack('>B3xQ', frame_type, timestamp_ms)`，0x01 上行 PCM / 0x02 下行 PCM / 0x03 下行 JPEG（512x512）；20ms PCM = 320 采样点 = 640 字节；25fps 每帧对齐 640 采样点。
- `POST /v1/sessions/{id}/interrupt`：打断后停止生成，清空未消费音频与画面队列，回 `reply.interrupted`。
- `POST /v1/verify-consent`：若 M1 商定由本服务提供轻量 ASR（faster-whisper/FunASR，独立环境），返回识别文本供后端比对。
- 会话亲和：同一会话固定绑定 GPU0/GPU1 进程与上下文；`SESSION_IDLE_TIMEOUT_SEC=120` 空闲释放；默认 `max_concurrency=1`，忙时返回 `QUEUE_BUSY`。

实际接口以 `contracts/`（Muse-back 维护，captain 批准）为准；本目录在 M1 复核契约后再写实现。
