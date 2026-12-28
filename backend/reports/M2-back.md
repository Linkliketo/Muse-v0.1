# MUSE-M2-02 Muse-back 交付报告（GPU 桥接 turn-mp4 保底链路）

- 任务：MUSE-M2-02（M2 turn_mp4 真实链路 + 内部模型接口 M2 扩展）
- 负责人：Muse-back
- 完成时间：2026-12-28
- 状态：[DONE] 代码、stub 测试、内部契约草案与真实服务冒烟完成；Muse-model bridge 尚未在 18092 上线（按其 M2-plan 准备中），上线后只需配置环境变量即可打通真实模型链路

## 1. 内部契约（contracts/internal-model-api.md）

- 草案已写入并提交：commit `37a916c`，`v0.2-M2-draft`（§4）：
  - `GET /health/ready`（bridge；200 `status=ready` / 503 loading）
  - `POST /v1/sessions`（multipart：`session_id` UUID 幂等、`persona_profile_id`、`locale`、`interaction_mode`、`portrait_file`、`ref_audio_file` -> 200 `{session_id, worker_session_id, status:ready}`）
  - `POST /v1/sessions/{worker_session_id}/turn-mp4`（multipart：`audio_file` + 可选 `turn_id` -> 200 JSON `{reply_text, audio_base64(WAV 16k mono s16le), audio_mime_type, video_base64(512x512@25fps H.264+AAC faststart MP4), video_mime_type, duration_ms, latency_ms?}`）
  - `DELETE /v1/sessions/{worker_session_id}` 可选清理；错误体 `{code,message}`（400 `VALIDATION_ERROR` / 413 `FILE_TOO_LARGE` / 503 `MODEL_UNAVAILABLE`|`QUEUE_BUSY` / 500 `INTERNAL_ERROR`）
- Muse-model 已通过 herdr 确认字段一致（turn 超时建议 180-300s，已把默认 `MODEL_TURN_TIMEOUT_SECONDS` 设为 180 并支持 `.env` 调整）；待 Muse-captain 书面批准冻结为 `v0.2-M2`（冻结后补充 CHANGELOG 记录）。
- 端口拆分：`MODEL_ASR_BASE_URL`（授权核验 ASR，部署 127.0.0.1:18091，未设置时回退 `MODEL_BRIDGE_BASE_URL`）；`MODEL_BRIDGE_BASE_URL`（会话桥接，经隧道 127.0.0.1:18092）。

## 2. 后端实现

### 2.1 配置（全部来自环境变量/.env）

- `MODEL_ASR_BASE_URL`（默认回退 `MODEL_BRIDGE_BASE_URL`）
- `MODEL_BRIDGE_BASE_URL`（默认 http://127.0.0.1:18091；部署设为 http://127.0.0.1:18092）
- `MODEL_CONNECT_TIMEOUT_SECONDS`（默认 5）、`MODEL_SESSION_TIMEOUT_SECONDS`（默认 90）、`MODEL_TURN_TIMEOUT_SECONDS`（默认 180）
- `consent_asr` 调用已切换为 `MODEL_ASR_BASE_URL`（`effective_model_asr_base_url`），M1 ASR 服务不受影响。

### 2.2 ModelBridgeClient（`backend/app/services/model_bridge.py`）

- 使用 `httpx.AsyncClient(base_url=..., trust_env=False)`，避免本地 `HTTP_PROXY` 截走回环/隧道请求；连接/读取超时独立配置，并额外用 `asyncio.timeout` 限制建会话/生成总时长。
- `create_session` 上传角色肖像与参考录音 multipart，返回 `worker_session_id`；`turn_mp4` 上传用户音频并解析 Base64 WAV/MP4、校验 MIME/时长/非空。
- 任何连接失败、超时、4xx/5xx、JSON/Base64/MIME 异常都记录不含敏感信息的 warning 并映射为 `503 MODEL_UNAVAILABLE`（不 500、不泄露内部响应）。
- `close_session` 为 best-effort 清理（失败仅日志）。

### 2.3 `POST /api/v1/sessions`

- 保留既有权限/配额/底档/授权/模式校验；通过后从 `UPLOAD_DIR` 读取角色肖像与参考录音（魔术字节校验类型），调用 bridge `POST /v1/sessions` 创建 worker 会话，保存 `worker_session_id`。
- bridge 不可用/创建失败 -> 503 `MODEL_UNAVAILABLE`，**不落库会话行**；DB 提交失败时 best-effort 关闭 worker 会话。返回 `SessionCreated` 含 `worker_session_id`。

### 2.4 `POST /api/v1/sessions/{id}/turn-mp4`

