# omni_client (M2)

GPU 0 `llama-omni-server`（127.0.0.1:18090）的异步客户端封装，计划实现：

- 启动前轮询 `GET /health`，就绪后调用 `POST /v1/stream/omni_init`：传入 `model_dir`、`tts_bin_dir`、`voice_audio`（角色参考录音）、`output_dir`、`duplex_mode`（M2 先用半双工/轮次模式；M3 按需切换）。
- 一轮对话：`POST /v1/stream/prefill`（1s 16kHz WAV 音频块，无画面时按官方说明复用占位帧/纯音频参数）+ `POST /v1/stream/decode` 消费 SSE（`content` 文本 token 仅作只读字幕/审计旁路，`is_listen`/`stop` 控制轮次结束）。
- 音频采集：监听 `output_dir/round_XXX/tts_wav/*.wav`，按序号拼接为回复波形；输出采样率以官方为 24kHz，送 ④ 前重采样到 16kHz（`resample_poly`）。
- 文本 token 不送入 ④，不实现外部 ASR/TTS 级联。

注意：官方仓库 `OpenBMB/llama.cpp-omni` main @ a64932ec 同时提供 `llama-omni-server`（tools/server/server-omni.cpp）与 `llama-omni-cli`；实际 HTTP 路由字段以该提交源码为准，M2 联调前需再次核对 `omni_init`/`prefill`/`decode` 的 JSON 字段名。
