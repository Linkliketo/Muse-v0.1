# Sentiluna · Muse-v0.1 Web Frontend

Sentiluna 模型门户与 Muse 语音直通数字人体验平台的 React 前端。

- M0：工程骨架、主题/i18n、全部 P0 页面与 Mock 流程、WS 帧/消息协议封装（已验收）
- M1：门户模型列表、登录/注册/401 自动 refresh、角色底档上传与管理、音色授权朗读核验已接通真实 FastAPI 后端；模型服务未接入时工作台明确显示「模型服务待接入 / 高算力服务暂未上线」，不伪造结果
- 技术栈：React 19 + TypeScript + Vite 8 + Tailwind CSS 4（CSS-first token）+ React Router 7 + Lucide 线性图标
- 主要依赖：`clsx`、`tailwind-merge`、`lucide-react`
- 单元测试：Vitest（API 客户端 refresh 重试、WS 协议帧/消息、PCM 工具、i18n 字典一致性）
- 端到端冒烟脚本：`scripts/m0_smoke.py`（Mock 全流程）与 `scripts/m1_live_smoke.py`（真实后端联调）

## 启动与构建

环境要求：Node.js 20+（当前开发机 Node 24）、npm 10+。

```bash
cd frontend
npm install
cp .env.example .env.local     # 默认真实后端：VITE_USE_MOCK=false
npm run dev                    # http://127.0.0.1:5173 -> 代理真实后端 127.0.0.1:8000
npm run dev:mock               # 本地 Mock 模式（离线演示 / Mock 冒烟）
npm run build                  # tsc --noEmit && vite build
npm run typecheck              # tsc --noEmit
npm run test                   # vitest run
```

Vite dev 端口固定 `5173`，`vite.config.ts` 已配置代理：

- `/api` -> `http://127.0.0.1:8000`
- `/ws` -> `ws://127.0.0.1:8000`（`ws: true`）

前端只请求同源相对路径，**不直连**模型 Worker 的 `18090/18091`。生产部署（nginx 同源反代 `/api`、`/ws`）无需改代码：

```bash
# frontend/.env.local（或构建环境变量）
VITE_USE_MOCK=false
VITE_API_BASE_URL=/api/v1
VITE_WS_BASE_URL=/ws/v1
```

> 构建产物中的 API/WS 地址均来自上述相对路径；`dist` 中唯一的 `http://localhost` 字符串来自 React Router 内部 URL fallback，不包含任何项目硬编码的服务器地址或 Worker 端口。

## 真实后端联调（M1）

先启动 `backend/`（127.0.0.1:8000，见 `backend/README.md`）与可选授权 ASR 服务（18091，用于真实的授权核验）。`GET /api/v1/health` 的 `data.status` 为 `ok` 后：

```bash
cd frontend
npm run dev
# 打开 http://127.0.0.1:5173
```

- 已接通并完成真实联调的端点：`POST /auth/register`、`POST /auth/login`、`POST /auth/refresh`、`GET /me`、`GET /models`、`POST/GET /persona-profiles`、`GET/DELETE /persona-profiles/{id}`、`POST /persona-profiles/{id}/voice-consent/start`、`POST .../voice-consent/verify`、`/api/v1/media/{asset_id}/play?token=...`、`POST /sessions`（403 `CONSENT_NOT_VERIFIED` 闸门）。
- 401 自动刷新：`lib/api/client.ts` 对非 `/auth/*` 请求遇到 401 时调用 `/auth/refresh`（单飞，避免并发重复刷新），更新本地 token 对后仅重试原请求一次；refresh 返回 401/403 时清空会话。
- 授权核验录音：`MediaRecorder` 以 `echoCancellation/noiseSuppression/autoGainControl` 采集，提交前在浏览器内解码并转成 16-bit PCM WAV（`lib/media/audioConvert.ts`），兼容真实 ASR 桥。
- 角色底档参考录音：上传仅接受 WAV / MP3 / OGG；现场录音同样在浏览器内转 WAV 后上传（服务端按魔术字节校验）。
- 模型服务未接入时：Studio 顶部告警显示「模型服务待接入 / 高算力服务暂未上线」，不会产生 Mock 回复或伪造 MP4；`/sessions` + WS 未就绪时同样不伪造结果。
- 尚未在真实后端实现（按契约扩展 / M2、M3、M4 推进）：`/passes/preview`、`/passes/redeem`、`/account/summary`、`/series/{slug}/subscribe`、`/admin/models*`、`/sessions/{id}/turn-mp4`、`/ws/v1/sessions/{id}`。这些页面在真实模式下会给出明确的“接口待上线/契约扩展”或模型不可用提示，不会报未捕获异常。

