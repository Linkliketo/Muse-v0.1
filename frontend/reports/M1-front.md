# MUSE-M1-02 交付报告：门户、登录注册/刷新、角色底档与授权核验（接真实 API）

- 任务：`MUSE-M1-02`（from Muse-captain，priority P0，里程碑 M1；随后按 web-first 优先级切换真实后端联调）
- 负责角色：Muse-front
- 修改范围：仅 `frontend/`（未触碰 `backend/`、`gpu_workers/`、`contracts/`、`article/`、根配置）
- 代码提交：`abce638`（M1 首版）、`560ab36`（报告）；PR 复审整改见 §7（后续提交）
- 契约基线：`contracts/openapi.yaml` / `ws-protocol.md` / `ws-messages.schema.json` v0.1.0（commit `57e0192`）
- 真实后端：`127.0.0.1:8000`（Muse-back M1，captain 确认 commit `e0df81c` + `19ac4c1`）+ 授权 ASR `127.0.0.1:18091`（Muse-model M1-03）
- 状态：M1 完成，Mock 回归与真实后端联调均通过

## 1. 交付物

| 交付物 | 路径 | 说明 |
| --- | --- | --- |
| 前端代码 | `frontend/` | M1 功能与真实 API 对接，commit `abce638` |
| 环境配置 | `frontend/.env.example` | 默认 `VITE_USE_MOCK=false`、`VITE_API_BASE_URL=/api/v1`、`VITE_WS_BASE_URL=/ws/v1` |
| 本地联调配置 | `frontend/.env.local`（不入库） | `VITE_USE_MOCK=false`，指向本机 Vite proxy -> `127.0.0.1:8000` |
| Mock 冒烟脚本 | `frontend/scripts/m0_smoke.py` | M1 扩展：未授权阻挡、授权句高亮/倒计时、注册、`/redeem?pass=` 登录回跳 |
| 真实联调脚本 | `frontend/scripts/m1_live_smoke.py` | 真实后端 8000 + 前端 5173 + 18091 ASR 的 Playwright 联调 |
| 单元测试 | `src/lib/api/client.test.ts`、`src/lib/api/errorText.test.ts`、`src/lib/i18n/translations.test.ts` 等 | 21 条测试 |
| 交付报告 | `frontend/reports/M1-front.md` | 本文件 |
| 截图 | `frontend/reports/screenshots/m1-live-*.jpg`、`01..18-*.jpg` | 本地生成（根 `.gitignore` 忽略 `*.jpg`，不入库，可由脚本复现） |

## 2. M1 功能与实现要点

### 2.1 门户首页 / 系列页

- 真实 `GET /api/v1/models` 的 `{ data: { items: ModelSummary[] } }` 经 `api.models.list()` 解包；5 系列 Tab 固定为 Mirror / Muse / Mind / Sense / World（World 不改名），定稿双语副标题与光球渐变严格按 PRD §2.2。
- 新增 `components/ModelAction.tsx`：按冻结契约字段 `can_use_now` / `required_action` 渲染主按钮（`none` → 立即体验；`login` → 登录后体验；`redeem_pass` → 输入通行票；`maintenance` → 维护中；`coming_soon` → 即将推出）。
- Mood Orb 分层径向渐变 + 噪点颗粒 + 呼吸/视差/800ms 系列色过渡；移动端横滑胶囊 Tab + 单张全宽卡片；文字全部走 i18n。

### 2.2 登录 / 注册 / 401 自动 refresh

