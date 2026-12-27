# Muse-PR 入职记录与 M0 审查检查清单

- 审查人：Muse-PR（代码审查与质量/安全守门员）
- 日期：2026-12-27
- 依据优先级：①《Muse-v0.1_模型覆盖说明与2x3090配置》＞②《Muse-v0.1_多Agent协作与接口契约规范》＞③《Sentiluna门户与Muse模型体验_PRD.md》v2.3（Ch14/Ch15/Ch19/Ch20/Ch21）＞④ 参考 PDF
- 当前仓库状态（入职时核实）：项目根目录尚未初始化 git（`git rev-parse --show-toplevel` 失败）；仅有 `article/` 与 `gpu_workers/reports/`，`contracts/`、`backend/`、`frontend/`、`reviews/`、`tests/e2e/` 尚未创建。

## 0. 不可协商的否决项（一票否决，captain 不得越过）

1. 提交真实 `.env`、密码、JWT 密钥、API Key、Worker 密钥、云厂商 AccessKey。
2. 把 GB 级模型权重、`.venv`、`node_modules`、上传/输出媒体目录提交进 git。
3. 越权读写他人独占目录文件（见第 1 节归属表）。
4. 严重安全漏洞：IDOR 越权访问他人角色底档/肖像/录音/会话/媒体、SQL 注入、未鉴权访问 `/api/v1/admin/*`、存储型 XSS、路径穿越读取服务器文件。
5. 把已作废的 CTEG / 53 维 FLAME 管线，或 PRD 旧模型选型当作 Muse-v0.1 首发实现（`interaction_mode = 'cascade'`、`engine_type` 扩展位只允许预留枚举，不得实现）。

## 1. 目录归属与 Git 纪律

| 目录/文件 | 独占所有者 | 变更要求 |
| --- | --- | --- |
| `article/` | 全员只读 | 任何修改打回；不得放密钥/权重 |
| `contracts/` | Muse-back 维护 | 任何改动须附 Muse-captain 在 herdr 的批准记录（消息/文档留痕），否则 REQUEST_CHANGES |
| `backend/`、`contracts/` | Muse-back | 仅 Muse-back 可写 |
| `frontend/` | Muse-front | 仅 Muse-front 可写 |
| `gpu_workers/` | Muse-model | 仅 Muse-model 可写 |
| `reviews/`、`tests/e2e/` | Muse-PR | 仅 Muse-PR 可写 |
| 根目录配置（`README.md`、`.gitignore`、`.env.example`、`OWNERS.md`、`docker-compose.yml`）、`docs/`、`infra/` | Muse-captain | 仅 Muse-captain 可改 |

M0 核查项：

- [ ] 是否已初始化 git 仓库并有明确基线分支；所有 Agent 共享同一物理目录时不得 `git checkout -b` / `git switch`。
- [ ] 核对 `git status` / `git diff --stat`：变更路径全部落在提交者本人独占目录；跨目录改动逐条打回。
- [ ] 检查是否有 `git add .` / `git add -A` / `git commit -a` 留下的半成品他人文件混入。
- [ ] 根目录 `.gitignore` 覆盖：`.env`、`*.env`（保留 `.env.example`）、`.venv/`、`venv/`、`node_modules/`、`__pycache__/`、模型权重（`*.gguf`、`*.safetensors`、`*.pth`、`*.ckpt`、`*.bin` 等）、`uploads/`、`outputs/`、数据目录。
- [ ] 检查 `.env.example` 仅有占位符，不含真实值。

## 2. 密钥与大文件静态扫描（reviews/static_check.py）

- [ ] 全仓库（排除 `article/` 中用户原始资料与 `.venv`/`node_modules`）grep：`sk-`、`api_key\s*=`、`password\s*=`、`PRIVATE KEY`、`JWT_SECRET\s*=`、`SECRET_KEY\s*=`、`Bearer ` 硬编码、数据库连接串明文密码。
- [ ] 检查已跟踪文件体积：单个文件 > 5MB 需说明（除 `article/` 原始参考 PDF）；模型权重/虚拟环境/媒体文件零入库。
- [ ] `gpu_workers/reports/` 与本清单等所有文本文件 UTF-8 无 BOM 以外的乱码风险。

## 3. M0 契约冻结一致性（三方必须逐字一致）

### 3.1 契约文件

