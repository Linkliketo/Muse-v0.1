# M0 里程碑质量门禁审查报告（MUSE-M0-04）

- 结论：**APPROVE**（M0 门禁通过；可交 Muse-captain 做业务与集成验收）
- 审查人：Muse-PR
- 日期：2026-12-27
- 覆盖 commit：`5ccbb1b`（captain 基建）→ `dff1e83`/`b55c585`（model）→ `66c82b7`/`e77b465`/`57e0192`/`587a847`/`b9249df`（back 契约与后端）→ `b306bd6`（front）；另含 `c4249a` 系列根配置/docs 更新（captain）
- 分项报告：`reviews/M0-03-review.md`（model）、`reviews/M0-01-contract-preview.md`（契约预审 rev.1–rev.5）

## 1. 审查项逐项结论（对照 docs/tasks/M0-04-pr.md）

| # | 检查项 | 结论 | 证据摘要 |
| --- | --- | --- | --- |
| 1 | 目录越权：`git ls-files` 各角色仅提交自己目录 | PASS | 根目录配置/docs/infra 仅 captain（`5ccbb1b`、`424ca9a`、`96a49da` 等）；backend/contracts 仅 Muse-back（`66c82b7`、`e77b465`、`57e0192`、`587a847`、`b9249df`，契约首次起草与后续非破坏性变更均有 captain 批准+CHANGELOG）；gpu_workers 仅 Muse-model（`dff1e83`、`b55c585`）；frontend 仅 Muse-front（`b306bd6`）；`reviews/` 与 `tests/e2e/` 仅 Muse-PR。无 `git add .` 混入的他人文件。 |
| 2 | 无密钥/大文件入库 | PASS | 根 `.gitignore` 覆盖 `.env`/`.venv`/`node_modules`/权重/媒体/上传输出；`.env` 被忽略且未跟踪；`git ls-files` 无 `.env`、`.venv`、`node_modules`、`dist`、权重、截图 PNG；静态扫描密钥命中均为占位符/测试密码/Mock 演示账号（非真实凭据）；`backend/.venv` 与前端 `node_modules` 未入库。 |
| 3 | 契约三方一致性 | PASS | `contracts/openapi.yaml` v0.1.0（OpenAPI 3.1 校验通过）覆盖 §5.1 全部端点与字段；`interaction_mode=[voice_direct,cascade]`（`cascade` 仅预留、400 `MODEL_UNSUPPORTED_MODE`），`delivery_type=[realtime_stream,turn_mp4]`；无 CTEG/53 维 FLAME 字段（`render_mode=[video_mp4]`、`output_video_mode=[2d_video,null]`、`output_modalities=[text,audio,video]`）；`ws-protocol.md` 12 字节 Big-Endian 头 `>B3xQ`、`0x01/0x02/0x03`、16kHz pcm_s16le、640B/20ms、JPEG 512×512/25fps、`?token=`、close 4403、10 类 JSON 消息（含 `session.pong` 回显 `client_time_ms`）与 schema 一致；契约冻结记录 `docs/decisions/M0-01-contract-freeze.md`；前端 WS 封装 `frontend/src/lib/ws/protocol.ts` 帧头/字节序/类型/事件与契约一致（`getUint8(0)`、`getBigUint64(4,false)`、保留 3 字节 0）。后端契约字段实测与 `openapi.yaml` 一致（health envelope `{code,message,data,trace_id}`）。 |
| 4 | backend `GET /api/v1/health` 实测 200；依赖无 torch/CUDA | PASS | 独立 uvicorn 启动 `127.0.0.1:8000`：`GET /api/v1/health` → HTTP 200（依赖未起时 `status=degraded`，符合无泄露 DSN）；随后经根 `.env` + SSH 隧道实连 MySQL 5.7.44/Redis-Q/Redis-C 探针 `status=ok`。`backend/.venv` `pip list` 无 torch/CUDA/nvidia，`find_spec('torch')=None`；依赖为 FastAPI/SQLAlchemy async + aiomysql + redis.asyncio 等；`pytest -q` → **12 passed**（含 health、trace_id、错误信封、OpenAPI/WS schema、12 字节帧头向量、aiomysql connect_args 回归）。 |
| 5 | frontend `npm run build` 通过；无 emoji 图标滥用 | PASS | 独立运行 `npm run build`（`tsc --noEmit && vite build`）exit 0；`vitest run` 2 文件 10 passed；全 `src/` emoji 正则扫描 0 命中（图标使用 Lucide）；`vite.config.ts` 代理 `/api`→`127.0.0.1:8000`、`/ws`→`ws://127.0.0.1:8000`（`ws: true`），`src/` 内未出现 18090/18091。 |
| 6 | 数据库命名规范（Ch15.1）在 designs/migrations 中遵守 | N/A（M0 无迁移/表） | M0 仅有 Alembic 骨架（`backend/alembic/versions/.gitkeep`），无业务表；M1 审查将按 PRD Ch15.1 + MySQL 5.7 规则逐表核查。 |