- `/login`、`/register` 对接真实 `/api/v1/auth/register|login`；`AuthResponse`/`User` 字段按契约对齐（`nickname` 可空回退邮箱前缀、`status`、`preferred_theme`、`created_at`）。
- `lib/api/client.ts`：统一 envelope 解包与错误 `ApiError(status, code, message, traceId)`；非 `/auth/*` 请求遇 401 时调用 `POST /auth/refresh` **单飞**刷新并仅重试原请求一次；刷新成功更新 `access_token`/`refresh_token` 并通过 `sentiluna:auth-changed` 事件同步 `AuthContext`；refresh 返回 401/403 时清空本地会话。401 重试最多一次（单测覆盖）。`withMediaToken()` 仅对同源 `/api/` 媒体 URL 附加 token，绝对 URL 目标源不同则原样返回，防止 token 泄漏到第三方源（单测覆盖）。
- `USE_MOCK` 默认值改为 `false`（仅 `VITE_USE_MOCK=true` 或 `vite --mode mock` 才启用 Mock）；无 `.env.local` 的干净克隆构建即为真实 API 包（见 §7）。
- `AuthContext` 启动时调用 `GET /me` 校验恢复的会话（401 同样走自动刷新），登录/注册后写本地会话；跨标签通过 `storage` 事件同步。
- `errorText()` 将 `AUTH_*` / `CONSENT_*` / `MODEL_*` / `PASS_*` / `QUEUE_*` / `FILE_*` 等契约错误码映射为 zh-CN / en-US 文案；登录/注册保留 `redirect` 与 `?pass=` 参数接力，`safeRedirect` 拒绝 `//` 与认证页自身。

### 2.3 角色底档管理 `/muse/personas`

- 真实 multipart `POST /api/v1/persona-profiles`（`name`、`portrait_file`、`ref_audio_file`）、列表/删除；返回 `PersonaProfile` 字段完整对齐。
- 前端校验：肖像 JPG/PNG/WebP 且 ≤10MB；上传音频仅 WAV/MP3/OGG 且 ≤15MB；类型/超限错误本地化提示；服务端 `VALIDATION_ERROR` / `FILE_*` 映射。
- 现场录制参考音频：点击录音前暂停其他播放，`getUserMedia({ echoCancellation, noiseSuppression, autoGainControl })`；通过 `lib/media/audioConvert.ts` + `useAudioDuration` 解码并转成 16-bit PCM WAV 再上传（满足服务端参考音频 WAV/MP3/OGG 魔术字节校验），同时显示波形、试听与 3～15 秒时长提示（超出范围黄色提醒）。
- 卡片展示肖像缩略图（`/api/v1/media/.../play` 自动经 `withMediaToken()` 附加 `?token=`）、参考音频播放器、`is_voice_consent_verified` 徽标（已授权音色克隆 / 未授权）、去授权/重新授权/进入工作台/删除二次确认（说明级联删除存储文件）。
- 未核验角色：进入 Studio 后显示「该角色底稿尚未完成音色授权」告警与去授权 CTA，连接实时流、麦克风、按轮生成按钮均禁用并说明原因；同时仍保留后端 403 `CONSENT_NOT_VERIFIED` 的捕获与引导。

### 2.4 音色授权核验 `/muse/personas/:id/consent`

- 调真实 `POST .../voice-consent/start`，展示授权句；其中 4 位随机数字用 `JetBrains Mono` 等宽加粗高亮胶囊（`ChallengeSentence` 组件），并显示 `expires_at` 倒计时（`授权句有效期剩余 m:ss`）；过期显示明确 Alert 并禁用录音/提交，提示重新生成。
- 现场录音回显约束（同 2.3），提交前在浏览器内转 WAV；调真实 `POST .../voice-consent/verify`（`challenge_id` + `audio_file`）。
- 成功页显示「已授权音色克隆」、授权时间与「进入 Muse 工作台」；失败按契约错误码展示清晰原因（`CONSENT_VERIFICATION_FAILED` 仅当后端 message 语言与当前界面语言一致时展示该原因，否则使用本地化 `errors.consentVerifyFailed`；`CONSENT_CHALLENGE_INVALID` 标记挑战失效并给重新生成入口）；支持重新录制/重试。
- 修复 React StrictMode 下首次挂载重复调用 `consent/start` 造成并发挑战（联调发现第二次并发请求导致后端 500）：以 `initialLoadForRef` 保证同一 `persona id` 只发起一次初始挑战，手动「重新生成」仍可重复调用。

### 2.5 Muse 工作台模型离线 / 不伪造结果