### 测试账号

| 来源 | 账号 | 密码 |
| --- | --- | --- |
| 后端种子 | `front-demo@example.com` | `MuseDemo2026!` |
| Mock 普通用户 | `demo@sentiluna.dev` | `MuseDemo123` |
| Mock 管理员 | `admin@sentiluna.dev` | `AdminMuse123` |

## Mock 模式（离线演示 / 自动化）

`npm run dev:mock`（`vite --mode mock`，Vite 配置在该模式下强制 `VITE_USE_MOCK=true`，不受 `.env.local` 影响）。Mock 数据保存在 `localStorage`（键 `sentiluna.mock.v2`），清除站点数据即可重置。

- 登录页提供「一键填入」按钮：`demo@sentiluna.dev / MuseDemo123`（普通用户）、`admin@sentiluna.dev / AdminMuse123`（管理员）。
- 普通用户预置角色底档 `望月`（已授权）与 `待授权示例`（未授权）。
- `/muse` 在 Mock 模式下可模拟实时对话回复、打断、字幕与按轮 MP4 占位（明确标注 Mock）；`/redeem`、`/account`、`/admin/models` 可在 Mock 模式完整演示。
- Mock 通行票（`/redeem` 可点击填入）：`SL-MUSE-7K9P-2XQ8-M4RN`（潮汐票）、`SL-MUSE-SWLG-2XQ8-M4RN`（涌浪票）、`SL-MUSE-EXPD-2XQ8-M4RN`（过期）、`SL-MUSE-USED-2XQ8-M4RN`（已用）、`SL-MUSE-REVK-2XQ8-M4RN`（作废）。

## 路由

| 路径 | 页面 | 访问控制 | 真实模式状态 |
| --- | --- | --- | --- |
| `/` | 门户首页 | 公开 | 已接通真实 `/models`（5 系列 Tab、模型卡 access_type/can_use_now/required_action） |
| `/models/:series` | 系列详情页 | 公开 | 已接通；上线通知订阅待契约扩展 |
| `/login`、`/register` | 登录 / 注册 | 访客 | 已接通；支持站内 `redirect` 安全回跳与 `?pass=` 参数接力 |
| `/muse` | Muse 语音直通工作台 | 登录 | 角色绑定/模型离线提示已接通；`/sessions` 权限闸已接通；真实音画 M2/M3 |
| `/muse/personas` | 角色底档管理 | 登录 | 已接通（multipart 上传、预览 media token、删除级联） |
| `/muse/personas/:id/consent` | 音色授权朗读 | 登录 | 已接通（随机授权句 + 4 位数字等宽高亮 + 有效期倒计时 + 录音转 WAV + 校验结果） |
| `/redeem` | 通行票兑换 | 登录 | Mock 完整；真实接口待 M4 契约扩展 |
| `/account` | 个人中心 | 登录 | Mock 完整；真实 `/account/summary` 待 M4 契约扩展 |
| `/settings`、`/settings/:tab` | 设置中心 | 登录 | 外观/语言/偏好本地持久化；安全设置待后续里程碑 |
| `/admin`、`/admin/models` | 管理后台模型管理 | `admin` | Mock 完整；真实 `/admin/models*` 待 M4 |
| `*` | 404 | 公开 | — |

## 目录结构（frontend/）