- [ ] `contracts/openapi.yaml` 存在且可解析，覆盖：`/api/v1/health`、`/api/v1/models`、`/api/v1/auth/register|login|refresh`、`/api/v1/persona-profiles`（GET/POST）、`/api/v1/persona-profiles/{id}`（GET/DELETE）、`/voice-consent/start|verify`、`/api/v1/sessions`、`/api/v1/sessions/{id}/turn-mp4`、`/api/v1/admin/models`（GET）、`/api/v1/admin/models/{id}`（PATCH）。
- [ ] `contracts/` 内含 WS 消息协议定义（JSON Schema 或文档）：消息 `type` 枚举与字段、二进制帧格式、关闭码 `4403`。
- [ ] 契约中 `engine_type` / `interaction_mode` 枚举只预留 `cascade`，默认且 P0 唯一验收值为 `voice_direct`；不得出现 CTEG / `cteg_flame53` / 53 维 FLAME 作为首发必需项（旧 PRD 字段如 `adapter_type` 如保留须标注废弃/不实现）。
- [ ] 契约修改是否附 captain 批准记录。

### 3.2 WS 二进制帧（重点核对，任何一方偏移错位即打回）

- [ ] 固定 12 字节头 + 负载，Big-Endian：偏移 0 = `frame_type`（1 字节）；偏移 1..3 = 保留 `0x00`；偏移 4..11 = `uint64` `timestamp_ms`（相对会话开始）；偏移 12.. = 负载。
- [ ] `0x01` 客户端上行用户语音 PCM；`0x02` 服务端下行回复语音 PCM；`0x03` 服务端下行 JPEG 视频帧（512×512）。
- [ ] PCM 为 `pcm_s16le`、16kHz 单声道；每 20ms = 640 字节。
- [ ] 后端编码用 `struct.pack('>B3xQ', frame_type, timestamp_ms)`；前端解码用 `DataView.getUint8(0)` 与 `getBigUint64(4, false)`，偏移 12 取负载。
- [ ] 编码/解码单测或独立测试覆盖：`frame_type`、保留字节全 0、时间戳大端序、负载字节一致。

### 3.3 WS JSON 控制/事件消息

- [ ] C→S：`session.start`（`persona_profile_id` 可缺省、`sample_rate: 16000`）、`session.interrupt`（`reason` 可选 `"user_barge_in"`）、`session.ping`（`client_time_ms`）。
- [ ] S→C：`session.ready`（`session_id`）、`reply.start`（`reply_id`）、`reply.text_delta`（`reply_id`、`delta`、`is_final`，只读旁路字幕，不得作为主链路文本接力或外部 TTS 输入）、`reply.interrupted`（`reply_id`）、`reply.done`（`reply_id`、`audio_duration_ms`）、`error`（`code`、`message`）。
- [ ] 连接鉴权：URL 查询参数 `?token=<access_token>` + 过期校验；非会话所有者连接关闭码 `4403`。
- [ ] 前端收到 `reply.interrupted` 或新 `reply.start` 时清空未播音频 buffer 与待渲染帧队列。

### 3.4 端口与路径冻结

- [ ] 后端 REST 前缀 `/api/v1`，监听 `127.0.0.1:8000`；WS `/ws/v1/sessions/{session_id}`；健康检查 `GET /api/v1/health`。
- [ ] 前端仅连后端（Vite proxy `/api`、`/ws` → `127.0.0.1:8000`），**不得直连 18090/18091**（在 `frontend/` 内 grep 端口号验证）。
- [ ] 模型服务 ⑤ `127.0.0.1:18090`、④ 桥接 `127.0.0.1:18091` 带 `/health/ready`、`POST /v1/sessions`、`WS /v1/sessions/{worker_session_id}/stream`、`POST /v1/verify-consent`（或契约约定等价物）。
- [ ] 后端 `backend/` 独立 venv 未引入 torch / CUDA / torchaudio 等 GPU 依赖（检查 requirements/lock/pyproject）。
- [ ] 所有服务默认绑定 `127.0.0.1`，不硬编码绝对路径；路径使用 `pathlib.Path`。

## 4. 数据库命名与结构（PRD Ch15.1，M1 起持续核查，M0 契约里的 schema 草案先查）

- [ ] 表名全小写复数 `snake_case`；主键 `id`（UUID），外键 `<单数>_id`。
- [ ] 布尔列全部 `is_` 前缀；时间点 `_at`（TIMESTAMPTZ UTC），日期 `_date`，时长带 `_ms` / `_hours` / `_seconds`。
- [ ] 枚举 `VARCHAR(32)` + `CHECK`（禁止 PG 原生 ENUM），分类列 `*_type`，状态列 `status` / `*_status`。
- [ ] 约束/索引显式命名 `pk_` / `fk_` / `uk_` / `ck_` / `idx_`。
- [ ] 错误码使用业务域前缀：`AUTH_`、`PASS_`、`ENTITLEMENT_`、`MODEL_`、`QUEUE_`、`CONSENT_` 等，禁止 `CODE_`；`CONSENT_NOT_VERIFIED` 必须存在。
- [ ] 字符底档表（契约草案）包含 `portrait_file_key`、`ref_audio_file_key`、`is_voice_consent_verified`（默认 false）、`voice_consent_at`；会话表体现 `interaction_mode`（`voice_direct`/`cascade` 预留）、`delivery_type`（`realtime_stream`/`turn_mp4`）。
- [ ] 迁移用 Alembic，禁止启动时 `create_all` 代替迁移（开发期如允许须 captain 书面豁免）。

