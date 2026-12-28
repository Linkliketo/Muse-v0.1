# M2-02 / M2-03 后端、契约与前端审查（MUSE-M2-02）

- 结论：**APPROVE（附 4 条非阻塞对齐/加固建议；真实 GPU bridge 端到端联调待在 18092 就绪后由 captain 验收）**
- 审查人：Muse-PR
- 日期：2026-12-28
- 审查范围：
  - 契约：`contracts/internal-model-api.md` §4 `v0.2-M2-draft`（`37a916c`）→ 冻结 `v0.2-M2`（`fb87db3`，captain 书面批准，Muse-model 已确认字段）
  - 后端：`3e72c79`（与 M5 同批提交，`backend/`）
  - 前端：`f0ccd14`（`frontend/`，Studio turn_mp4 录音/上传/播放/降级，报告 `frontend/reports/M2-03-front.md`）

## 1. 核对结果

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 内部契约冻结与一致性 | PASS | `fb87db3` 标记 `v0.2-M2` FROZEN（§4 health/ready、POST /v1/sessions、POST /v1/sessions/{worker_session_id}/turn-mp4、DELETE /v1/sessions/{worker_session_id}）；`model_bridge.py` 请求字段（`session_id`/`persona_profile_id`/`locale`/`interaction_mode`/`portrait_file`/`ref_audio_file`；turn `audio_file`+`turn_id`）与响应解析（`worker_session_id`；`reply_text/audio_base64/audio_mime_type/video_base64/video_mime_type/duration_ms/latency_ms`）逐项一致；`CHANGELOG.md` 记录冻结 |
| ASR / Bridge 端口分离 | PASS | `config.py` 新增 `MODEL_ASR_BASE_URL`（空时回退 `MODEL_BRIDGE_BASE_URL`，属性 `effective_model_asr_base_url`）与 `MODEL_BRIDGE_BASE_URL`；`main.py` 中 `HttpConsentAsrClient` 使用 ASR URL，`ModelBridgeClient` 使用 Bridge URL；本地 `.env` 仍为 `MODEL_BRIDGE_BASE_URL=http://127.0.0.1:18091`（部署需按报告设为 18092 + ASR 18091） |
| bridge 客户端健壮性 | PASS | `httpx.AsyncClient(trust_env=False)`；连接 5s / 建会话 90s / turn 180s 可配 + `asyncio.timeout` 硬截止；连接失败/超时/非 200/非法 JSON/非法 Base64/非法 MIME/空媒体/负 duration 全部映射 503 `MODEL_UNAVAILABLE`（不 500、不泄露内部响应）；`close_session` best-effort 且短超时；`aclose` 接入 lifespan 关闭 |
| POST /sessions（M2） | PASS | 权限/配额/底档/授权/模式校验保留；校验通过后从 `UPLOAD_DIR` 读取肖像/录音（魔术字节再校验）调用 bridge `/v1/sessions`；bridge 失败返回 503 且不落库 session 行；DB 提交失败 best-effort 关闭 worker 会话；成功保存 `worker_session_id` 返回 `SessionCreated`；无 bridge 时按契约优雅降级 `503 MODEL_UNAVAILABLE`（e2e 已适配跳过） |
| POST /sessions/{id}/turn-mp4 | PASS | 需登录；`get_owned_session` 按 `user_id` 过滤，非所有者/不存在 404 防 IDOR；仅 `turn_mp4` 会话允许（否则 400 `MODEL_UNSUPPORTED_MODE`）；复验底档归属/授权（`CONSENT_NOT_VERIFIED`）、模型准入/资格/配额（`MODEL_NOT_AVAILABLE`/`PASS_REQUIRED`/`ENTITLEMENT_EXPIRED`/`QUOTA_EXCEEDED`）；音频魔术字节识别（WAV/MP3/OGG/WebM）+大小限制（400/413）；懒创建 worker 会话；成功后音频/视频落盘 `OUTPUT_DIR/outputs/sessions/{session_id}/turns/{turn_id}/`，建 `media_assets(turn_audio/turn_video)`、事务内累加 `quota_usage_daily`（turns+1、ceil(duration_ms/1000) 秒），返回 `TurnMp4Response`（`reply_text`/`audio_url`/`video_mp4_url`/`duration_ms`/`is_ai_generated=true`/`non_commercial_notice`）；失败（bridge/格式/存储/DB）清理已写文件且不写配额/资产 |
| 媒体访问 | PASS | `StorageService` 支持 `outputs/` 键解析到 `OUTPUT_DIR` 并做 `is_relative_to` 路径穿越防护；`/media/{asset_id}/play` 归属校验 + Range + `?token=` + `X-AI-Generated`/`X-Non-Commercial` 保持；e2e/单测覆盖 owner 播放 |
| 测试证据 | PASS | 独立运行 `backend pytest -o addopts="" -q` → **140 passed**（含 M2 `test_model_bridge.py`/`test_turn_mp4.py`/`test_sessions.py` 全链路/越权/失败无副作用/懒创建/配额复验/维护/授权撤销/响应校验）；`alembic current` 0004 head；本地 8000 带 M2 代码，无 bridge 时 `/sessions` 返回 503 优雅降级（未 500） |
| 前端 M2-03 | PASS | `StudioPage` 新增麦克风录制（`useRecorder`）自动上传 + 文件选择；调用 `/sessions` + `/sessions/{id}/turn-mp4`（multipart `audio_file`）；视频 `controls`/`playsInline`/`controlsList="nodownload"`（ref 再设 `webkit-playsinline`/`controlsList`）；显示 `reply_text`、`non_commercial_notice`、固定 AI 生成角标；`is_download_allowed` 为 false 时隐藏下载并提示、为 true 才显示下载链接（`withMediaToken` 同源附加）；bridge `MODEL_UNAVAILABLE`/5xx 回落「模型服务待接入」且不伪造结果；`tsc 0`、`vitest 11/43 passed`、`npm run build` + clean build 无 Mock/硬编码；`m2_turn_smoke.py` 报告 PASS |
| 真实联调状态 | 待环境 | 本机 8000 的 `.env` 仍未将 `MODEL_BRIDGE_BASE_URL` 指向 18092，18092 bridge 本机探针未 ready；M2 真机端到端（真实 ⑤+④ bridge 生成 MP4）待 muse-model 在 2×3090 主机上线并经隧道映射后按报告 §4 联调；当前真实 `POST /sessions` 按设计 503 `MODEL_UNAVAILABLE`，无 500 |