```text
frontend/
├─ index.html                  # 主题预读（防闪烁）、favicon、viewport-fit=cover
├─ vite.config.ts              # 5173 端口 + /api、/ws 代理到 127.0.0.1:8000
├─ .env.example                # VITE_USE_MOCK=false + VITE_API_BASE_URL/WS（同源相对路径）
├─ scripts/
│  ├─ m0_smoke.py              # Python Playwright Mock 全流程 + 移动端约束断言
│  └─ m1_live_smoke.py         # 真实后端联调（注册/门户/底档/refresh/授权 ASR/登录）
├─ reports/
│  ├─ M0-front.md / M1-front.md
│  └─ screenshots/             # 本地生成（根 .gitignore 忽略 *.jpg，可脚本复现）
└─ src/
   ├─ main.tsx / App.tsx       # Provider 装配、路由与布局（/muse 全屏工作台）
   ├─ index.css                # 设计 Token（月光白/月夜深蓝）、@layer components、Mood Orb、动效
   ├─ components/
   │  ├─ layout/               # SiteHeader、SiteFooter、AuthShell
   │  ├─ ui/                   # Alert、Modal、Spinner
   │  ├─ ModelAction.tsx       # 按 can_use_now / required_action 渲染模型主按钮
   │  ├─ MoodOrb.tsx           # 珠光噪点流光球（PRD Ch2.6）
   │  ├─ AudioWaveform.tsx / ModelBadges.tsx / AppearanceControls.tsx / ProtectedRoute.tsx
   ├─ pages/                   # Home / Series / Login / Register / Redeem / Account /
   │                           # Settings / Personas / VoiceConsent / Studio / AdminModels / NotFound
   └─ lib/
      ├─ constants/series.ts   # 5 系列定稿副标题、色板、档位、状态枚举
      ├─ api/                  # client（envelope、401 refresh 单飞重试、media token）
      │                        # endpoints、types、errors、errorText
      ├─ auth/                 # AuthContext、会话存储/Token 更新事件、昵称回退
      ├─ i18n/                 # 轻量 zh-CN / en-US 字典（默认 zh-CN）
      ├─ theme/                # 浅色 / 深色 / 跟随系统 + 光球发光强度
      ├─ ws/                   # 12 字节大端帧、严格 JSON 事件校验、VoiceSocket
      ├─ media/                # pcm.ts（pcm_s16le/重采样/WAV）、audioConvert.ts（录音转 WAV）
      ├─ hooks/                # useRecorder、useViewportHeight、useObjectUrl、useAudioDuration
      ├─ mock/                 # Mock 数据与 API（按冻结契约字段投影）
      └─ models.ts             # 门户模型过滤 / 本地化名称
```

## 契约对齐（v0.1.0，commit `57e0192`）

1. 列表响应从 `{ data: { items } }` 取数：`/models`、`/persona-profiles`、`/admin/models`。
2. `ModelSummary` / `AdminModel` 使用 `display_name_zh/en`、`description_zh/en`、`is_mock`、`delivery_types`、`interaction_mode`、`can_use_now`、`required_action` 等；不含 `tier` / `is_featured` / `avatar_params` / 3D 遗留枚举。
3. `AuthResponse` 使用 `access_token_expires_in_seconds`、`refresh_token_expires_in_seconds`、`token_type: bearer`；`User` 对齐可空 `nickname`、`status`、`preferred_theme(light|dark)`、`created_at`。
4. `PersonaProfile` 含 `user_id`、`portrait_url`、`ref_audio_url`、`updated_at`；授权挑战含 `expires_at`；校验结果含 `match_score`。
5. `SessionCreated` 含 `status`、`worker_session_id`、`ws_path`、`locale`、`created_at`；`TurnMp4Response` 含 `turn_id`；`AdminModel` 含 `engine_config`、`request_timeout_ms`、`created_at`、`updated_at`。
6. 错误码按契约枚举映射（`AUTH_*`、`CONSENT_*`、`MODEL_*`、`PASS_*`、`QUEUE_*`、`FILE_*` 等）；`CONSENT_VERIFICATION_FAILED` / `CONSENT_CHALLENGE_INVALID` 清晰展示服务端本地化原因。
7. WS 二进制帧 12 字节大端头（`0x01/0x02/0x03`）；10 类文本消息按 `ws-messages.schema.json` **严格校验必填字段**：`reply.text_delta.is_final`、`reply.done.audio_duration_ms` 均为必填；`session.pong` 回显 `client_time_ms`；处理 close code `4400/4401/4403`，重连仅重发 `session.start`，不重复创建会话/扣配额。
8. 媒体元素 URL 通过 `withMediaToken()` 自动附加 `?token=<access_token>`（`/api/v1/media/{asset_id}/play`）。

