# MUSE-M0-02 交付报告：Muse-front 前端骨架与 Mock 页面

- 任务：`MUSE-M0-02`（from Muse-captain，priority P0，里程碑 M0）
- 负责角色：Muse-front
- 修改范围：仅 `frontend/`（未触碰 `article/`、`backend/`、`gpu_workers/`、`contracts/`、根配置）
- 契约基线：`contracts/openapi.yaml` / `contracts/ws-protocol.md` / `contracts/ws-messages.schema.json` v0.1.0（commit `57e0192`，已冻结）
- 状态：M0 交付物已完成并通过构建、单测与 Playwright 冒烟自测；已按 captain 要求对齐冻结契约字段

## 1. 交付物清单

| 交付物 | 路径 | 说明 |
| --- | --- | --- |
| 前端工程 | `frontend/` | React 19 + TypeScript 7 + Vite 8 + Tailwind CSS 4 + React Router 7 + Lucide |
| 启动/构建说明 | `frontend/README.md` | 环境、命令、Mock 开关、演示账号/通行票、路由、目录结构、契约对齐、移动端约束、冒烟测试 |
| 交付报告 | `frontend/reports/M0-front.md` | 本文件 |
| 冒烟测试脚本 | `frontend/scripts/m0_smoke.py` | Python Playwright 全流程自测（Mock 模式 + 390×844 竖屏断言） |
| 截图 | `frontend/reports/screenshots/01..18-*.jpg` | 桌面/移动端关键页面与流程截图 18 张（本地生成；根 `.gitignore` 忽略 `*.jpg`，未入库，可由 `scripts/m0_smoke.py` 复现） |
| 环境变量样例 | `frontend/.env.example` | `VITE_USE_MOCK=true`（M0 默认） |

`frontend/.gitignore` 已排除 `node_modules/`、`dist/`、`.env*`、`.git-lock`、`coverage/`；未提交依赖、构建产物或任何密钥。

## 2. 工程与运行

- Vite dev 端口固定 `5173`，`vite.config.ts` 代理 `/api` → `http://127.0.0.1:8000`、`/ws` → `ws://127.0.0.1:8000`（`ws: true`）。
- 前端只访问同源 `/api/v1` 与 `/ws/v1`，不直连模型 Worker `18090/18091`。
- 本地 Mock 开关：`VITE_USE_MOCK`（未设置时默认 `true`）；Mock 数据存 `localStorage['sentiluna.mock.v2']`。
- 主题：浅色「月光白」`#F8F9FC` / 深色「月夜深蓝」`#0B0E1A` + 跟随系统；`index.html` 内联预读避免白屏闪烁；CSS Token 对齐 PRD §2.3/§2.4/§2.6。
- i18n：`zh-CN`（默认）/ `en-US`，约 480 条双语 key，切换即时生效并持久化；5 系列英文/中文副标题与专属光球渐变严格使用 PRD §2.2 定稿（World 不改名）。
- 图标全部使用 Lucide 线性图标（描边 1.5），无 emoji。

### 路由清单

`/`、`/models/:series`、`/login`、`/register`、`/muse`、`/muse/personas`、`/muse/personas/:id/consent`、`/redeem`、`/account`、`/settings`、`/settings/:tab`、`/admin`（重定向 `/admin/models`）、`/admin/models`、`*`（404）。

- `/account` 与 `/settings` 完全分离；管理员入口只对 `role === 'admin'` 显示于头像菜单/移动端菜单，直接访问 `/admin/models` 非管理员显示 403 卡片。
- 受保护路由未登录跳转 `/login?redirect=<站内相对路径>`；`safeRedirect` 拒绝 `//` 开头与登录/注册自身回跳；`/redeem?pass=...` 的 `redirect` 经登录/注册全程保留。
- `/muse` 为全屏工作台（独立顶栏，不复用门户 Header/Footer），使用 `100dvh` + `visualViewport` 同步 `--app-height`。

## 3. 页面 / 交互完成度（M0 Mock 可走通）

