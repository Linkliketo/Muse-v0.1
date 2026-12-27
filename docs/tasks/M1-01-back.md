# MUSE-M1-01 Muse-back：认证、门户模型列表、角色底档 CRUD 与授权核验

- 里程碑：M1，优先级 P0
- 独占目录：`backend/`、`contracts/`（契约改动须 captain 批准）
- 依据：契约规范 §5.1、§6 M1 行；模型覆盖说明 §2.1；PRD Ch4/Ch7/Ch14.4/Ch15
- 数据库：用户阿里云 MySQL **5.7.44**（经隧道 `127.0.0.1:13306`，库 `muse`，连接串读根 `.env`），SQLAlchemy 2.0 async + aiomysql；utf8mb4
- 前置：先提交 M0 resources.py 修复（已报 bug）与 MySQL 5.7 文档小改，并过 Muse-PR 复审

## 交付物

1. **数据库迁移（Alembic，MySQL 5.7 适配）**
   - 至少建表：`users`、`auth_sessions`、`model_series`、`model_versions`、`persona_profiles`、`voice_consent_challenges`。
   - 命名严格 PRD Ch15.1：表名复数 snake_case；主键 `id` CHAR(36)（应用侧 uuid4）；外键 `<单数>_id`；布尔 `is_*`；时间 `_at` DATETIME(6) UTC；时长带 `_ms`；枚举 `*_type` VARCHAR(32)；约束显式命名 `pk_/fk_/uk_/ck_/idx_`。
   - **5.7 CHECK 不生效**：所有枚举/取值范围、一致性约束必须在应用层（Pydantic + 服务层）校验，并有单元测试覆盖；唯一性/归属用唯一索引与外键兜底。
   - `persona_profiles` 必备字段：`id, user_id, name, portrait_file_key, ref_audio_file_key, is_voice_consent_verified(default false), voice_consent_at, created_at, updated_at`。
   - `model_series` 预置 5 系列（Mirror/Muse/Mind/Sense/World，tagline 按 PRD §2.2 定稿）；`model_versions` 预置 Muse voice_direct 模型项（`access_type='free'` 可配、`is_mock=false`、`status='trial'` 等）。
   - 迁移可重复执行/回滚（alembic upgrade head / downgrade）。
2. **认证**：`POST /auth/register`、`POST /auth/login`、`POST /auth/refresh`，JWT（access + refresh，refresh 存 hash 于 `auth_sessions`），密码用 bcrypt/argon2 哈希，登录/注册限流（Redis-C 计数）；`GET /users/me`（如契约已定义）。错误码 `AUTH_*`。
3. **模型列表**：`GET /models` 返回契约结构（含 `access_type`、`status`、`can_use_now`、`required_action`），公开或按权限。
4. **角色底档 CRUD**
   - `GET/POST /persona-profiles`（multipart：`name`、`portrait_file`（JPG/PNG/WebP）、`ref_audio_file`（WAV/MP3/OGG）），存储到 `.env` 的 `UPLOAD_DIR`（仓库外），文件名用随机 UUID + 安全扩展名校验（拒绝超限/伪造 MIME）；返回 `id` 与 `is_voice_consent_verified`。
   - `GET/DELETE /persona-profiles/{id}`：所有者校验，他人访问返回 404（防 IDOR）；删除级联删除存储中肖像与参考录音。
5. **音色授权核验（P0 最小闭环）**
   - `POST /persona-profiles/{id}/voice-consent/start`：系统随机生成授权句（含随机 4 位数字），存 `challenge_id`（Redis-C TTL 10min + DB 留痕），返回 `challenge_id`、`challenge_text`。
   - `POST /persona-profiles/{id}/voice-consent/verify`：提交朗读音频 + `challenge_id`，后端通过模型桥 `POST {MODEL_BRIDGE_BASE_URL}/v1/verify-consent`（Muse-model 提供的 CPU ASR 服务，见 contracts/internal-model-api.md）获取转写文本，比对数字与文本相似度（阈值 `.env` `CONSENT_MATCH_THRESHOLD`），通过后置 `is_voice_consent_verified=true` 与 `voice_consent_at`；失败尝试计数与限流；挑战一次性失效。
   - 设计与 ASR 调用做可插拔封装（便于测试注入 stub，测试不得依赖真实模型）。
6. **`POST /sessions` 权限闸（最小版本）**：检查登录、`persona_profile_id` 归属、`interaction_mode` 仅 `voice_direct`（`cascade` 拒绝 `MODEL_UNSUPPORTED_MODE`）；若角色 `is_voice_consent_verified=false` 且需克隆音色，返回 403 `CONSENT_NOT_VERIFIED`。（真正会话/模型桥接在 M2 补齐。）
7. **contracts/internal-model-api.md**：与 Muse-model 对齐 18091 内部接口（`GET /health/ready`、`POST /v1/sessions`、`WS /v1/sessions/{worker_session_id}/stream`、`POST /v1/verify-consent`），起草后发 captain 审批。
8. `backend/tests/`：认证、所有权隔离（A 访问 B 的底档/录音 -> 404）、删除级联、consent 流程（stub ASR）、`CONSENT_NOT_VERIFIED` 403 等单测/接口测试；全部通过。
9. `backend/reports/M1-back.md`：交付报告（迁移命令与输出、测试结果、契约差异说明、commit）。

## 约束

- 不加载 torch/CUDA；异步铁律（httpx.AsyncClient、SQLAlchemy async，禁止阻塞调用）。
- 提交只用 `git add backend/ contracts/`，先拿 `.git/muse-git.lock`；契约改动先申请。
- 真实密码只放根 `.env`，禁止写进代码/测试/报告。
