# asr (M1)

授权核验用轻量 ASR 支持（语音授权句比对，P0 最小闭环）。规划：

- 独立轻量环境运行 faster-whisper（默认 `small`，`CONSENT_ASR_BACKEND=faster-whisper`、`CONSENT_ASR_MODEL=small`），不装入 `backend/`，避免后端环境引入 CUDA 依赖。
- 对后端只暴露本机 HTTP 接口（例如 `POST /v1/transcribe`，multipart 音频 -> `{text, confidence}`），由 `session_bridge` 或独立进程提供；具体归属与契约由 Muse-back/Muse-captain 在 M1 确认。
- 仅用于授权核验，不进入语音直通主链路（主链路禁止外部 ASR 文本接力）。