1. 门户首页 `/`：Hero 月光球（分层径向渐变 + 2–4% 噪点颗粒 + 呼吸 + 指针视差）、5 系列横向胶囊 Tab（桌面居中 / 手机横滑吸附 + 右侧渐隐）、单张全宽系列卡（光球、双语定稿副标题、状态/access_type 徽标、主按钮）、所选系列模型版本卡（`Free · 免费体验` / `需通行票` + `trial/released/canary/maintenance` 状态）、家族生态图、四档位条、Muse 入口与声明、Hume 式粉紫柔焦渐变页脚。
2. 系列详情 `/models/:series`：系列介绍、模型版本列表（输入/输出模态、状态、access_type、按钮）、未开放系列订阅上线通知（Mock，含邮箱校验）。
3. 登录/注册：邮箱+密码校验（8–64 位含字母数字、确认密码）、密码显隐、错误提示、`redirect` 回跳、Mock 演示账号一键填入。
4. 通行票 `/redeem`：先预览确认再激活；幂等键 `Idempotency-Key`（首次生成、重试复用）；错误提示覆盖 `PASS_NOT_FOUND / PASS_ALREADY_REDEEMED / PASS_EXPIRED / PASS_EXHAUSTED / PASS_REVOKED / AUTH_REQUIRED`；等宽输入、粘贴清洗、18 位无连字符自动补 `SL-MUSE-XXXX-XXXX-XXXX`；Mock 演示票一键填入。
5. 个人中心 `/account`：身份卡、通行票资格卡（潮汐/涌浪、生效/到期/收回、剩余天数、范围、配额、并发、来源掩码）、今日用量进度与 7 日趋势占位、历史会话、反馈/订阅空态、快捷入口。
6. 设置 `/settings`：独立左侧导航（移动端横滑）；外观语言（主题/语言/光球发光强度真实生效并持久化）、对话偏好、隐私与数据、账号安全占位；即时保存提示。
7. 角色底档 `/muse/personas`：新建（名称、肖像预览、音频上传/现场录制、Web Audio 波形、试听播放器）、授权状态绿色「已授权音色克隆」/ 琥珀「未授权」徽标、去授权/重新授权/进入工作台、删除二次确认。
8. 授权朗读 `/muse/personas/:id/consent`：后端返回随机授权句（含随机 4 位数字）→ 现场录音（回显约束）→ 试听 → 提交校验 → 成功页「已授权音色克隆」；失败显示清晰原因（过短/无人声/不匹配，Mock 通过 `CONSENT_VERIFICATION_FAILED` message 返回本地化原因）；支持重新生成授权句。
9. Muse 工作台 `/muse`：
   - 角色绑定：下拉选择底档，未授权角色显示警告与去授权入口；无底档给出创建引导。
   - 实时模式：Mock 下可连接会话、点击麦克风（录音前自动暂停所有 `<audio>/<video>` 防回声）、结束时模拟流式回复（`reply.text_delta` 同构状态更新）、显式「打断」按钮（清空定时器/字幕并标记已打断）、字幕开关（标明「AI 生成字幕 · 只读旁路」）、阶段状态（待机/就绪/聆听/思考/回复中/已打断）；真实模式已接入 `VoiceSocket` 文本事件（`session.ready/reply.*/error`）与重连状态，音画 PCM/JPEG 在 M3 接通。
   - 403 `CONSENT_NOT_VERIFIED`：创建工作台会话失败时在告警条给出「去完成授权朗读」直达按钮，不扣配额。
   - 按轮 MP4 保底：选择/预览聊天音频（≤15MB）→ 生成 loading（排队文案）→ 取消等待（AbortController）→ 120 秒超时提示 → 成功展示回复文字 + 音频 + 视频舞台（真实 `video_mp4_url` 使用 `<video controls playsInline>` 并通过 ref 补 `webkit-playsinline`；Mock 用动态舞台并明确标注「Mock 模式下以动态舞台占位代替真实 MP4」）。
   - 视觉：固定「AI 生成」角标、非商业科研预览声明、桌面 286px 历史/角色/模式侧栏、移动端 82% 宽抽屉、右侧设置抽屉（移动端 Bottom Sheet）、移动端底部控制条 `safe-area` 适配。
10. 管理后台 `/admin/models`：统计卡（总数/已上线/免费开放）；桌面表格 + 移动端卡片；每行可改 `access_type`（Free/Pass 分段，确认弹窗含 `is_guest_allowed` 勾选与影响说明）、`is_guest_allowed` 开关（仅 free 可用）、生命周期状态下拉（维护/归档二次确认与警告）；Mock 持久化并可回门户验证。

### Mock 演示数据

- 普通用户 `demo@sentiluna.dev` / `MuseDemo123`；管理员 `admin@sentiluna.dev` / `AdminMuse123`。
- 普通用户预置底档：`望月`（已授权）、`待授权示例`（未授权）。
- 演示通行票：有效潮汐票 `SL-MUSE-7K9P-2XQ8-M4RN`、有效涌浪票 `SL-MUSE-SWLG-2XQ8-M4RN`、过期 `SL-MUSE-EXPD-2XQ8-M4RN`、本人已用 `SL-MUSE-USED-2XQ8-M4RN`、作废 `SL-MUSE-REVK-2XQ8-M4RN`。
- 预置模型：Muse 语音直通（trial/free，主推）、Mirror（internal/pass_required）、Mind/Sense/World（draft）。管理员可切换状态后回门户查看联动。

