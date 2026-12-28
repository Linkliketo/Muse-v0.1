# MUSE-M2-02 真实联调报告（backend ↔ session_bridge ↔ FlashHead Lite / MiniCPM-o 4.5）

- 任务：MUSE-M2-02（真实 `/sessions` + `/sessions/{id}/turn-mp4` 链路联调）
- 负责人：Muse-back
- 联调时间：2026-12-28
- 结论：**PASS**。后端代码无需修改；真实 bridge（18092）+ ASR（18091）与真实 MySQL/Redis/媒体存储全链路打通，本地与线上 HTTPS 均实测成功。

## 1. 环境确认

- 本地 `http://127.0.0.1:18092/health/ready` -> 200：`status=ready, service=session_bridge, model=SoulX-FlashHead-Lite, gpu_index=1, warmup_done=true, vram_used_mb=6264/24259, omni_ready=true, service_version=0.2.0`。
- 本地 `http://127.0.0.1:18091/health/ready` -> 200：`consent-asr faster-whisper small cpu int8 ready`。
- 线上 `https://sentiluna.linkling.cn/api/v1/health` -> `status=ok`（db/redis ok）。

## 2. 本地真实全链路（真实后端 app + 真实 MySQL/Redis + 真实 ASR/Bridge，唯一前缀测试账号）

- 方式：使用 `create_app(Settings(model_bridge_base_url=http://127.0.0.1:18092, model_asr_base_url=http://127.0.0.1:18091))` 启动真实 lifespan 资源，经 ASGI 调用真实业务接口（不使用任何 fake/stub）。
- 测试账号：`m2-live-caf1d991@example.com`（唯一前缀，注册走真实验证码流程，仅邮件发送器为内存录制以读取验证码）；底档 `ebe0c79b-0178-43d5-b6db-253905054c90`（512×512 PNG + Windows SAPI 中文参考录音），真实 ASR 授权核验一次通过 `match_score=0.9643`。
- `POST /api/v1/sessions`（`model_version_id=muse-rivus`）：**201**，耗时 **5.95s**，返回 `worker_session_id` 非空、`model_version_id=1232aafd-84aa-5a11-8eb6-15560a00fcbb`。
- 第 1 轮 `POST /api/v1/sessions/{id}/turn-mp4`（SAPI 中文用户语音）：**200**，耗时 **22.79s**，`duration_ms=19200`，`reply_text` 正常中文回复，`is_ai_generated=true`，`non_commercial_notice` 存在。
  - `audio_url` 播放：200 `audio/wav` 614,444 bytes；`video_mp4_url` 播放：200 `video/mp4` 511,318 bytes，文件头含 `ftyp`（MP4）。
- 第 2 轮同会话复用：**200**，耗时 **31.47s**，`duration_ms=26880`，新 `turn_id`，视频 200 `video/mp4` 且 >10KB。
- `GET /api/v1/account/summary`：`usage_today = {turns_used: 2, video_seconds_used: 47}`（第 1 轮 19.2s→20s + 第 2 轮 26.88s→27s），配额结算正确。
- 生成文件落盘在 `OUTPUT_DIR/sessions/{session_id}/turns/{turn_id}/audio.wav` 与 `video.mp4`，创建 `media_assets`（`turn_audio`/`turn_video`）。

## 3. 线上 HTTPS 真实联调（生产 18100 + 18092 反向隧道 + node-3 bridge）

- 入口：`https://sentiluna.linkling.cn`（线上后端读取服务器 `.env`：`MODEL_BRIDGE_BASE_URL=http://127.0.0.1:18092`、`MODEL_ASR_BASE_URL=http://127.0.0.1:18091`）。
- 验收账号：`front-demo@example.com`（role=user；密码经 herdr 告知，未写入仓库/报告）。
- 线上新建并授权的验收底档：`4584df7d-c63d-4e77-a361-878995a9a814`（名称「M2 线上验收角色」，512×512 PNG + SAPI 参考录音）；通过线上 `/voice-consent/start|verify` 真实 ASR 一次通过 `match_score=0.96`。
- `POST /api/v1/sessions`（`model_version_id=muse-rivus`, `delivery_type=turn_mp4`）：**201**，耗时 **6.11s**，`session_id=3c1749ee-ad2b-4989-b796-dc4feab0d79d`，`worker_session_id` 非空。
- `POST /api/v1/sessions/3c1749ee-.../turn-mp4`（SAPI 用户语音）：**200**，耗时 **13.14s**，`turn_id=f5e208ba-23c3-4244-8228-7e8d3be34898`，`duration_ms=6720`，中文回复正常，`is_ai_generated=true`。
- 媒体播放（线上鉴权）：
  - `audio_url`：200 `audio/wav` 215,084 bytes；
  - `video_mp4_url`：200 `video/mp4` 174,962 bytes，含 `ftyp`；
  - 未登录访问媒体：**401**；
  - `?token=<access_token>` + `Range: bytes=0-511`：**206**，512 bytes，`Content-Range: bytes 0-511/174962`（Range 与 Query Token 播放正常）。
- 线上 `account/summary`：`usage_today = {turns_used: 1, video_seconds_used: 7}`。

## 4. 联调发现与说明

1. **共享 DB ≠ 共享文件存储**：本地 8000 与线上 18100 共用同一服务器 MySQL/Redis，但 `UPLOAD_DIR/OUTPUT_DIR` 分别在本地与服务器磁盘。本地创建的底档在线上因服务器存储无对应肖像/参考录音会返回 404 `RESOURCE_NOT_FOUND`，线上验收需在线上重新上传底档（已为 `front-demo@example.com` 创建并完成上述线上底档 `4584df7d-...`）。
2. 首次 `POST /sessions` 包含 bridge 侧首轮预热/肖像预编码耗时约 6s；turn 生成耗时 13–31s（与模型服务实测一致），当前后端 turn 超时默认 180s（可经 `MODEL_TURN_TIMEOUT_SECONDS` 调整）。
3. 全流程未改动后端代码；生成的 v0.2-M2 契约实现（字段/错误映射/状态码）与 bridge 实际响应一致。

## 5. 可用于线上验收的账号/底档

- 账号：`front-demo@example.com`（role=user；密码由 Muse-back 通过 herdr 单独告知，不写入任何提交文件）。
- 底档：`4584df7d-c63d-4e77-a361-878995a9a814`（已授权 `is_voice_consent_verified=true`，肖像/录音位于服务器存储）。
- 参考会话/轮次：`session_id=3c1749ee-ad2b-4989-b796-dc4feab0d79d`、`turn_id=f5e208ba-23c3-4244-8228-7e8d3be34898`（线上可直接回看媒体）。
- 本地验证底档（仅本地 8000 存储可用）：`ebe0c79b-0178-43d5-b6db-253905054c90`（账号 `m2-live-caf1d991@example.com`）。

## 6. 复测命令

- 自动化：`cd backend && .venv/Scripts/python.exe -m pytest -o addopts="" -q` -> 146 passed（含 M2 全链路 stub/错误映射测试）。
- 线上手工验收：使用 `front-demo@example.com` 登录，选择底档 `4584df7d-...`，`POST /api/v1/sessions`（`model_version_id=1232aafd-84aa-5a11-8eb6-15560a00fcbb` 或省略）-> `POST /api/v1/sessions/{id}/turn-mp4` 上传语音 -> 打开返回的 `video_mp4_url`/`audio_url`（浏览器 `<video>` 可加 `?token=<access_token>`）。
