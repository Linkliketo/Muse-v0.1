# REVIEW — MUSE-M1-01（Muse-back：认证/底档/授权核验/会话闸/MySQL 迁移）

- 结论：**APPROVE（rev.3：`c092952` 修复 P1-1，`6bd425e` 修复并发 start 死锁 500；独立复测通过）**
- 审查范围：`e0df81c` + `19ac4c1` + `2c0be53` + `c092952` + `6bd425e`（仅 `backend/`、`contracts/internal-model-api.md`、`contracts/CHANGELOG.md`）
- 审查日期：2026-12-27
- 审查人：Muse-PR
- 配套证据：`tests/e2e/test_m1_api.py`（实时 API 接口测试，**7 passed**）

## 1. 必改项（P1，阻塞 M1 APPROVE）

### P1-2 并发 `POST /voice-consent/start` 触发 InnoDB 间隙锁死锁 → 500 —— 已修复（rev.3，commit `6bd425e`）

- 原问题（前端联调发现）：同一 profile 并发调用 start 时，事务内「UPDATE pending 挑战 + INSERT 新挑战」在 InnoDB REPEATABLE READ 下形成间隙锁死锁，其中一个请求返回 500 INTERNAL_ERROR（React StrictMode 双挂载可触发）。
- 修复核对：`consent_service.py` 在 `start_voice_consent` 中先对 `persona_profiles` 行 `SELECT ... FOR UPDATE` 串行化同一用户的并发 start，再执行旧 pending 置 expired 与新挑战 INSERT；保持「新 start 使旧 pending 失效」语义；新增 `_mirror_challenge_to_redis` 助手不改变行为。锁顺序：profile 行锁 → challenge 行更新/插入，未引入反向加锁路径，无新死锁风险。
- 独立复测：`backend pytest -o addopts="" -q` → **74 passed**；`tests/e2e` → **7 passed**；对运行中 8000 实测 5 线程并发 start 同一 profile → **`[200, 200, 200, 200, 200]`**。

### P1-1 `DELETE /api/v1/persona-profiles/{id}` 在存在关联会话时返回 500 INTERNAL_ERROR —— 已修复（rev.2）

- 修复验证（commit `c092952`）：`backend/app/services/persona_service.py` 在 `delete_persona_profile` 事务内先 `delete(Session).where(Session.persona_profile_id == profile.id)`，再删 challenges/media/profile；新增 `backend/tests/test_persona_profiles.py` 回归用例。
- 独立复测：`backend pytest -o addopts="" -q` → **74 passed**；`tests/e2e` 实时 API → **7 passed**（含 `test_delete_profile_after_session_is_clean` 返回 200 `deleted=true` 且随后 GET 404）。
- 同时已处理 P2-1/P2-2：`voice_consent.py` verify 先 `get_owned_profile`（非所有者 404 先于文件读取）；`/voice-consent/start` 加 `consent_start_user` 10/min 限流；`CHALLENGE_TEMPLATES[2]` 改为更易识别的措辞。
- 保留以下原始记录作为审查轨迹：

- 位置：
  - `backend/app/services/persona_service.py:157-174`（`delete_persona_profile` 只显式删 `voice_consent_challenges`、`media_assets`，随后直接删 profile）
  - `backend/alembic/versions/20261227_0001_m1_core.py`：`fk_sessions_persona_profile_id ... ondelete="RESTRICT"`（`backend/app/models/entities.py:297-300` 同）
- 原因：M1 已允许用户用已授权底档创建 `sessions` 行；此后删除该底档触发 MySQL 外键 `RESTRICT` 违规（`IntegrityError`），未被业务层处理，经全局异常处理器返回 **500 `INTERNAL_ERROR`**。违反契约"删除本人角色底档并级联删除存储中肖像与参考录音"及 M1 "用户可删除自己的角色底档"的要求，且将内部异常暴露为 500。
- 复现（真实 API，已纳入 `tests/e2e/test_m1_api.py::test_delete_profile_after_session_is_clean`）：
  1. 用户 A 创建底档并通过授权核验；
  2. `POST /api/v1/sessions`（`voice_direct` + `turn_mp4`）返回 201 创建会话；
  3. `DELETE /api/v1/persona-profiles/{id}` → **500** `{"code":"INTERNAL_ERROR",...}`（期望 200 `{"deleted": true}`）。
- 修改要求（任选其一，推荐 A）：
  - A. 在 `delete_persona_profile` 同一事务内先删除/标记关闭该底档关联的 `sessions`（如 `delete(Session).where(Session.persona_profile_id == profile.id)`，并注意后续 M2/M3 若需保留历史记录则改为软删+解除强引用），再删 profile；确保 DB 与存储文件清理一致。
  - B. 若产品决定"有进行中/历史会话时禁止删除"，则在服务层预检并返回明确的 4xx 域错误码（如 409 `RESOURCE_IN_USE`），不得 500；同时修改契约/CHANGELOG 并经 captain 批准。
  - 补充：为该场景添加 backend 单元/接口测试，并保留 `tests/e2e/test_m1_api.py::test_delete_profile_after_session_is_clean` 直到通过。