## 4. 与冻结契约 v0.1.0 的逐项对齐（commit `57e0192`）

按 captain 指出的差异与《模型覆盖说明》《契约规范》完成以下修正，并已通过 `tsc`：

| 契约位置 | 对齐结果 |
| --- | --- |
| `GET /models` | 响应 `{ data: { items: ModelSummary[] } }`；`api.models.list` 取 `items`；Mock 投影为严格 `ModelSummary` 字段，不再带 admin 专属字段 |
| `GET /persona-profiles` | 响应 `{ data: { items: PersonaProfile[] } }`；`api.personas.list` 取 `items` |
| `GET /admin/models` | 响应 `{ data: { items: AdminModel[] } }`；`api.admin.listModels` 取 `items` |
| `ModelSummary` | 改为 `display_name_zh/display_name_en`、`description_zh/en`、`is_mock`、`interaction_mode`、`delivery_types`、`input_modalities`、`output_modalities`、`can_use_now`、`required_action` 等；移除 `name_zh/name_en`、`tier`、`is_featured`；无 `avatar_params` / `param_stream` / `3d_render` / `both` |
| `AuthResponse` / `TokenPair` | 使用 `access_token_expires_in_seconds`、`refresh_token_expires_in_seconds`、`token_type: 'bearer'`、`access_token`、`refresh_token`、`user` |
| `User` | `nickname: string \| null`（界面统一走 `userDisplayName` 回退邮箱前缀）、`status`、`preferred_locale`、`preferred_theme: light \| dark`、`created_at` |
| `PersonaProfile` | 补齐 `user_id`、`portrait_url`、`ref_audio_url`（必填字符串）、`updated_at`；Mock 返回全部必填字段 |
| `VoiceConsentStartResponse` | 补 `expires_at` |
| `VoiceConsentVerifyResponse` | 补 `match_score`；错误码改为 `CONSENT_CHALLENGE_INVALID` / `CONSENT_VERIFICATION_FAILED`，前端展示后端本地化 message 作为清晰失败原因 |
| `SessionCreated` | 补 `persona_profile_id`、`interaction_mode`、`delivery_type`、`status`、`worker_session_id`、`ws_path`、`locale`、`created_at`；`locale` 按契约枚举 |
| `TurnMp4Response` | 补 `turn_id`；字段 `reply_text`、`audio_url`、`video_mp4_url`、`duration_ms` 与契约一致 |
| `AdminModel` / Patch | 补齐 `engine_config`、`request_timeout_ms`、`created_at`、`updated_at`；UI 仅 PATCH `status` / `access_type` / `is_guest_allowed`（均在 `AdminModelPatchRequest` 白名单内） |
| `DELETE /persona-profiles/{id}` | 返回 `{ deleted: true }` 类型对齐（页面忽略返回值） |
| 错误码 | `AUTH_UNAUTHORIZED` 改为 `AUTH_REQUIRED`；401/403 回退码按契约；Redeem 处理 `AUTH_REQUIRED / AUTH_TOKEN_INVALID / AUTH_TOKEN_EXPIRED`；`CONSENT_*`、`PASS_*`、`QUEUE_*`、`MODEL_*` 等按枚举映射 |
| 媒体播放 | 新增 `withMediaToken()`：对 `/api/` 媒体 URL 自动附加 `?token=<access_token>`，供 `<img>/<audio>/<video>` 使用（契约 `/media/{asset_id}/play`） |
| WS 二进制帧 | 12 字节大端头：`getUint8(0)` 类型、`getBigUint64(4, false)` 毫秒时间戳、保留字节写 0；`0x01/0x02/0x03`；单测覆盖跨 32 位时间戳与手工构造向量 |
| WS 文本消息 | 10 类消息按 `ws-messages.schema.json` 校验：`session.start` 固定 `sample_rate:16000` 且 `persona_profile_id` 仅可选时发送；`session.interrupt.reason` 限定 `'user_barge_in'`；`session.ping.client_time_ms` 为非负整数；`reply.text_delta` 必含 `is_final`；`reply.done` 必含 `audio_duration_ms>=0`；`error` 校验 code 与 message；`session.pong` 原样回显 `client_time_ms`（可选） |
| WS close codes | 4401（token 无效/过期）、4403（非会话所有者）、4400（协议错误）终止重连并回调错误；其余异常按 0.5s→1s→2s→4s→8s 退避重连，重连仅重发 `session.start`（不会重复 POST `/sessions` 扣配额） |
| WS URL | `/ws/v1/sessions/{session_id}?token=<access_token>`，通过 `buildWsUrl` 基于同源 + Vite 代理生成 |

