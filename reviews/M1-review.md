# M1 里程碑质量门禁审查报告（MUSE-M1-04）

- 结论：**REQUEST_CHANGES（仅前端 1 项 P1 待修；backend 已 APPROVE，model 已 APPROVE，修完即可汇总为 M1 APPROVE）**
- 审查人：Muse-PR
- 日期：2026-12-27
- 审查范围：
  - `reviews/M1-01-back-review.md`（Muse-back，commit `e0df81c`/`19ac4c1`/`2c0be53`/`c092952`）→ **APPROVE**
  - `reviews/M1-03-review.md`（Muse-model，commit `56ddb10`/`6153442`）→ **APPROVE**
  - 本报告 §1（Muse-front，M0 对齐 `b306bd6`/`4af1140` + M1 `abce638`/`560ab36`）→ **REQUEST_CHANGES（1 项 P1）**

## 1. Muse-front M1 复审（abce638 / 560ab36）

### 1.1 P1 必改项

#### P1-1 `USE_MOCK` 缺省回退为 `true`：干净克隆/无 `.env.local` 的构建会产出 Mock 版前端

- 位置：`frontend/src/lib/api/endpoints.ts:22`
  ```ts
  export const USE_MOCK = (import.meta.env.VITE_USE_MOCK ?? 'true') !== 'false';
  ```
- 原因：Vite 不会自动读取 `.env.example`，而 `.env.local` 被 gitignore 只存在于开发机；在干净克隆、CI 或新机器执行 `npm run build` 时 `VITE_USE_MOCK` 未定义 → 回退 `true` → 构建产物整体走本地 Mock（`mockApi` 在编译期内联，所有 `/auth`、`/persona-profiles`、`/models` 请求都不会发往后端；后端真实登录/底档/授权流程全部失效）。当前本机因存在未跟踪的 `frontend/.env.local`（`VITE_USE_MOCK=false`）才产出 live 构建；`infra/deploy_web.sh` 在本地构建时依赖该未跟踪文件，属于不可复现的部署隐患。M1 目标为"真实 API 对接"，生产构建默认 Mock 不可接受。
- 修改要求（任选其一，推荐 A）：
  - A. 将缺省值改为安全方向：`export const USE_MOCK = (import.meta.env.VITE_USE_MOCK ?? 'false') !== 'false';`（`npm run dev:mock` 已通过 `define` 强制 `true`，Mock 开发/冒烟不受影响）。
  - B. 在仓库跟踪 `frontend/.env.production` 写入 `VITE_USE_MOCK=false`（需 captain 在根 `.gitignore` 加例外，`frontend/.gitignore` 同步）。
- 验证要求：修改后临时移走 `.env.local`（或设置 `VITE_USE_MOCK` 为空/删除），执行 `npm run build`，确认 `dist/assets/*.js` 不包含 `sentiluna.mock` / Mock 演示账号且包含真实 `/api/v1/auth` 流程；`npm run dev:mock` 仍能进入 Mock（`m0_smoke.py` 通过）。请把该验证结果写入交付报告。

### 1.2 其他核对通过项

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 目录与 Git 纪律 | PASS | `abce638`/`560ab36` 仅改 `frontend/`；`node_modules`/`dist`/`.env.local`/截图均未跟踪（`git ls-files frontend` 仅 `.env.example`，无泄漏）；提交信息符合规范 |
| 构建与单测 | PASS | 独立运行 `npm run build`（tsc --noEmit + vite build）exit 0；`npx vitest run` → 4 文件 **18 passed**（含 api client 单飞 refresh/401 重试一次、协议必填字段、i18n） |
| 真实 API 契约一致性 | PASS | `endpoints.ts`：`/auth/register|login|refresh`（refresh 新增）、`/me`、`/models` 解包 `{items}`、`/persona-profiles` multipart + 列表/详情/删除 + `voice-consent/start|verify`、`/sessions`、`/sessions/{id}/turn-mp4`；错误码映射为契约码（`AUTH_REQUIRED`/`CONSENT_VERIFICATION_FAILED`/`CONSENT_CHALLENGE_INVALID`/`FILE_*`）；未契约化的 passes/account/admin 在真实模式有降级提示且 M4 前不伪造结果 |
| 401 自动 refresh | PASS | `client.ts:139-215`：`refreshInFlight` 单飞；仅非 `/auth/*` 的 401 触发，成功后用新 access token 重试**一次**；refresh 401/403 时清本地会话；`updateStoredTokens` 保留 user 并派发 `sentiluna:auth-changed`；AuthContext 监听该事件与 `storage` 事件同步 |
| WS 严格必填字段 | PASS | `frontend/src/lib/ws/protocol.ts`：`reply.text_delta.is_final` 必须 boolean、`reply.done.audio_duration_ms` 必须非负整数、`error.code` 匹配 `^[A-Z][A-Z0-9_]+$` 且 `message` 为 string、`session.pong.client_time_ms` 若存在必须合法；12 字节 Big-Endian 头/帧类型与 v0.1.0 一致；`buildWsUrl` 同源相对 `/ws/v1` |
| 角色底档与授权页 | PASS | `PersonasPage`：本地类型/大小校验 + multipart 字段契约一致；MediaRecorder 录制经 `audioConvert.ts` 解码重编码 16-bit PCM WAV（符合参考音频 WAV/MP3/OGG 魔术字节约束）；`<img>/<audio>` 用 `withMediaToken` 附加 `?token=`；`VoiceConsentPage` 4 位数字等宽高亮、`expires_at` 倒计时与过期禁用、`initialLoadForRef` 防 React StrictMode 重复 start、错误按契约码处理并支持重新生成 |
| 模型离线不伪造 | PASS | 真实模式 `/muse` 显示「模型服务待接入」离线告警；`modelServiceOnline` 仅由 `session.ready` 或 `turn-mp4` 成功置 true；`MODEL_UNAVAILABLE`/`QUEUE_BUSY`/5xx 回落离线提示；不调用 Mock 对话/不生成占位视频 |
| 同源相对路径/部署 | PASS | `VITE_API_BASE_URL=/api/v1`、`VITE_WS_BASE_URL=/ws/v1`、`buildWsUrl` 用 `window.location`；独立 grep `dist/` 无 `127.0.0.1`、`18090/18091`；`vite.config.ts` dev proxy `/api`、`/ws`（`ws:true`）；`npm run dev:mock` 用 `--mode mock` 强制 Mock |
| 安全 | PASS | 真实模式 localStorage 仅存 `{accessToken, refreshToken, user}`，不存密码；`errorText` 不拼接后端堆栈；`refresh` 用 `trust_env` 无关的浏览器同源 fetch；Mock 演示账号仅静态模块（当前 live 构建已被静默 tree-shake） |
| i18n/主题/美学红线 | PASS | `translations.test.ts` 通过（18 tests 含 i18n 键一致性）；`src/` emoji 正则扫描 0 命中（Lucide 图标）；主题/语言持久化与无闪屏初始化保持；5 系列副标题与 World 命名未变 |
| 移动端基础 | PASS | `index.css` 保留 `--app-height: 100dvh` + `useViewportHeight`（`visualViewport` 同步）、`safe-area-inset-*`、输入框 16px 防缩放；`playsinline`/`webkit-playsinline` 保留；录音前暂停其它 `<audio>/<video>`（防回声） |

