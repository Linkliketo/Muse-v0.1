# Sentiluna · Muse-v0.1 Web Frontend

Sentiluna 模型门户与 Muse 语音直通数字人体验平台的 React 前端（v0.1 M0 骨架，Mock 模式可完整走通页面流程）。

- 技术栈：React 19 + TypeScript + Vite 8 + Tailwind CSS 4（CSS-first token）+ React Router 7 + Lucide 线性图标
- 主要依赖：`clsx`、`tailwind-merge`、`lucide-react`
- 单元测试：Vitest（WS 协议帧 / PCM 工具）
- 端到端冒烟脚本：`scripts/m0_smoke.py`（Python Playwright，见下）

## 启动与构建

环境要求：Node.js 20+（当前开发机 Node 24）、npm 10+。

```bash
cd frontend
npm install
npm run dev        # http://127.0.0.1:5173
npm run build      # tsc --noEmit && vite build
npm run typecheck  # tsc --noEmit
npm run test       # vitest run
```

Vite 开发端口固定 `5173`，`vite.config.ts` 已配置代理：

- `/api` -> `http://127.0.0.1:8000`
- `/ws` -> `ws://127.0.0.1:8000`（`ws: true`）

前端只请求同源 `/api/v1` 与 `/ws/v1`，**不直连**模型 Worker 的 `18090/18091`。

## Mock 开关

M0 默认使用本地 Mock 数据层（未设置环境变量时为 `true`）：

```bash
# frontend/.env.local
VITE_USE_MOCK=false   # 切到真实 FastAPI 后端（M1 起逐里程碑接通）
```

Mock 数据保存在浏览器 `localStorage`（键 `sentiluna.mock.v2`），可清除站点数据重置。

### Mock 演示账号（仅 `VITE_USE_MOCK=true` 生效）

| 角色 | 邮箱 | 密码 |
| --- | --- | --- |
| 普通用户 | `demo@sentiluna.dev` | `MuseDemo123` |
| 管理员 | `admin@sentiluna.dev` | `AdminMuse123` |

登录页提供「一键填入」按钮。普通用户自带两个角色底档：`望月`（已授权）与 `待授权示例`（未授权），可直接在 Muse 工作台体验 Mock 对话。

### Mock 通行票（/redeem 页面可点击填入）

| 场景 | 号码 |
| --- | --- |
| 有效潮汐票 | `SL-MUSE-7K9P-2XQ8-M4RN` |
| 有效涌浪票 | `SL-MUSE-SWLG-2XQ8-M4RN` |
| 已过期 | `SL-MUSE-EXPD-2XQ8-M4RN` |
| 本人已用 | `SL-MUSE-USED-2XQ8-M4RN` |
| 已作废 | `SL-MUSE-REVK-2XQ8-M4RN` |
| 不存在 | `SL-MUSE-NOPE-2XQ8-M4RN` |

## 路由

| 路径 | 页面 | 访问控制 | 说明 |
| --- | --- | --- | --- |
| `/` | 门户首页 | 公开 | Hero 月光球、5 系列 Tab + 单卡片、系列模型卡（access_type/status）、家族生态、档位、Muse 入口、页脚 |
| `/models/:series` | 系列详情页 | 公开 | `mirror/muse/mind/sense/world`；模型版本卡；未开放系列可订阅上线通知（Mock） |
| `/login`、`/register` | 登录 / 注册 | 访客 | 支持站内 `redirect` 安全回跳；保留通行票 `?pass=` 参数接力 |
| `/muse` | Muse 语音直通工作台 | 登录 | 独立全屏顶栏；角色绑定、实时语音模式（Mock 可交互）、按轮 MP4 保底模式、打断、字幕开关、AI 标识、会话设置抽屉 |
| `/muse/personas` | 角色底档管理 | 登录 | 新建底档（肖像预览、音频上传/现场录制、波形与试听）、授权状态徽标、删除确认 |
| `/muse/personas/:id/consent` | 音色授权朗读 | 登录 | 展示随机授权句（含 4 位数字）→ 现场录音 → 提交校验 → 成功/失败原因 |
| `/redeem` | 通行票兑换 | 登录 | 预览确认 → 幂等激活；处理过期/已用/作废/不存在/名额已满；粘贴与 16 位无连字符格式化 |
| `/account` | 个人中心 | 登录 | 身份卡、通行票资格、今日用量、历史会话、反馈与订阅占位（与 `/settings` 独立） |
| `/settings`、`/settings/:tab` | 设置中心 | 登录 | 外观与语言、对话偏好、隐私与数据、账号安全（主题/语言真实生效） |
| `/admin`、`/admin/models` | 管理后台模型管理 | `admin` | 仅管理员可见入口；access_type（free/pass_required）、上下线状态、is_guest_allowed 二次确认修改 |
| `*` | 404 | 公开 | — |