## 2. Frontend 复审（MUSE-M0-02，commit `b306bd6`）

### 2.1 此前发现的 3 处契约不一致：均已修复

| 问题 | 修复验证 |
| --- | --- |
| 列表响应未解包 `data.items` | `frontend/src/lib/api/endpoints.ts:50-51,69-70,150-151` 已从 `/models`、`/persona-profiles`、`/admin/models` 的 `{items: [...]}` 解包，与 frozen contract 一致 |
| `ModelVersion` 用 `name_zh/name_en` 等契约外字段 | `frontend/src/lib/api/types.ts:89-119` 改为 `display_name_zh/display_name_en`、`description_zh/en`、`is_mock`、`interaction_mode`、`delivery_types`、`input_modalities`、`output_modalities`、`can_use_now`、`required_action` 等；移除 `name_zh/name_en/tier/is_featured` 与 `avatar_params/param_stream/3d_render`；`models.ts:24-27` 同步使用 `display_name_*` |
| `AuthResponse` 使用 `expires_in` 而非契约字段 | `types.ts:42-55` 改为 `TokenPair`（`access_token_expires_in_seconds`/`refresh_token_expires_in_seconds`/`token_type:'bearer'`）；`mock/api.ts:157-158` 同步 |

其他契约字段对齐核对通过：`PersonaProfile` 补 `user_id` 与必填 URL/`updated_at`；`VoiceConsentStartResponse` 补 `expires_at`；`VoiceConsentVerifyResponse` 补 `match_score`；`SessionResource` 补齐 `SessionCreated` 全字段；`TurnMp4Result` 补 `turn_id`；`User.nickname` 可为 null、`preferred_theme` 为 `light|dark`（`types.ts`）。

### 2.2 其他核对

- WS 协议：`protocol.ts` 的 12 字节头解析/编码（`DataView.getUint8(0)`、`getBigUint64(4, false)`、保留字节写 0）、`0x01/0x02/0x03`、`session.start`（`sample_rate: 16000`）、`session.interrupt`（`reason` 可选）、`session.ping/pong`、`reply.*`、`error` 与契约 v0.1.0 一致；`VoiceSocket.ts` 处理 `4403` 关闭码、心跳、重连不重提 REST 会话；收到 `reply.interrupted`/新 `reply.start` 清理播放队列的逻辑在 StudioPage M0 阶段已有基本处理（M3 全面验收音频/画面缓冲清理与 1 秒内停止）。
- 安全：token 仅存 `localStorage['sentiluna.auth.v1']`（M0 无后端真实登录；未写入 URL/日志）；Mock 演示账号密码为公开演示值（`demo@sentiluna.dev` / `admin@sentiluna.dev`），仅 Mock 层使用，不构成真实密钥；`frontend/.gitignore` 覆盖 `node_modules/`、`dist/`、`.env*`、`.git-lock`。
- 提交范围：`b306bd6` 59 文件全在 `frontend/`；`node_modules`、`dist`、截图 PNG（被根 .gitignore 的 `*.png` 忽略）均未入库；提交信息符合 `Muse-front: feat(frontend): ...`。