- 需登录；会话归属校验（非所有者/不存在 -> 404 防 IDOR）；仅 `delivery_type=turn_mp4` 会话允许（否则 400 `MODEL_UNSUPPORTED_MODE`）；再次校验底档归属/授权（未核验 403 `CONSENT_NOT_VERIFIED`）、模型状态准入/通行票资格/日轮数配额（403 `MODEL_NOT_AVAILABLE`/`PASS_REQUIRED`/`ENTITLEMENT_EXPIRED`、429 `QUOTA_EXCEEDED`）。
- 上传音频经魔术字节识别（WAV/MP3/OGG/WebM）与大小限制（400 `FILE_INVALID_TYPE` / 413 `FILE_TOO_LARGE`）。
- 旧会话若缺 `worker_session_id` 会按底档文件懒创建 worker 会话。
- 调用 bridge `turn-mp4` 成功后：回复音频/视频落盘到 `OUTPUT_DIR/sessions/{session_id}/turns/{turn_id}/audio.{wav,mp3,ogg}` 与 `video.mp4`，创建 `media_assets`（`turn_audio`/`turn_video`，归属当前用户），事务内递增 `quota_usage_daily`（`turns_used+1`、`ceil(duration_ms/1000)` 秒），返回契约 `TurnMp4Response{turn_id, reply_text, audio_url, video_mp4_url, duration_ms, is_ai_generated=true, non_commercial_notice}`。
- 失败（bridge 503/格式错误/存储失败/DB 失败）不扣配额、不产生 `media_assets` 与残留文件（已保存文件会清理）。
- `StorageService` 支持两个根：角色文件在 `UPLOAD_DIR`，生成媒体以 `outputs/...` 键解析到 `OUTPUT_DIR`；`GET /api/v1/media/{asset_id}/play` 对生成音频/视频照常提供归属校验播放、Range 与 `X-AI-Generated`/`X-Non-Commercial` 响应头。

## 3. 测试

```text
$ cd backend && .venv/Scripts/python.exe -m pytest -o addopts="" -q
140 passed in 116.77s   # 含 M5 新增测试；M2 相关见下
```

M2 新增/更新测试（`tests/test_turn_mp4.py`、`tests/test_model_bridge.py`、`tests/test_sessions.py`）：
- `session -> worker_session_id -> turn-mp4 -> OUTPUT_DIR 文件 -> media play -> usage 结算` 全链路（WAV/WebM）。
- 越权（他人会话/媒体 404）、未登录 401、realtime 会话 400、非法音频 400、超限 413、未知会话 404。
- bridge 会话创建失败 503 且无 session 行；turn 失败 503 且无 turn 素材、无文件、无配额行，重试成功后仅结算一次。
- 懒创建 worker 会话；turn 前重新校验配额 429、maintenance 403、授权撤销 403 且不调用 bridge。
- `ModelBridgeClient`（httpx MockTransport）：multipart 字段、`trust_env=False`、成功解析、503/400/500/非 JSON/空 worker_id/非法 Base64/非法 MIME/负 duration/连接失败全部映射 `503 MODEL_UNAVAILABLE`，close 不抛异常。

## 4. 真实服务与联调状态

- 本地 8000 已用最新代码重启，`GET /api/v1/health` -> `status=ok`。
- 当前 Muse-model bridge 尚未在 node-3 启动（M2-plan 为部署准备阶段）；本地 `.env` 尚未指向 18092 隧道。因此真实 `POST /sessions` 当前会以 `503 MODEL_UNAVAILABLE` 优雅降级（不 500），页面可显示模型待接入。
- Bridge 上线后的对接步骤：
  1. 建立到 node-3 的 SSH 隧道，将远端 18091（bridge）映射为后端本机 `127.0.0.1:18092`；
  2. 本地/服务器 `.env` 设置 `MODEL_BRIDGE_BASE_URL=http://127.0.0.1:18092`、`MODEL_ASR_BASE_URL=http://127.0.0.1:18091`（其余超时按需设置）；
  3. 重启后端，先 `curl http://127.0.0.1:18092/health/ready` 确认 200 `ready`，再走 `POST /api/v1/sessions` -> `POST /api/v1/sessions/{id}/turn-mp4` 真机联调。
- 无任何模型权重/GPU 依赖进入 backend venv；backend 仅通过 HTTP 调用 bridge。

## 5. 交付边界

- 修改 `backend/` 与 `contracts/internal-model-api.md`（草案 commit `37a916c`）；未改 `gpu_workers/`、`frontend/`、`infra/`、`docs/`、根配置。
- 未提交 `.env`、`.venv`、上传/生成文件、真实密钥。M5 实现与测试同批在后续 commit 中提交，详见 `backend/reports/M5-back.md`。