> 待契约补充（M4）：冻结版 `openapi.yaml` 尚未包含 `/passes/preview`、`/passes/redeem`、`/account/summary`、`/series/{slug}/subscribe`、`/admin/models*` 的真实后端实现；前端在真实模式下对这些能力给出待上线提示，Mock 模式保留完整演示。

## 移动端竖屏与可访问性

- 根容器 `100dvh`；Studio 用 `visualViewport` 同步 `--app-height`，软键盘弹起时底栏贴键盘上方。
- 顶栏 `env(safe-area-inset-top)`、底部控制区 `calc(12px + env(safe-area-inset-bottom))`。
- `<video>` 使用 `playsInline` 并由 ref 设置 `webkit-playsinline` 属性。
- 全局输入控件字号 16px（`text-base sm:text-sm` 保证移动端不下缩到 14px），防 iOS 聚焦放大。
- 可点击按钮/图标热区 ≥44×44 CSS px；横滑 Tab `touch-action: pan-x` + `scroll-snap`。
- 录音前暂停所有正在播放的音频/视频；`getUserMedia` 开启 `echoCancellation / noiseSuppression / autoGainControl`。
- Studio 视频区移动端 `max-height: 34dvh`、桌面 `min(47dvh, 520px)`；固定展示「AI 生成」角标与非商业科研预览声明。
- 动效遵循 `prefers-reduced-motion`；Mood Orb 6–8s 呼吸、≤12px 指针视差、800ms 系列色过渡。

## 冒烟测试

需要 Python Playwright（`python -m playwright install chromium`）。使用 webapp-testing 的 `with_server.py` 启动 Vite 后运行。

### Mock 全流程（`scripts/m0_smoke.py`，M1 已扩展）

```bash
python <webapp-testing>/scripts/with_server.py --server "npm run dev:mock" --port 5173 -- python scripts/m0_smoke.py
```

覆盖：首页 5 系列定稿文案/主题/语言、受保护路由跳转登录、未授权角色禁用音色克隆并提示、Mock 对话与打断、按轮 MP4 生成/取消、角色底档新建、授权句 4 位数字等宽高亮与有效期倒计时、授权通过、通行票已用错误/成功激活、个人中心、设置、管理员权限门控与模型配置、移动端 390×844 溢出/舞台高度/16px 字号/44px 热区、注册与 `/redeem?pass=` 登录回跳接力。

### 真实后端联调（`scripts/m1_live_smoke.py`）

前置：后端 8000 已启动且 `/api/v1/health` 为 `ok`；授权 ASR 18091 ready（用于通过路径）；`frontend/.env.local` 为 `VITE_USE_MOCK=false`。

```bash
python <webapp-testing>/scripts/with_server.py --server "npm run dev" --port 5173 -- python scripts/m1_live_smoke.py
```

覆盖：真实 `/models` 门户、注册 201、Studio 模型离线提示且无伪造回复、真实 multipart 创建底档 201 + `/media/...play?token=` 图片加载、故意破坏 access token 后 `/me` 401 → `/auth/refresh` 200 单飞刷新并留在受保护页、授权挑战（4 位数字高亮+倒计时）、用 Windows SAPI（Microsoft Huihui）合成授权句注入合成麦克风并提交真实 `/voice-consent/verify` 200 通过、退出后真实 `/auth/login` 200 登录并看到已创建底档。截图输出至 `reports/screenshots/m1-live-*.jpg`。