- 真实模式下 Studio 默认显示显著告警：**「模型服务待接入」** + **「高算力服务暂未上线，实时音画与按轮视频暂不可用；登录、角色底档、授权朗读与通行票功能不受影响。模型接入后可在此重试，不会伪造生成结果。」**（`studio.modelOfflineTitle/Desc`，中英双语）。
- 真实模式下不调用 Mock 对话脚本，不生成任何 Mock 回复/占位视频；仅在 WS `session.ready` 或 `turn-mp4` 成功后才把 `modelServiceOnline` 置为 true；`MODEL_UNAVAILABLE` / `QUEUE_BUSY` / 5xx / WS 失败回落为离线提示。
- 实时流文本事件封装仍保留（`session.ready`、`reply.start/text_delta/interrupted/done`、`error`、`session.pong`），二进制 PCM/JPEG 播放队列按计划在 M3 接通；M1 真实联调不伪造结果。
- Mock 模式（`npm run dev:mock`）保留可交互的演示对话/打断/字幕/按轮 MP4 占位，明确标注 Mock。

### 2.6 同源相对路径与部署兼容

- `VITE_API_BASE_URL` 默认 `/api/v1`，`VITE_WS_BASE_URL` 默认 `/ws/v1`；`buildWsUrl` 基于 `window.location` 拼接同源 WS 地址；`vite.config.ts` 仅本地 dev 代理 `/api`、`/ws` 到 `127.0.0.1:8000`。
- `npm run build` 产物检查：无 `127.0.0.1`、`18090`、`18091` 硬编码；唯一 `http://localhost` 字符串来自 React Router 内部 URL fallback（非项目 API 地址）。
- 新增 `public/favicon.svg` 并在 `index.html` 引用，消除默认 favicon 404。
- `npm run dev:mock` 使用 `vite --mode mock`，在 `vite.config.ts` 中对该模式 `define` 强制 `VITE_USE_MOCK=true`，不受 `.env.local` 影响。

### 2.7 契约对齐（M1 增补）

- 响应 `{data:{items}}` 解包：`/models`、`/persona-profiles`、`/admin/models`。
- `POST /auth/refresh` 已接入并补 `api.auth.refresh` + Mock 实现。
- 错误码：`AUTH_REQUIRED` 替代旧 `AUTH_UNAUTHORIZED`；`CONSENT_VERIFICATION_FAILED` / `CONSENT_CHALLENGE_INVALID` 替代非契约的 `CONSENT_TOO_SHORT` 等 Mock 错误码（Mock 返回契约码 + 本地化 message）。
- WS 消息严格必填校验（M0 已落，M1 复验）：`reply.text_delta.is_final`、`reply.done.audio_duration_ms`、`error.message`、`session.pong.client_time_ms` 类型/范围均按 `ws-messages.schema.json`。
- 待 M4 契约扩展（真实后端尚未实现，前端有明确降级提示）：`/passes/preview`、`/passes/redeem`、`/account/summary`、`/series/{slug}/subscribe`、`/admin/models*`；`/sessions/{id}/turn-mp4` 与 `/ws/v1/sessions/{id}` 属 M2/M3。

## 3. 真实后端联调证据（backend 8000 + frontend 5173）

环境：`.env.local` = `VITE_USE_MOCK=false`；`npm run dev`（端口 5173，Vite proxy -> 8000）；后端由 Muse-back 启动；SSH 隧道 13306/16380/16381 已恢复；18091 consent-asr ready。

前置健康检查：

```text
GET http://127.0.0.1:8000/api/v1/health
{"code":"OK","message":"","data":{"status":"ok","version":"0.1.0","db":{"status":"ok","latency_ms":149.85},"redis":{"status":"ok","latency_ms":69.02,"queue":{"status":"ok","latency_ms":33.07},"cache":{"status":"ok","latency_ms":68.94}}},"trace_id":"..."}
```

联调命令：

```bash
cd frontend
python "C:/Users/lings/.pi/agent/skills/webapp-testing/scripts/with_server.py" \
  --server "npm run dev" --port 5173 -- python scripts/m1_live_smoke.py
```