## 5. 后端代码质量（M0 先查骨架与 health 实现）

- [ ] `async def` 内无 `time.sleep`、同步 `requests`、同步 SQLAlchemy Session/ORM、同步文件大 IO。
- [ ] 文件读写显式 `encoding='utf-8'`。
- [ ] 异常/取消路径正确关闭文件句柄、httpx client、WS 连接、模型/会话资源。
- [ ] 配置来源为环境变量（`pydantic-settings` 等），无硬编码密钥/绝对路径。
- [ ] `/api/v1/health` 返回 200；`backend/` 可启动命令写入 README。

## 6. 前端骨架（M0 查构建）

- [ ] `npm run build` 与 TypeScript 类型检查（`tsc --noEmit`）通过。
- [ ] vite dev proxy 将 `/api`、`/ws` 代理到 `127.0.0.1:8000`，无直连 18090/18091。
- [ ] 未把敏感 token 写入不可控位置（localStorage 明文需按契约审慎评估，禁止写入日志/URL 泄露）。
- [ ] 移动端基础规范检查清单预埋（后续里程碑）：`100dvh` / `visualViewport` 兜底、安全区 `env(safe-area-inset-*)`、输入框字号 ≥ 16px、视频 `playsinline`、打断清理队列。

## 7. 模型 Worker（M0 查环境探测报告与目录规范）

- [ ] `gpu_workers/` 常驻进程设计（禁止每请求 subprocess 冷启动）；权重路径走配置；16kHz 重采样用正规抗混叠（torchaudio Resample / scipy resample_poly），禁止直接抽点。
- [ ] `/health/ready` warmup 完成前返回 503，完成后 200 并含 GPU 编号、显存占用、模型版本。
- [ ] 双卡拓扑说明符合 GPU0 ⑤ + GPU1 ④，独立进程 127.0.0.1 回环 TCP，无跨卡张量并行、无 UDS。
- [ ] 模型 env 与 backend env 隔离，权重存仓库外目录。

## 8. M0 独立测试与验收动作

1. 运行 `python reviews/static_check.py`（静态扫描），输出归档。
2. 若 `backend/` 存在：用其 venv 启动（或导入 app 经 TestClient）验证 `GET /api/v1/health` 返回 200；检查依赖清单无 torch。
3. 若 `frontend/` 存在：`npm install`（如需要）→ `npm run build` 通过；grep 端口 18090/18091。
4. 若 `contracts/` 存在：解析 `openapi.yaml`（YAML/语法校验），人工核对路径/字段与第 3 节清单；核对 `contracts/` 变更的 captain 批准记录。
5. 输出 `reviews/M0-review-<轮次>.md`，给出 `APPROVE` 或 `REQUEST_CHANGES`，通过 herdr 向提交者与 Muse-captain 发送 `[REVIEW] id=... result=... report=... summary=...`。

## 9. 后续里程碑 E2E 规划（tests/e2e/）

- M1：注册登录 → 创建角色底档（multipart 上传肖像+录音）→ 授权挑战 start/verify → 用户 A 访问用户 B 底档/录音返回 403/404 → 未核验授权创建会话返回 `CONSENT_NOT_VERIFIED`（403）→ 管理接口无 admin 返回 401/403 → `/models` 暴露 `voice_direct` 且无 CTEG 强制项。
- M2：`POST /sessions` → `POST /sessions/{id}/turn-mp4` 返回 `{reply_text, audio_url, video_mp4_url, duration_ms}`，媒体 URL 带鉴权/归属校验，AI 标识与非商用声明存在，`is_download_allowed` 默认 false。
- M3：WS 连接鉴权（无 token/错 token/他人会话 4403）→ `session.start` → `session.ready` → 二进制帧头 12 字节大端校验（`0x02` 16kHz pcm_s16le、`0x03` JPEG 512×512）→ `reply.start`/`reply.text_delta`（只读旁路）/`reply.done` → `session.interrupt` 后收到 `reply.interrupted` 且 1 秒内停止下发 → `session.ping`/`pong`。
- M4：通行票权限/兑换、管理员模型上下线、AI 水印、语言/主题、UAT 关键项（UAT-21 IDOR、UAT-32 命名约束等）。