### 待契约补充（不阻塞 M0，请 captain / Muse-back 明确）

冻结版 `contracts/openapi.yaml` v0.1.0 **未包含**以下 PRD §16.2 页面所需的端点与 schema，因此 M0 Mock 层暂时按 PRD 字段实现，真实模式（`VITE_USE_MOCK=false`）下这 4 个能力尚无可对齐的契约路径：

1. `POST /passes/preview`、`POST /passes/redeem`（`/redeem` 预览/兑换）
2. `GET /account/summary`（`/account` 个人中心聚合）
3. `POST /series/{slug}/subscribe`（系列上线通知）
4. `POST /auth/refresh` 已在契约中，前端 API 类型已备但 M0 未接入自动刷新拦截器（M1 认证联调时补）

另：契约 `ModelSummary` / `AdminModel` 无 `tier`、`is_featured` 字段，门户当前以 `model_key`、`version_tag` 与系列固定色板展示，不再展示档位/主推徽标；若需 PRD 档位与系列主推指针，请走契约变更补充字段。

## 5. 自测结果

### 5.1 `npm run build`

```text
> sentiluna-muse-frontend@0.1.0 build
> tsc --noEmit && vite build

vite v8.4.6 building client environment for production...
transforming...
✓ 2294 modules transformed.
rendering chunks...
computing gzip size...
dist/index.html                   1.77 kB │ gzip:   0.88 kB
dist/assets/index-DOGkzBl-.css   55.19 kB │ gzip:  11.52 kB
dist/assets/index-B7Qvd9aY.js   560.68 kB │ gzip: 161.92 kB
✓ built in 547ms
```

唯一提示：主 bundle 超过 500 kB 的 Vite 体积警告（非错误，后续可按路由做 `React.lazy` 代码分割）。`tsc --noEmit` 零报错。

### 5.2 `npm test`（Vitest）

```text
 Test Files  2 passed (2)
      Tests  10 passed (10)
```

- `src/lib/ws/protocol.test.ts`：12 字节大端帧编解码/手工字节序校验、0x01 保留位、非法帧；10 类服务端事件解析与必填字段缺失拒绝（含 `is_final`、`audio_duration_ms`、`client_time_ms` 严格校验）。
- `src/lib/media/pcm.test.ts`：pcm_s16le 小端序列化与往返、48k→16k 重采样。

### 5.3 Playwright 冒烟（`scripts/m0_smoke.py`，Mock 模式）

运行命令：

```bash
python "C:/Users/lings/.pi/agent/skills/webapp-testing/scripts/with_server.py" \
  --server "npm run dev" --port 5173 -- python scripts/m0_smoke.py
```

结果：`M0 SMOKE PASSED`（无 `pageerror` / `console.error`）。覆盖步骤：

1. 首页：默认中文、Muse `Free · 免费体验` 可见、5 系列 Tab（Mind/Mirror/Muse 切换与 PRD 定稿副标题逐字校验）、EN 切换、深色切换与还原。
2. `/muse` 未登录 → `/login?redirect=...`；演示账号一键填入登录；`/muse` 空态可见。
3. Mock 实时对话：点击麦克风（fake media device）→ 停止 → 流式回复落入对话；第二轮点击「打断」出现打断标记/提示。
4. 按轮 MP4：选择 wav → 生成 loading → 成功（Mock 舞台 + AI 角标 + 回复文字）→ 再次生成并「取消等待」提示。
5. 角色底档：列表含预置 `望月`；新建 `测试角色`（PNG 肖像 + WAV 录音预览）→ 卡片显示「未授权」；进入授权页授权句含 4 位数字 → 录音 3.4s → 提交 → 成功页「已授权音色克隆」。
6. 通行票：已用票 `SL-MUSE-USED-2XQ8-M4RN` 预览报「你已经激活过这张通行票。」；有效潮汐票预览→确认→激活成功页。
7. 个人中心显示 Tide Pass 资格；设置页 `/settings/appearance` 与主题切换生效。
8. 管理员：普通用户访问 `/admin/models` 显示「需要管理员权限」；退出后管理员登录；将 Mirror 状态改为 `trial`、access_type 改为 `free`，确认弹窗与成功提示/行内徽标更新。
9. 移动端 390×844：首页无横向溢出；Studio 无横向溢出、无整页滚动、舞台高度 228.75px / 844px ≈ 27.1%（≤40%）、下拉输入字号 `16px`、麦克风热区 ≥44×44。