实际输出摘要（最近一次完整通过，`M1 LIVE SMOKE PASSED`）：

```text
backend health: "ok"
consent ASR 18091 ready: True
[1] Live portal / models
  screenshot: m1-live-01-home.jpg
[2] Register live user -> /muse (offline model notice)
  POST /auth/register -> 201
  screenshot: m1-live-02-studio-offline.jpg
[3] Persona create live multipart + media token
  POST /persona-profiles -> 201
  screenshot: m1-live-03-persona-created.jpg
[4] 401 -> /auth/refresh retry on /me
  POST /auth/refresh -> 200
  token refresh OK (access+refresh rotated)
[5] Consent start/verify live
  screenshot: m1-live-04-consent-challenge.jpg
  TTS challenge wav: C:\Users\lings\AppData\Local\Temp\muse_tts_...wav
  POST /voice-consent/verify -> 200
  screenshot: m1-live-05-consent-success.jpg
  consent verification PASSED live
[6] Login live user
  POST /auth/login -> 200
  screenshot: m1-live-06-login-personas.jpg
M1 LIVE SMOKE PASSED
```

逐项证据说明：

| 环节 | 真实请求/断言 | 结果 |
| --- | --- | --- |
| 门户 `/` | `GET /api/v1/models` 返回 Muse · Rivus（trial/free），页面出现 `Free · 免费体验`、5 系列 Tab（含 World）、无 console error | 通过 |
| 注册 | UI 填入新邮箱/密码，`POST /api/v1/auth/register` → HTTP 201，自动登录并回跳 `/muse` | 通过 |
| 模型离线提示 | 真实模式 `/muse` 显示「模型服务待接入」「高算力服务暂未上线」；页面无「我在听」等伪造回复 | 通过 |
| 角色底档创建 | UI 上传 PNG 肖像 + WAV 参考音频，`POST /api/v1/persona-profiles` → HTTP 201；卡片显示「联调角色 / 未授权」 | 通过 |
| 媒体鉴权 | 卡片 `<audio>` 的 `src` 为 `/api/v1/media/.../play?...&token=...`；肖像 `<img>` 加载成功（`complete && naturalWidth > 0`） | 通过 |
| 401 自动 refresh | 手动把本地 `accessToken` 改为 `invalid.access.token` 后刷新 `/muse/personas`：`GET /me` 401 → `POST /auth/refresh` HTTP 200 → 重试成功，停留在受保护页；`accessToken` 变为新 JWT，`refreshToken` 已轮换 | 通过 |
| 授权挑战 | `POST /api/v1/persona-profiles/{id}/voice-consent/start` → 200；页面授权句含 4 位数字并以等宽胶囊高亮，显示有效期倒计时 | 通过 |
| 授权核验 | 读取页面授权句 → Windows SAPI (Microsoft Huihui, zh-CN) 合成带逐位数字朗读的 WAV → 在页面内以合成 `MediaStream` 注入 `getUserMedia` → 录音并转 WAV → `POST .../voice-consent/verify` → HTTP 200 → 页面出现「已授权音色克隆」 | 通过（真实 ASR） |
| 登录 | 全新浏览器上下文 `POST /api/v1/auth/login` → HTTP 200 → 回跳 `/muse/personas` 并看到已创建的「联调角色」 | 通过 |

Console 观察：真实联调中仅出现 4 条由「故意破坏 access token 探针」产生的 401 资源日志（已被 refresh 重试处理），无 404/500/pageerror；修复 Studio 在真实模式不再请求未契约化的 `/account/summary`，并添加 favicon 后 404 消失。

截图（本地 `frontend/reports/screenshots/`，未入库）：