## 目录结构（frontend/）

```text
frontend/
├─ index.html                  # 主题预读内联脚本（防闪烁）、viewport-fit=cover
├─ vite.config.ts              # 5173 端口 + /api、/ws 代理
├─ package.json / tsconfig.json
├─ public/
├─ scripts/m0_smoke.py         # Playwright 冒烟测试（Mock 全流程 + 移动端约束断言）
├─ reports/
│  ├─ M0-front.md              # M0 交付报告
│  └─ screenshots/             # 桌面/移动端关键页面截图
└─ src/
   ├─ main.tsx / App.tsx       # Provider 装配、路由与布局（/muse 全屏工作台）
   ├─ index.css                # 设计 Token（月光白/月夜深蓝）、组件层、Mood Orb、动效
   ├─ components/
   │  ├─ layout/               # SiteHeader、SiteFooter、AuthShell
   │  ├─ ui/                   # Alert、Modal、Spinner
   │  ├─ MoodOrb.tsx           # 珠光噪点流光球（PRD Ch2.6）
   │  ├─ AudioWaveform.tsx     # Web Audio 解码绘制波形
   │  ├─ ModelBadges.tsx       # 状态 / access_type 徽标
   │  ├─ AppearanceControls.tsx
   │  └─ ProtectedRoute.tsx
   ├─ pages/                   # Home / Series / Login / Register / Redeem / Account /
   │                           # Settings / Personas / VoiceConsent / Studio / AdminModels / NotFound
   └─ lib/
      ├─ constants/series.ts   # 5 系列定稿副标题、色板、档位、状态枚举
      ├─ api/                  # client（fetch、统一 Error、envelope 解包、media token）
      │                        # endpoints（Mock/真实切换）、types（对齐 contracts/openapi.yaml v0.1.0）
      ├─ auth/                 # AuthContext、本地会话存储、昵称显示
      ├─ i18n/                 # 轻量 zh-CN / en-US 字典（默认 zh-CN）
      ├─ theme/                # 浅色 / 深色 / 跟随系统 + 光球发光强度
      ├─ ws/                   # 12 字节大端帧编解码、JSON 事件校验、VoiceSocket（重连/心跳/4401/4403）
      ├─ media/pcm.ts          # pcm_s16le、16kHz 重采样、WAV 编码（Mock 音频）
      ├─ hooks/                # useRecorder（echoCancellation）、useViewportHeight、useObjectUrl
      ├─ mock/                 # 本地 Mock 数据与 API（按冻结契约字段投影）
      └─ models.ts             # 门户模型过滤 / 本地化名称
```

## 契约对齐（M0 关键修正）

对照 `contracts/openapi.yaml`、`contracts/ws-protocol.md`、`contracts/ws-messages.schema.json`（v0.1.0，commit `57e0192`）：