### 2.3 非阻塞观察（交 M1/M4 跟进，不影响 M0 APPROVE）

1. `frontend/src/lib/mock/data.ts`、`mock/api.ts` 中通行票（`/passes/preview|redeem`）、`/account/summary`、`/series/{slug}/subscribe` 等 Mock 端点与字段来自 PRD §8/§16，尚未进入冻结契约 v0.1.0，属 M4 范围；M1 起前端切真实 API 前需在 `contracts/openapi.yaml` 补齐并经 captain 批准，避免前后端各写一套字段。
2. Mock 层在 `localStorage` 中保存演示用户明文密码（`MockUserRecord.password`），仅限 `VITE_USE_MOCK=true` 的本地演示数据；切换真实后端时请确保该数据不进入真实登录流程。

## 3. 质量门禁汇总

| 交付方 | 交付物 | PR 结论 | 报告 |
| --- | --- | --- | --- |
| Muse-captain | 根配置、docs、infra、决策记录、MySQL 5.7 隧道配置 | 纳入 M0 基线 | 本报告 §1 |
| Muse-back | contracts v0.1.0 冻结 + backend 骨架 + health 200 | APPROVE | `reviews/M0-01-contract-preview.md` |
| Muse-model | gpu_workers 环境探测、下载/编译脚本、骨架 | APPROVE | `reviews/M0-03-review.md` |
| Muse-front | frontend 骨架、主题/i18n、Mock 页面、WS 封装 | APPROVE | 本报告 §2 |

## 4. 证据命令摘要

```text
backend/.venv/Scripts/python.exe -m pytest -q   -> 12 passed
uvicorn app.main:app --host 127.0.0.1 --port 8000; GET /api/v1/health -> HTTP 200
真实 .env 探针 build_health() -> status=ok, db=ok(597ms), redis queue/cache=ok(271ms)
backend/.venv pip list | grep -iE "torch|cuda|nvidia" -> 无
frontend: npm run build -> exit 0 (tsc --noEmit + vite build)
frontend: npx vitest run -> 2 files / 10 tests passed
git ls-files 检查 -> backend/.venv、frontend/node_modules、frontend/dist、*.png 截图均未入库
```

## 5. M0 遗留与 M1 关注点（交接 captain / 各角色）

1. **MySQL 5.7 应用层校验**：服务器实测 5.7.44，`CHECK` 不强制执行；M1 迁移必须由 Pydantic/服务层校验枚举、时长、跨字段约束，并保留显式 `ck_`/`uk_`/`fk_`/`idx_` 命名；禁止 JSONB/`gen_random_uuid`/`asyncpg` 残留；UUID 应用侧 `uuid4()`，时间统一 UTC。
2. **`contracts/internal-model-api.md`**：18091 内部模型服务契约（`/health/ready` 503/200、`POST /v1/sessions`、`WS /v1/sessions/{worker_session_id}/stream`、`POST /v1/verify-consent`）须由 Muse-back 起草、Muse-model 确认、captain 批准，M1/M2 联调前落盘。
3. **M1 安全测试重点（tests/e2e/）**：注册登录 → 角色底档上传 → 授权挑战 start/verify → 用户 A 拿 B 的底档/录音返回 404/403 → 未核验底档创建会话 403 `CONSENT_NOT_VERIFIED` → `cascade` 400 `MODEL_UNSUPPORTED_MODE` → 非 admin 访问 `/admin/models` 401/403 → 上传扩展名/MIME(magic bytes)/大小/路径穿越/随机文件名/存储目录仓库外。
4. **前端**：M1 切真实 API 时补齐 `VITE_USE_MOCK=false` 联调，通行票/账户端点需待契约补齐；`is_final`/`audio_duration_ms` 建议按 schema 必填校验（不影响 M0）。