- `m1-live-01-home.jpg`：真实 `/models` 门户
- `m1-live-02-studio-offline.jpg`：工作台「模型服务待接入 / 高算力服务暂未上线」
- `m1-live-03-persona-created.jpg`：真实创建的角色底档（未授权 + 肖像/音频预览）
- `m1-live-04-consent-challenge.jpg`：随机授权句（4 位数字等宽高亮 + 有效期倒计时）
- `m1-live-05-consent-success.jpg`：真实 ASR 校验通过「已授权音色克隆」
- `m1-live-06-login-personas.jpg`：重新登录后看到已创建底档

## 4. Mock 回归、构建与单元测试

### 4.1 `npm run build`

```text
> sentiluna-muse-frontend@0.1.0 build
> tsc --noEmit && vite build

vite v8.4.6 building client environment for production...
✓ 2294 modules transformed.
dist/index.html                   1.83 kB │ gzip:   0.91 kB
dist/assets/index-CUA7ZAHL.css   56.11 kB │ gzip:  11.62 kB
dist/assets/index-D7aPmygg.js   553.23 kB │ gzip: 161.36 kB
✓ built in 974ms
```

提示：主 bundle >500 kB 的 Vite 体积告警（非错误）；`tsc --noEmit` 零报错。

### 4.2 `npm test`（Vitest）

```text
 Test Files  5 passed (5)
      Tests  21 passed (21)
```

- `client.test.ts`（6 条）：401 → refresh 单飞 → 原请求重试一次并更新 token；refresh 401 清空会话；刷新后仍 401 只重试一次；`auth:false` 不触发刷新；envelope 解包与错误 code/message/trace_id；`withMediaToken` 同源校验（相对 URL/同源绝对 URL 加 token，跨源绝对 URL 不加）。
- `errorText.test.ts`（新增 2 条）：契约错误码本地化映射；`CONSENT_VERIFICATION_FAILED` 仅在与界面语言一致时采用服务端 message，否则回退本地化文案（中文界面不泄漏英文服务端消息）。
- `translations.test.ts`（新增 3 条）：zh-CN/en-US key 集合一致、插值占位符一致、无意外空文案。
- `protocol.test.ts`（6 条）：12 字节大端帧编解码 + 10 类消息严格必填校验（`reply.text_delta.is_final`、`reply.done.audio_duration_ms` 等）。
- `pcm.test.ts`（4 条）：pcm_s16le 序列化/往返、48k→16k 重采样。

### 4.3 Mock 冒烟（`npm run dev:mock` + `scripts/m0_smoke.py`）

```text
M0 SMOKE PASSED
```

覆盖（M1 新增项已并入）：5 系列定稿文案/EN/深色、受保护路由跳转登录、未授权角色禁用音色克隆并显示原因与授权 CTA、Mock 对话与打断、按轮 MP4 生成/取消、角色底档新建、授权句 4 位数字等宽高亮与有效期倒计时、授权通过、通行票已用错误/成功激活、个人中心、设置、管理员权限门控与 access_type/状态修改、移动端 390×844（无横向溢出、舞台高度 ≈27% 视口、输入字号 16px、麦克风热区 ≥44px）、注册流程与 `/redeem?pass=` 登录回跳预填、不自动激活。

## 5. 已知限制 / 发现与建议

1. **并发 consent/start**：真实联调中发现 React StrictMode 下首次挂载重复调用 `voice-consent/start` 时，后端对同一底档的第二个并发请求返回 500 `internal server error`。前端已用 ref 守卫保证初始只发一次；建议 Muse-back 后续对同底档并发 start 做幂等/唯一约束（非阻塞，当前 UI 流程已稳定通过）。
2. **待 M4 契约扩展**：`/passes/preview`、`/passes/redeem`、`/account/summary`、`/series/{slug}/subscribe`、`/admin/models*` 尚无真实后端；真实模式下 `/account`、`/redeem` 显示「接口尚未纳入当前后端契约，请等待 M4 契约扩展」提示，Mock 模式仍可完整演示。
3. **M2/M3**：真实 `/sessions/{id}/turn-mp4`、`/ws/v1/sessions/{id}` 未实现；工作台显示模型服务待接入，不产生伪造结果。M3 将接 PCM 上行采集、Web Audio 主时钟播放与 JPEG Canvas 渲染。
4. **构建产物 `localhost`**：仅 React Router 内部 fallback 字符串；项目 API/WS 均使用同源相对路径（`/api/v1`、`/ws/v1`）。
5. **截图**：根 `.gitignore` 忽略 `*.jpg`，截图仅保留在工作区供审查，可由两个冒烟脚本复现。