1. 列表响应统一从 `{ data: { items } }` 取数：`GET /models`、`GET /persona-profiles`、`GET /admin/models`。
2. `ModelSummary` / `AdminModel` 使用契约字段：`display_name_zh/en`、`description_zh/en`、`is_mock`、`delivery_types`、`interaction_mode`、`can_use_now`、`required_action` 等；移除 `tier` / `is_featured` / `avatar_params` / 3D 遗留枚举。
3. `AuthResponse` 使用 `access_token_expires_in_seconds` / `refresh_token_expires_in_seconds` / `token_type: bearer`；`User` 对齐可空 `nickname`、`status`、`preferred_theme(light|dark)`、`created_at`。
4. `PersonaProfile` 补齐 `user_id`、`portrait_url`、`ref_audio_url`、`updated_at`；授权挑战补 `expires_at`；校验结果补 `match_score`。
5. `SessionCreated` 补齐 `status`、`worker_session_id`、`ws_path`、`locale`、`created_at`；`TurnMp4Response` 补 `turn_id`；`AdminModel` 补齐 `engine_config`、`request_timeout_ms`、`created_at`、`updated_at`。
6. `error` 事件与 `CONSENT_VERIFICATION_FAILED` / `CONSENT_CHALLENGE_INVALID` 等错误码按契约枚举处理；媒体元素 URL 自动追加 `?token=`（`withMediaToken`）。
7. WS 12 字节大端头（`0x01/0x02/0x03`）与 10 类文本消息严格校验必填字段；`session.pong` 回显 `client_time_ms`；处理 close code `4400/4401/4403`。

> 待契约补充（不阻塞 M0 Mock）：冻结版 `openapi.yaml` 尚未包含 `/passes/preview`、`/passes/redeem`、`/account/summary`、`/series/{slug}/subscribe`（仅 PRD §16.2 有描述）。Mock 层暂按 PRD 字段实现，真实联调前需由 Muse-captain / Muse-back 明确契约扩展。

## 移动端竖屏与可访问性

- 根容器 `100dvh`，Studio 额外用 `visualViewport` 同步 `--app-height`，软键盘弹起时底栏贴键盘上方。
- 顶栏 `env(safe-area-inset-top)`、底部控制区 `calc(12px + env(safe-area-inset-bottom))`。
- `<video>` 使用 `playsInline` 并由 ref 设置 `webkit-playsinline` 属性。
- 全局输入控件字号 16px（`text-base sm:text-sm` 保证移动端不缩到 14px），防 iOS 聚焦放大。
- 可点击按钮/图标热区不小于 44×44 CSS px；横向滚动 Tab 加 `touch-action: pan-x` 与 `scroll-snap`。
- 录音前暂停所有正在播放的音频/视频，`getUserMedia` 开启 `echoCancellation / noiseSuppression / autoGainControl`。
- 视频区移动端 `max-height: 34dvh`，桌面 `min(47dvh, 520px)`；暖色/深色舞台均固定展示「AI 生成」角标与非商业科研预览文案。
- 动效遵循 `prefers-reduced-motion`；Mood Orb 使用 6–8s 呼吸、≤12px 指针视差、800ms 系列色过渡。

## M0 范围说明

- 已完成：骨架、主题/i18n、全部 P0 页面 Mock 流程、WS 帧与消息协议封装、`turn_mp4` 请求/取消/超时链路（Mock + 真实端点封装）、角色授权流、通行票兑换、管理员模型配置。
- 待后续里程碑：M1 真实后端认证/底档/授权 API 联调；M2 真实 `turn-mp4` 视频播放联调；M3 实时 WS 音频 PCM 采集推流、Web Audio 主时钟调度与 JPEG Canvas 帧渲染、断线重连音画队列清理；M4 通行票/账号接口契约补齐与 E2E。

## 冒烟测试（M0）

需要 Python Playwright（`python -m playwright install chromium`）。使用 webapp-testing 的 `with_server.py` 启动 Vite 后运行：

```bash
python scripts/m0_smoke.py
# 或
python <webapp-testing>/scripts/with_server.py --server "npm run dev" --port 5173 -- python scripts/m0_smoke.py
```

脚本覆盖：首页 5 系列定稿文案/主题/语言切换、受保护路由跳转登录、Mock 实时对话与打断、按轮 MP4 生成/取消、角色底档新建、授权朗读通过、通行票已用错误与成功激活、个人中心、设置、管理员权限门控与模型 access_type/状态修改、移动端 390×844 溢出/舞台高度/16px 字号/44px 热区断言。截图输出至 `reports/screenshots/`。