## 2. 已核对通过项

| 审查项 | 结果 | 证据 |
| --- | --- | --- |
| 目录纪律 | PASS | 3 个 commit 仅涉及 `backend/` 与 `contracts/internal-model-api.md` + `contracts/CHANGELOG.md`；`.venv`/`.env`/上传目录未入库；`contracts/internal-model-api.md` 冻结已记录 CHANGELOG |
| 后端测试 | PASS | 独立运行 `backend/.venv/Scripts/python.exe -m pytest -o addopts="" -q` → **71 passed** |
| 契约逐字段一致性 | PASS | 实时 E2E 校验：`/health` envelope；`/models` 含 ModelSummary 全部必填字段（`interaction_mode=voice_direct`、`delivery_types=[realtime_stream,turn_mp4]`、`is_download_allowed=false`、`render_mode=video_mp4`、无 cteg/flame/avatar_params/param_stream/3d_render）；`/auth/register` TokenPair 字段；`/me`；`/persona-profiles` 全字段；`voice-consent/start` `{challenge_id,challenge_text,expires_at}`；`verify` `{is_voice_consent_verified,voice_consent_at,match_score}`；`POST /sessions` `SessionCreated` 全字段与 `ws_path` 语义（realtime→路径、turn_mp4→null）；`DELETE` `{deleted:true}`（无会话时） |
| 契约代码级一致性 | PASS | Pydantic schema 与 `openapi.yaml v0.1.0` 字段/枚举一致；`/ws` 未在 M1 实现（M3）；`contracts/internal-model-api.md` v0.1-M1 与 backend `HttpConsentAsrClient`（multipart `audio`+`challenge_text`+`language`、`trust_env=False`、30s 超时、503 映射 `MODEL_UNAVAILABLE`）一致 |
| MySQL 5.7 适配 | PASS | 迁移与实体：8 表复数 snake_case、`id` CHAR(36) ascii_bin、`<单数>_id`、布尔全 `is_*`、时间全 `_at`（DATETIME(6) UTC）、枚举 VARCHAR(32)+显式命名 `ck_`、`pk_/fk_/uk_/idx_` 命名；无 `JSONB`/`gen_random_uuid`/`asyncpg`/PG 原生 ENUM（独立脚本扫描确认）；应用层校验 `app/core/validation.py`（枚举/配额/输出模式）+ Pydantic（Literals/EmailStr/长度）+ `tests/test_validation.py` 覆盖；UUID 应用侧 `uuid4()` |
| 迁移升降级 | PASS（作者实测 + 结构复核） | 作者报告 `alembic upgrade head` / `downgrade base` / 再 `upgrade head` 在 MySQL 5.7.44 通过，种子 5 系列 + `muse-rivus`；迁移 downgrade 逆序删除表与外键，逻辑完整 |
| 认证安全 | PASS | 密码 Argon2（`asyncio.to_thread`）；JWT HS256 严格 `algorithms=[settings.jwt_algorithm]`、要求 `exp`、区分 access/refresh type；refresh token 仅存 SHA-256 哈希、轮换时吊销旧 `auth_sessions`；不存在的用户/错密码统一 `AUTH_INVALID_CREDENTIALS`；banned 用户拒绝；`GET /me` 非法 token 401 独立实测通过 |
| 限流与客户端 IP | PASS（代码） | Redis-C 固定窗口：登录 IP 10/min、账号 5/min、注册 IP 10/min、consent verify 用户 10/min，429 + `Retry-After`；`get_client_ip` 仅当直连 peer 在 `TRUSTED_PROXY_IPS` 白名单才解析 XFF（PRD §14.1），不盲信 XFF；Redis 不可达 fail-open 并告警（已文档化） |
| IDOR 隔离 | PASS | 实时 E2E 验证：用户 B 读/删 A 的底档 404；B 播放 A 的肖像/录音媒体 404；未认证媒体 401；B 对 A 的授权 start/verify 404；B 用 A 底档建会话 404；B 列表不含 A 底档；A 自己的媒体 200/206/`?token=` 正常；`get_owned_media_asset` 支持 owner/admin，其余 404 |
| 权限闸 | PASS | 实时 E2E：未核验底档创建 `realtime_stream`/`turn_mp4` 均 403 `CONSENT_NOT_VERIFIED`；`cascade` 400 `MODEL_UNSUPPORTED_MODE`；已核验后用 `realtime_stream`/`turn_mp4` 创建 201；`pass_required` 403 `ENTITLEMENT_REQUIRED`；`maintenance/draft/internal` 403 `MODEL_NOT_AVAILABLE`（单测覆盖） |
| 授权核验闭环 | PASS（真实 ASR） | 实时 E2E：start 生成 4 位码 1000–9999（无前导零）、SAPI 朗读授权句 → backend → 18091 faster-whisper → verify 200 `match_score=0.9643`、`is_voice_consent_verified=true`、`voice_consent_at` 写入；挑战一次性（重放 400 `CONSENT_CHALLENGE_INVALID`）；再次 start 使旧 pending 失效；非法 challenge_id 400；验证通过后 `with_for_update` 防并发复用；ASR 503 不消耗挑战（单测） |
| 上传安全 | PASS | 实时 E2E/单测：魔术字节识别（JPG/PNG/WebP；WAV/MP3/OGG；参考录音拒绝 WebM，授权核验允许 WebM）；伪造 MIME/截断魔数 400 `FILE_INVALID_TYPE`；分块限长 413 `FILE_TOO_LARGE`；文件名随机 UUID + 相对 key（`persona_profiles/{user_id}/{profile_id}_portrait.ext`），无用户可控路径；`StorageService.resolve_key` `resolve()` + `is_relative_to(upload_dir)` 防路径穿越；存储目录由 `.env` `UPLOAD_DIR`（仓库外）配置；删除底档清理磁盘文件 |
| 异步铁律 | PASS | 无 `time.sleep`/同步 requests/同步 ORM；Argon2 用 `asyncio.to_thread`；文件读写/stat/seek/read/write/unlink 用 `asyncio.to_thread`；DB 为 SQLAlchemy 2.0 async + aiomysql；ASR 用 `httpx.AsyncClient`（`trust_env=False`、超时 30s）；`get_db` 异常自动 rollback，lifespan 关闭 resources 与 ASR client；媒体 `iter_range` finally 关闭句柄 |
| 错误信息与密钥 | PASS | 全局异常处理器记录 trace_id 并仅返回 `"internal server error"`；health 不返回 DSN/密码/主机；扫描无真实密钥入库；`JWT_SECRET_KEY` 空时显式报错；密码/refresh 哈希不入响应 |
| 响应式 CORS/中间件 | PASS | `trace_id` 截断 64 并回显 `X-Request-ID`；CORSMiddleware 按 `.env` origin 配置 |
| `2c0be53` 可移植性 | PASS | `config.py` 移除本地绝对默认值（默认相对 `data`，生产由 `.env` 注入仓库外绝对路径）；README 补充服务器部署说明；仅影响默认值，无行为回归 |