## 2. 非阻塞建议（P2，M2 真机验收前建议处理/确认）

1. **`/turn-mp4` 失败 HTTP 状态码与公开契约差异（`contracts/openapi.yaml` v0.2.0）**：openapi `/sessions/{id}/turn-mp4` 响应中 `502` 为 `MODEL_UNAVAILABLE`、`503` 为 `QUEUE_BUSY`，而 `model_bridge.py`/`turn_service.py` 统一返回 **503 `MODEL_UNAVAILABLE`**。前端按 code/5xx 兼容，不影响当前 UI；建议后端改为 502 `MODEL_UNAVAILABLE`（或经 captain 批准修订契约/CHANGELOG），并在 M2 e2e 断言。
2. **turn-mp4 上传先解析后鉴权（`backend/app/api/v1/sessions.py`）**：与 M1 旧问题类似，先读取/校验上传音频再由 `process_turn_mp4` 做 `get_owned_session`；非所有者带非法音频得到 400 而非 404。建议先做会话归属校验（或轻量存在检查）再读文件，减少内存消耗与行为差异。
3. **配额结算并发原子性（`backend/app/services/turn_service.py::_increment_usage`）**：调用 bridge 前仅普通查询配额、成功后 `SELECT ... FOR UPDATE` 对已有行累加；并发 turn 可能超额扣减，首次创建当日 `quota_usage_daily` 行时两并发 insert 可能触发 `uk_quota_usage_daily_user_date` 冲突并 500。建议生成前以原子 upsert/Redis 槽位预占并在提交后结算（PRD BUG-08/17 精神），或至少对唯一冲突做 upsert 重试。
4. **部署配置核对**：本地 `.env` 仍 `MODEL_BRIDGE_BASE_URL=http://127.0.0.1:18091`（ASR 端口）；上线 M2 前必须设为 18092、`MODEL_ASR_BASE_URL=http://127.0.0.1:18091`（服务器/本地同步），否则 `POST /sessions` 会打到 ASR 服务得到 503（优雅降级但不是真实生成）；`POST /sessions` 的 M2 变更使无 bridge 时不再创建 session 行（与 M1 行为不同，前端已显示模型待接入，符合 M2 设计）。

## 3. 结论

- **M2-02（契约 v0.2-M2 + 后端）与 M2-03（前端）APPROVE**；上述 4 条 P2 不阻塞，建议在 M2 真机联调验收前处理状态码对齐与配额并发加固。真实 GPU bridge 端到端生成（MP4 落盘/播放/配额）需待 2×3090 bridge 在 18092 就绪后由 captain 组织联调验收。