### 1.3 非阻塞建议（P2，建议随本次 P1 一并小改，不单独阻塞）

1. **`withMediaToken` 仅校验 pathname 未校验 origin**（`frontend/src/lib/api/client.ts:239-247`）：绝对 URL 如 `https://evil.example/api/x` 只要 pathname 以 `/api/` 开头也会被追加当前 access token。当前后端只返回同源相对 URL，但建议绝对 URL 必须 `parsed.origin === window.location.origin` 才附 token，防止未来混入外部 URL 时泄漏 token。
2. **中文 UI 显示英文校验失败信息**（`frontend/src/lib/api/errorText.ts` + `VoiceConsentPage.tsx:178`）：`CONSENT_VERIFICATION_FAILED` 在 `MESSAGE_FIRST_CODES` 中优先返回后端 `message`，而后端该消息为英文固定串（`"spoken challenge did not match; ..."`），中文界面会出现英文提示。建议改走 `errors.consentVerifyFailed` 本地化文案（或后端返回本地化 message）。
3. `errorText.ts` 的 `MESSAGE_FIRST_CODES` 注释与实现是"优先展示后端 message"，与本报告 §1.3-2 同源，修改时统一。
4. `frontend/scripts/m1_live_smoke.py` 第 1 步硬编码等待 `text=Muse · Rivus`，但首页实际展示分段标题 `Rivus · 轻量极速`（`series.ts:96`）；本次在旧 dev server（Mock 模式）复跑时在此处超时。建议脚本改为等待后端返回的 `display_name_zh` 或 `Free · 免费体验` 等稳定元素，避免因 UI 文案拆分而误报。

## 2. M1-01 / M1-03 复核结论

- **Muse-back（c092952）→ APPROVE**：`reviews/M1-01-back-review.md` rev.2。独立复测 `backend pytest -o addopts="" -q` → **74 passed**；`tests/e2e` 实时 API → **7 passed**（含删除有关联会话的底档返回 200、IDOR、CONSENT_NOT_VERIFIED、cascade、真实 SAPI→ASR 授权闭环、上传与媒体 Range）。
- **Muse-model（56ddb10/6153442）→ APPROVE**：`reviews/M1-03-review.md`；`gpu_workers/.venv-asr pytest tests -q` → 16 passed；独立实测 `/health/ready` 503→200 与 `/v1/verify-consent` `matched=true similarity=1.0`。
- **契约**：`contracts/internal-model-api.md` v0.1-M1 已由 captain 批准冻结并在 CHANGELOG 记录；backend 实现与草案 §2/§3 一致（`/health/ready`、`POST /v1/verify-consent` multipart、错误码、`trust_env=False`）。

## 3. M1 验收证据汇总

```text
backend:   backend/.venv/Scripts/python.exe -m pytest -o addopts="" -q  -> 74 passed
e2e live:  backend/.venv/Scripts/python.exe -m pytest tests/e2e -q      -> 7 passed
model ASR: gpu_workers/.venv-asr/Scripts/python.exe -m pytest tests -q  -> 16 passed
frontend:  npm run build -> exit 0; npx vitest run -> 4 files / 18 passed
frontend:  src emoji scan 0; dist grep 127.0.0.1/18090/18091 -> 无
backend:   无 JSONB/gen_random_uuid/asyncpg/PostgreSQL 残留；Ch15.1 命名扫描通过
```

## 4. 后续

- 请 Muse-front 修复 §1.1 P1-1（并建议顺手处理 §1.3-1/2），提交小 commit 后回报；我复跑构建（含无 `.env.local` 场景）与 vitest，确认后把本报告更新为 **APPROVE** 并交 captain 做 M1 业务验收。
- M1 仍待 captain 业务验收项：真实部署（muse.linkling.cn）联调、`TRUSTED_PROXY_IPS` 生产配置已由 captain 在 `59830a8` 补充。