## 3. 非阻塞建议 / 跨团队提醒

1. **P2 上传校验顺序（`backend/app/api/v1/voice_consent.py:56-85`）**：`verify` 先限流并读取/校验上传音频，再在 `verify_voice_consent` 内校验底档归属；非所有者带非法音频会收到 400 `FILE_INVALID_TYPE` 而非 404。建议把 `get_owned_profile` 校验前置到读取文件之前（减少内存消耗与行为不一致）。
2. **P2 `/voice-consent/start` 无限流（`backend/app/api/v1/voice_consent.py:31-42`）**：仅 `verify` 有 10/min 限流；`start` 可被登录用户高频调用写入大量 challenge 行并使旧挑战失效。建议对 start 增加与 verify 同等的用户级限流。
3. **P2 授权句模板 ASR 稳定性**：实时测试中模板 3 `"本人已知悉并同意音色克隆授权，本次校验码为 XXXX。"` 经 SAPI→faster-whisper 回读 `similarity=0.7917 < 0.80` 被误拒（模板 1 为 `0.9643` 通过）。建议对 3 套模板各做一轮真实 ASR 往返校验，优化易被误识别的措辞或给前端明确的"重试重新生成授权句"引导（当前 422 后前端可重新 start）。
4. **P2 媒体 `?token=` 访问日志**：uvicorn 默认 access log 会记录完整查询串，`/media/{id}/play?token=<JWT>` 会把 access token 写入日志。建议在部署层关闭/脱敏 query 日志，或后续改用短时签名 URL（M4 范围）。
5. **P2 跨团队配置（captain）**：`.env.example` 尚未包含 `TRUSTED_PROXY_IPS`；生产经同机 nginx 反代时所有请求 peer=127.0.0.1，若不配置白名单（如 `127.0.0.1`）则全部客户端共用 127.0.0.1 的限流桶（PRD BUG-05）。请在部署 `.env` 与 `.env.example` 增加说明/占位。
6. **低：ORM 元数据与迁移细节漂移**：`ModelSeries.featured_version_id`（`entities.py:112`）未声明 `ForeignKey`，而迁移中有 `fk_model_series_featured_version_id`；M4 做 autogenerate 前需补齐，避免误生成删约束迁移。
7. **低：存储默认值**：`config.py` 默认 `UploadDir=Path("data/uploads")` 相对当前工作目录；若部署漏配 `.env` 会写入仓库内。建议启动时校验/记录实际绝对存储路径，或在 README 部署清单中标注必须配置 `UPLOAD_DIR`。

## 4. 结论与后续

- 修复 P1-1（并建议顺手处理 P2-1/P2-2）后提交小 commit，在 herdr 回报即可；我会复跑 `backend/tests` + `tests/e2e/`，通过后出具最终 `APPROVE`。
- `reviews/M1-01-back-review.md` 与 `tests/e2e/test_m1_api.py`、`conftest.py` 将随本次审查提交到 `reviews/` 与 `tests/e2e/`。
- 前端（M1-02）到位后另行复审并汇总 `reviews/M1-review.md`。