### 5.4 截图清单（`frontend/reports/screenshots/`，本地生成，未入库）

> 根目录 `.gitignore` 包含 `*.jpg`，因此截图只在工作区保留供审查查看，不进入 git；运行 `scripts/m0_smoke.py` 可完整复现。

`01-home-desktop-light.jpg`、`02-home-desktop-en.jpg`、`03-home-desktop-dark.jpg`、`04-studio-desktop-idle.jpg`、`05-studio-desktop-conversation.jpg`、`06-studio-turn-mp4.jpg`、`07-personas-list.jpg`、`08-personas-created.jpg`、`09-consent-challenge.jpg`、`10-consent-success.jpg`、`11-redeem-preview.jpg`、`12-redeem-success.jpg`、`13-account.jpg`、`14-settings-appearance-dark.jpg`、`15-admin-models.jpg`、`16-admin-models-updated.jpg`、`17-home-mobile-light.jpg`、`18-studio-mobile.jpg`。

## 6. 移动端硬约束落实（对应 PRD Ch3.3）

- `100dvh`：页面 `min-height:100dvh`；Studio `.app-viewport` 使用 `--app-height`（`useViewportHeight` 监听 `visualViewport.resize/scroll` + `window.resize/orientationchange`）。
- 安全区：`safe-top` 使用 `env(safe-area-inset-top)`；底部控制条/抽屉 `safe-bottom` 使用 `calc(12px + env(safe-area-inset-bottom))`。
- `playsinline`：MP4 `<video>` 使用 `playsInline` + ref 设置 `webkit-playsinline="true"`。
- 输入字号：`.field` 恒 16px；Studio/Admin 下拉显式 `text-base sm:text-sm`，冒烟实测移动端计算样式 16px。
- 热区：`.btn` / `.btn-icon` / 分段选项 / Tab / 开关行均 ≥44px 高（桌面 `.btn-icon` 40px，触屏路径保持 44px）；相邻图标间距 ≥8px。
- 录音回声：`getUserMedia({ audio: { echoCancellation:true, noiseSuppression:true, autoGainControl:true } })`；开始录音前统一 `pause()` 所有 `<audio>/<video>`；Studio 开始新一轮语音前先中断正在流式输出的回复。
- 横滑：五 Tab 容器 `touch-action: pan-x` + `scroll-snap-type: x mandatory`，右侧渐隐遮罩；`body { overflow-x: clip }`，冒烟验证 390px 无横向溢出。
- 后台移动端：表格在 `<768px` 改为卡片列表，避免整页横向滚动。

## 7. 已知限制与后续里程碑

| 项 | 状态 | 计划 |
| --- | --- | --- |
| 实时流真实 PCM 上行采集（AudioWorklet/16k 重采样）与 `0x01` 帧推送 | M0 未接（Mock 录音本地完成闭环；真实 WS 文本事件已封装） | M3 |
| Web Audio 主时钟调度 `0x02` PCM 播放 + `createImageBitmap` 绘制 `0x03` JPEG 到 Canvas + 打断清队列 | 编解码与 PCM 工具已就绪 | M3 |
| 真实后端认证/底档/授权联调、`/models` 准入状态驱动 CTA | Mock 已闭环，API 层已按冻结契约封装 | M1 |
| 真实 `/sessions` + `/turn-mp4` 联调与真实 MP4 播放 | API/取消/超时链路已封装并 Mock 验证 | M2 |
| 通行票/个人中心/系列订阅真实接口 | 契约 v0.1.0 缺失，Mock 按 PRD 实现 | 待契约补充后接入（M1/M4） |
| 访客免登录体验与首次知情同意弹窗 | 当前 `/muse` 需登录（与契约 `POST /sessions` 登录态一致） | M4 |
| 主 bundle 代码分割 | 560 kB 警告（gzip 162 kB），非阻塞 | 后续优化 |

## 8. 结论

M0 交付物齐备：`frontend/` 可 `npm install && npm run build && npm run test`，Mock 模式 18 张截图流程可复现，已按冻结契约 v0.1.0（commit `57e0192`）修正三处列表 `items` 解包、`ModelSummary` 字段、`AuthResponse` 过期字段及全部相关类型/错误码/WS 校验。请 Muse-PR 审查（`reviews/` 报告），待 `APPROVE` 后报 Muse-captain 验收。