## 6. 结论

M1 交付物齐备：登录/注册/401 自动刷新、门户真实模型列表、角色底档 CRUD、授权挑战与真实 ASR 核验均已通过真实后端（8000）+ 前端（5173）联调；模型服务未接入时工作台明确提示且不伪造结果。请 Muse-PR 审查，待 `APPROVE` 后报 Muse-captain 验收。


## 7. PR 复审整改（`REQUEST_CHANGES` → 已修复）

Muse-PR 复审结论：`REQUEST_CHANGES`，唯一 P1 为 `frontend/src/lib/api/endpoints.ts` 的 `USE_MOCK` 缺省值 `?? 'true'` 会让干净克隆（无 `.env.local`）的 `npm run build` 产出 Mock 生产包；其余 build/vitest/契约字段/401 单飞 refresh/WS 严格必填/授权倒计时/离线不伪造/同源部署均 PASS。整改如下：

| 项 | 修复 | 验证 |
| --- | --- | --- |
| **P1 `USE_MOCK` 缺省** | `endpoints.ts` 改为 `(import.meta.env.VITE_USE_MOCK ?? 'false') === 'true'`；仅显式 `true` 或 `vite --mode mock`（`vite.config.ts` 在该模式下 `define` 强制 `true`）启用 Mock | 临时移走 `.env.local` 后 `npm run build` 通过；`grep` 产物：无 `demo@sentiluna.dev` / `SL-MUSE-7K9P` / `sentiluna.mock.v2` / `mock://muse-stage` / `MuseDemo123`；产物含 `/api/v1`；无 `127.0.0.1` / `18090` / `18091` |
| 建议：`withMediaToken` 绝对 URL 同源校验 | 绝对 `http(s)` URL 若 `parsed.origin !== window.location.origin` 直接原样返回，不附加 token | 新增单测断言跨源绝对 URL 不加 token、同源相对/绝对 URL 正常加 token |
| 建议：`CONSENT_VERIFICATION_FAILED` 中文界面本地化 | `errorText()` 对该码检查服务端 message 是否含 CJK 且与当前 `document.documentElement.lang` 语言一致；一致才展示服务端原因，否则回退本地化 `errors.consentVerifyFailed` | 新增 `errorText.test.ts`：zh 界面英文 message 不泄漏、zh 中文原因保留、en 界面中文 message 回退英文文案 |
| 建议：`m1_live_smoke.py` 第 1 步稳定选择器 | 改为等待 `#series-panel-muse` 与其中 `Free · 免费体验`（`access_type + status` 稳定文案），不再依赖种子模型展示名 `Muse · Rivus` | 重新运行真实联调 `M1 LIVE SMOKE PASSED` |

整改后复验：

```text
npm test        -> Test Files 5 passed (5), Tests 21 passed (21)
npm run build   -> tsc --noEmit + vite build 通过（仅 >500 kB 提示）
clean build（无 .env.local）-> NO_MOCK_DEMO_DATA_IN_DIST；含 /api/v1；NO_FORBIDDEN_HOSTS
scripts/m0_smoke.py（npm run dev:mock）-> M0 SMOKE PASSED
scripts/m1_live_smoke.py（npm run dev + VITE_USE_MOCK=false + backend 8000 + 18091）
  -> POST /auth/register 201; POST /persona-profiles 201; POST /auth/refresh 200 (token rotated);
     POST /voice-consent/verify 200 (real ASR); POST /auth/login 200; M1 LIVE SMOKE PASSED
```

备注：Muse-back 已提交 `6bd425e` 修复并发 `voice-consent/start` 间隙锁死锁（前端 ref 守卫保留，双保险）。整改提交后请 Muse-PR 复审。
