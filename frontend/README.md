# Sentiluna Web Frontend

Sentiluna 模型门户与 Muse 语音直通数字人体验平台的 React 前端。

- M0：工程骨架、主题/i18n、全部 P0 页面与 Mock 流程、WS 帧/消息协议封装（已验收）
- M1：门户模型列表、登录/注册/401 自动 refresh、角色底档上传与管理、音色授权朗读核验已接通真实 FastAPI 后端；工作台默认不显示离线横幅，仅在真实调用返回模型不可用/5xx/网络失败后显示「模型服务暂不可用，请稍后重试」，不伪造结果
- M4：契约 v0.2.0 全部页面接通真实 API（通行票预览/激活、个人中心、系列订阅、管理端模型/通行票批次、AI 生成与非商业声明、下载控制）；五系列全部公开可浏览；全站控件采用软质压膜浮雕（Soft-Laminated Emboss）风格，仅「重要信息提示 + 可点按控件」带浮雕，外层容器/卡片/弹窗/分段外框全部平面；移动端按压为平→凸（无凹陷），桌面保留凸→悬停轻抬→按下凹陷；状态/开放/Free/系列标签采用 §7 低饱和淡彩胶囊，仅拒绝/不可用状态使用墨色；清理 AI 腔对举文案；全站页脚署名「CUG刘袁缘课题组」
- M6：Sentiluna 平台化——站点 title/页眉页脚品牌统一为 Sentiluna（不再使用 Sentiluna · Muse-v0.1）；新增受保护路由 `/studio/:series`，`ModelAction`「立即体验」按模型 `series_slug` 跳 `/studio/<series>`，`/muse` 兼容重定向到 `/studio/muse`（保留 query/hash），`/muse/personas*` 保留；Studio 经 `GET /models` 匹配该系列 `model_version_id` 并在 `POST /sessions` 携带；非 Muse 系列（mock/占位模型）显示「该系列模型待接入」占位，不串到 Muse 且不伪造结果；按钮按 §9 只保留凸起（默认/未选中）与凹陷（按下/选中）两态，取消 hover 位移/形态变化；§11 hover 仅鼠标设备生效：控件整体平滑变亮约 3–5%（亮度 1.03/1.04 + 160ms filter 过渡），无 sheen/流动光斑/keyframes/伪元素层，不位移、不改凹凸形态，触屏不触发；§12 外阴影全包对称：凸起控件使用居中全向柔光（`0 0 6px ambient-1`、`0 0 16px ambient-2` + 极小 `0 2px 4px`），四边均有可见阴影、无单侧偏移；凹陷控件内阴影居中+双向包裹四周完整
- M9-01：① 实时半双工上行门闸：客户端静音 ≥700ms 进入等待、≥1000ms 或收到 `reply.start` 后丢弃麦克风帧（清 VAD 累计）；`reply.done` 后等待播放缓冲排空（`waitForDrained`）再延迟 350ms 自动恢复监听；`reply.interrupted`/错误/停止麦克风解除门闸；开始监听前调用 `playback.silence()` 确保播放端无声；麦克风约束保持 echoCancellation/noiseSuppression/autoGainControl。② 连续平滑音频播放：`RealtimePlayback` 改用 `AudioWorkletProcessor` 连续环形缓冲（`sentiluna-pcm-player`，ScriptProcessor 1输入+静音 ConstantSource 回退，非16k AudioContext 自动重采样），PCM 帧持续入队，不再每 20ms 建源、不因小迟到 `stopAllAudio` 硬切；初始预缓冲/lead 900ms（worklet 等 ring≥900ms 才开播），underrun 自动 +150ms 至上限 1400ms（可配），12ms fade-in，稳定每 2.5s 回落 50ms 至下限 900ms；视频沿用音频主时钟（underrun gap 自动平移时钟）；记录 `underrunCount`/`maxBufferLagMs`/`lateAudioFrames`/`pushedAudioFrames`；`waitForDrained()` 供半双工门闸判断尾音排空。`m3_realtime_smoke` 新增半双工流程（reply 期间无 0x01、done 后恢复）与成簇滞后断言（全部样本入队、无 reset/hard-stop、underrun 后 config=800ms）。
- M7-03：① 实时播放抗成簇/滞后网络：默认 jitter lead 350ms（M8 公网突发 p95≈140ms/max≈420ms 统计后由 160ms 上调）；音频迟到不再整片丢弃，而是停止重叠旧源、重锚定音频主时钟（now+30ms）并立即排程；视频队列保留 `staleNewest` 且无新鲜到期帧时仍绘制最新到达帧，未锚定/音频挂起时立即显示最新帧；`createImageBitmap` 失败回退 Image 解码；`ctx.resume()` 不阻塞时钟锚定。新增 `m3_realtime_smoke.py` 成簇滞后场景（先红帧→等待 900ms→整簇蓝帧迟到→画布更新为蓝帧）、真实桥帧回放验证（512×512 人像帧，base ts=8612，10s 等待态，canvas 中心/四角像素正确）。② 新增 `HelpTip`（小圆形 ? 按钮：桌面 32px、移动 44px；hover/focus/tap 显示、Escape/点外关闭；portal 固定定位 soft-chip tooltip），将 Studio 技术小字/非商业/下载/模式/麦克风/空态说明、首页 demo 提示、系列页模型技术信息、footer 免责声明、角色底档/授权/通行票/登录提示全部收进单 ? 入口，页面删除常驻小字。③ 音色文案中性化：已授权音色克隆→参考录音已授权，克隆音色语音→参考录音，说明中如实写明当前引擎使用默认合成音色、参考录音仅用于授权核验与多模态理解；保留授权流程/API 字段；中英文同步。
- M6-05：全站浮雕阴影不被裁剪与控件间距（§13）——顶部语言/主题/头像按钮组 gap 12–16px；用户下拉菜单容器 `overflow: visible`、padding 16px、菜单项间距 10px、圆角背景不裁切；移动端头部菜单面板 padding 16–20px、菜单项 gap 12px；首页系列 Tab/设置 Tab/管理端导航/申请筛选横向滚动容器 `px-4 py-4` 且 gap 12px，去掉外层溢出裁剪；卡片装饰光斑移入独立 `overflow-hidden` 背景层，内容层不再 overflow-hidden；工作台模式胶囊/底部操作组/模态按钮组 gap 12–16px；`soft_emboss_screens.py` 新增 §13 间距/内边距/无裁剪断言与桌面用户菜单、移动端菜单截图。
- M3-02：实时语音直通（`delivery_type='realtime_stream'`）前端完成——同源 WS `/ws/v1/sessions/{id}?token=`；麦克风 16 kHz 单声道 PCM（640B/20ms）封装 12 字节大端 `0x01` 推流；接收 `0x02` PCM 用 Web Audio 按各帧 `timestamp_ms` 以音频主时钟调度播放，接收 `0x03` JPEG 用 `createImageBitmap` 解码按同一音频时钟绘制 canvas 并丢弃过期/被覆盖帧；处理 `session.ready`/`reply.start`/`reply.text_delta`/`reply.interrupted`/`reply.done`/`error`/`session.pong`；`reply.start` 先于首帧或静音≥700ms 时显示「生成中…」等待态，首帧到达后切「回复中」；打断立即本地静音、清空音频源/视频队列/画布并发送 `session.interrupt{reason:'user_barge_in'}`，等待 `reply.interrupted`；离开页面/路由切换关闭 WS、停止麦克风轨道、关闭 AudioContext；`session.ready` 后断线不再自动重连同一已关闭 session（回退提示重新连接/新建），连接建立前允许重连；`connectRealtime` 带 in-flight 互斥防止快速双击创建两个 session；保留 turn_mp4 降级，WS/实时连接失败（404/close/503/MODEL_UNAVAILABLE）显示回退提示与切换按钮，不显示误导性模型离线错误。
- M5：按冻结契约 v0.3.0 完成 4 位邮箱验证码注册（60 秒倒计时）、找回密码、教育资格通行票申请与我的申请、个人中心被发放通行票（账户模式明文 + 去激活、邮箱模式发送状态）、管理端 `/admin/pass-applications` 审核（选择 unused 票 + email/account 发放方式 + 拒绝原因）、全站页脚联系方式（邮箱 `link@cug.edu.cn`、电话 `17857509001`、GitHub `https://github.com/Linkliketo/Muse-v0.1`）
- M2-03：工作台 `turn_mp4` 保底链路支持麦克风录音/上传 -> `POST /sessions` + `POST /sessions/{id}/turn-mp4` -> 播放带音轨 MP4（原生控件、AI 生成标识、非商业声明、`is_download_allowed` 下载控制）；默认不显示离线横幅；真实调用返回 MODEL_UNAVAILABLE/503/网络失败后显示「模型服务暂不可用，请稍后重试」横幅与本地化错误，成功后自动清除，不伪造结果
- 技术栈：React 19 + TypeScript + Vite 8 + Tailwind CSS 4（CSS-first token）+ React Router 7 + Lucide 线性图标
- 主要依赖：`clsx`、`tailwind-merge`、`lucide-react`
- 单元测试：Vitest（API 客户端 refresh 重试、WS 协议帧/消息、PCM 工具、i18n 字典与文案规范、通行票流程/幂等键、管理端鉴权、M4/M5 Mock 契约、验证码倒计时、页脚联系方式）
- 端到端冒烟脚本：`scripts/m0_smoke.py`、`scripts/m4_smoke.py`、`scripts/m5_smoke.py`、`scripts/soft_emboss_screens.py`（Mock）；`scripts/m1_live_smoke.py`、`scripts/m4_live_smoke.py`、`scripts/m5_live_smoke.py`（真实后端）；`scripts/m2_turn_smoke.py`（真实前端模式 + 网络拦截验证 turn_mp4 录音/上传/播放/降级）；`scripts/m3_realtime_smoke.py`（真实前端模式 + 假 WebSocket + 伪麦克风验证实时推流/音画同步/打断/清理/失败回退）；`scripts/m3_live_ws_smoke.py`（真实后端/bridge WS 联调脚本，凭据从环境变量读取）；`m3_realtime_smoke.py` 含成簇滞后网络回归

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
- 模型服务状态：真实模式初始视为未知/在线，不默认显示离线横幅；仅当真实会话/按轮请求返回 MODEL_UNAVAILABLE/QUEUE_BUSY/QUEUE_FULL、5xx 或网络失败后显示「模型服务暂不可用，请稍后重试」，成功后清除，不会产生 Mock 回复或伪造 MP4。
- M4 的 `/passes/preview`、`/passes/redeem`、`/account/summary`、`/series/{slug}/subscribe`、`/admin/models*`、`/admin/passes*` 已按冻结契约 v0.2.0 接通真实后端；M5 新增的 `/auth/email-code`、`/auth/password-reset/request|confirm`（注册必填 `email_code`）、`/pass-applications*`、`/admin/pass-applications*`、`/account/pass-grants` + `AccountSummary.granted_passes` 已按冻结契约 v0.3.0 完成前端类型/API/Mock 与页面，字段与 Muse-back M5 schema 一致；真实 SMTP/stub 验证码 e2e 由 Muse-PR 验证。M2 的 `/sessions/{id}/turn-mp4` 前端录音/上传/播放链路已就绪；真实模型调用失败时工作台显示「模型服务暂不可用，请稍后重试」提示，不伪造结果；实时音画 `/ws/v1/sessions/{id}` 已按冻结 `contracts/ws-protocol.md` v0.1.0 完成前端实现，并通过 `m3_realtime_smoke.py` 假 WS + 伪麦克风全流程验证；真实 WS 联调脚本 `m3_live_ws_smoke.py` 已提供（需真实 bridge 在线时执行）。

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
| `/models/:series` | 系列详情页 | 公开 | 已接通；`POST /series/{slug}/subscribe` 真实上线通知订阅 |
| `/login`、`/register` | 登录 / 注册 | 访客 | 已接通；注册需 4 位邮箱验证码（`/auth/email-code` + 60 秒倒计时）；支持站内 `redirect` 安全回跳与 `?pass=` 参数接力 |
| `/forgot-password` | 找回密码 | 访客 | 已接通（契约 v0.3.0）：`POST /auth/password-reset/request` 统一提示 → 4 位验证码 + 新密码 → `POST /auth/password-reset/confirm` → 跳登录并提示 |
| `/studio/:series` | 多系列 Studio 工作台 | 登录 | `GET /models` 匹配该系列 model_version，`POST /sessions` 传 `model_version_id`；Muse 为语音直通工作台；非 Muse 占位模型显示「{series} 系列模型待接入」，不伪造结果、不串系列 |
| `/muse` | 兼容重定向 | — | 重定向到 `/studio/muse`（保留 query/hash）；未登录由 `/studio/muse` 的 ProtectedRoute 跳登录 |
| `/muse/personas` | 角色底档管理 | 登录 | 已接通（multipart 上传、预览 media token、删除级联） |
| `/muse/personas/:id/consent` | 音色授权朗读 | 登录 | 已接通（随机授权句 + 4 位数字等宽高亮 + 有效期倒计时 + 录音转 WAV + 校验结果） |
| `/redeem` | 通行票兑换 | 登录 | 已接通 v0.2.0：预览确认弹窗 → 幂等激活；文案统一通行票/潮汐票/涌浪票；页面提供「申请通行票」入口 |
| `/apply-pass` | 教育资格通行票申请 | 登录 | 已接通 v0.3.0：联系邮箱/姓名/单位/院系/身份/教育资格/申请说明/意向系列多选 → `POST /pass-applications`；提交后展示审核中与 `GET /pass-applications/me` 我的申请（含审核备注） |
| `/account` | 个人中心 | 登录 | 已接通 `GET /account/summary`（身份/资格卡/今日用量/模型可用状态）+ `granted_passes` / `GET /account/pass-grants`（账户模式未激活明文 + 去激活调 `/passes/redeem`；邮箱模式展示发送状态）+ 我的申请与审核结果 |
| `/settings`、`/settings/:tab` | 设置中心 | 登录 | 外观/语言/偏好持久化 + 退出登录（与 `/account` 分离） |
| `/admin`、`/admin/models` | 管理后台模型管理 | `admin` | 已接通 `GET/PATCH /admin/models*`：上下线、access_type、is_guest_allowed、is_download_allowed（保存后刷新列表） |
| `/admin/passes` | 管理后台通行票管理 | `admin` | 已接通 `GET/POST /admin/passes`、`GET /admin/passes/batches`：潮汐/涌浪批次校验、一次性明文/邀请链接、CSV 下载、脱敏列表 |
| `/admin/pass-applications` | 管理后台通行票申请审核 | `admin` | 已接通 v0.3.0：`GET /admin/pass-applications?status=`；通过弹窗从 `GET /admin/passes?status=unused` 选票 + `delivery_mode` email/account + 备注 → `approve`；拒绝填原因 → `reject`；非 admin 403 |
| `*` | 404 | 公开 | — |

## 目录结构（frontend/）

```text
frontend/
├─ index.html                  # 主题预读（防闪烁）、favicon、viewport-fit=cover
├─ vite.config.ts              # 5173 端口 + /api、/ws 代理到 127.0.0.1:8000
├─ .env.example                # VITE_USE_MOCK=false + VITE_API_BASE_URL/WS（同源相对路径）
├─ scripts/
│  ├─ m0_smoke.py              # Mock 全流程 + 移动端约束断言
│  ├─ m1_live_smoke.py         # 真实后端 M1 联调（注册/门户/底档/refresh/授权 ASR/登录）
│  ├─ m4_smoke.py              # M4 页面/颜色/文案/管理端/通行票/Mock 联调
│  ├─ m4_live_smoke.py         # 真实后端 v0.2.0 联调（5 系列/订阅/账户/管理端/通行票闭环）
│  ├─ m5_smoke.py              # M5 Mock 全流程（验证码/找回密码/申请/审核/account 发放/页脚联系方式）
│  ├─ m5_live_smoke.py         # M5 真实后端 v0.3.0 API 联调（申请/审核/account|email 发放/去激活/拒绝/403）
│  ├─ m2_turn_smoke.py         # M2-03 turn_mp4 录音->上传->MP4 播放 + AI/非商用/下载控制/离线降级
│  ├─ m3_realtime_smoke.py     # M3-02 实时 WS 推流/Web Audio+Canvas 同步/打断/清理/失败回退
│  ├─ m3_live_ws_smoke.py      # 真实后端+bridge WS 联调（凭据仅从环境变量读取）
│  └─ soft_emboss_screens.py   # M4/M5/M6 浮雕/淡彩/两态 §9/hover §10 + 390×844 浅/深色截图与样式断言
├─ reports/
│  ├─ M0-front.md / M1-front.md / M4-front.md
│  └─ screenshots/             # 本地生成（根 .gitignore 忽略 *.jpg，可脚本复现）
└─ src/
   ├─ main.tsx / App.tsx       # Provider 装配、路由与布局（/studio/:series 全屏工作台；/muse → /studio/muse）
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

> 契约 v0.4.0（冻结）：M2 `/sessions/{id}/turn-mp4` 与 M3 `/ws/v1/sessions/{id}` 前端均已实现；`/sessions` 支持 `model_version_id`；M3 实时流处理 `session.ready`/`reply.*`/`error`/`session.pong` 与 `0x01/0x02/0x03` 二进制帧，真实 bridge 不可用或 WS 关闭时显示清晰回退提示并保留 turn_mp4。

## M5 契约 v0.3.0 对齐（冻结）

- 认证：`POST /auth/email-code`（`{email, purpose: register|password_reset}` -> `{is_sent: true, expires_in_seconds: 600}`，4 位码 1000–9999、10 分钟 TTL、60 秒发送间隔）；`POST /auth/register` 必填 `email_code`；`POST /auth/password-reset/request`（`{email}` -> 统一 `EmailCodeSentResponse`）；`POST /auth/password-reset/confirm`（`{email, code, new_password}` -> `{is_reset: true}`）。
- 申请：`POST /pass-applications`（`{contact_email, real_name, organization, department, identity_type, education_info, reason, requested_series?}` -> 201 `PassApplication`, `status=pending`；重复 pending 409 `PASS_APPLICATION_PENDING`）；`GET /pass-applications/me` -> `{items: PassApplication[]}`。
- 审核：`GET /admin/pass-applications?status=pending|approved|rejected` -> `{items: PassApplicationAdmin[]}`（含 `user_email/user_nickname`）；`POST /admin/pass-applications/{id}/approve`（`{pass_id, delivery_mode: email|account, note?}` -> `PassGrant`，不含明文）；`POST /admin/pass-applications/{id}/reject`（`{reason}` -> `PassApplication`，`review_note=reason`）。
- 个人中心：`GET /account/summary.granted_passes` 与 `GET /account/pass-grants` -> `{items: AccountPassGrant[]}`；`pass_plain` 仅 `delivery_mode=account && status=unclaimed` 时非 null；状态 `unclaimed|claimed|expired|revoked`；账户模式去激活调用既有 `POST /passes/redeem`（UUID `Idempotency-Key`）。
- Session 路由：`POST /sessions` 新增可选 `model_version_id`（省略/null 默认 Muse voice_direct）；`GET /models` 按 `series_slug` 匹配；非 Muse mock/占位模型显示待接入占位，不调用会话接口。
- 新错误码本地化：`AUTH_CODE_INVALID`、`AUTH_CODE_EXPIRED`、`EMAIL_SEND_FAILED`、`PASS_APPLICATION_PENDING`、`PASS_APPLICATION_NOT_PENDING`、`PASS_GRANT_UNAVAILABLE`（zh-CN / en-US 均覆盖；`AUTH_RATE_LIMITED` 复用既有 `errors.rateLimited`）。
- 安全：前端只调用同源 `/api/v1/auth/email-code` 与 `/api/v1/auth/password-reset/*`；不包含、不读取、不提交任何 SMTP 授权码/密码或服务器密钥。

### M5 冒烟与 390×844 QA

```bash
# Mock UI 全流程（注册验证码 -> 申请 -> 管理员审核 -> 账户去激活 -> 找回密码 -> 页脚）
python <webapp-testing>/scripts/with_server.py --server "npm run dev:mock" --port 5173 -- python scripts/m5_smoke.py

# 真实后端 API 全链路（凭据仅从环境变量读取）
M5_USER_EMAIL=... M5_USER_PASSWORD=... M5_ADMIN_EMAIL=... M5_ADMIN_PASSWORD=... python scripts/m5_live_smoke.py

# 390×844 浅/深色截图与样式 QA（含 M5 页面与页脚联系方式）
python <webapp-testing>/scripts/with_server.py --server "npm run dev:mock" --port 5173 -- python scripts/soft_emboss_screens.py
```

## 移动端竖屏与可访问性

- 根容器 `100dvh`；Studio 用 `visualViewport` 同步 `--app-height`，软键盘弹起时底栏贴键盘上方。
- 顶栏 `env(safe-area-inset-top)`、底部控制区 `calc(12px + env(safe-area-inset-bottom))`。
- `<video>` 使用 `playsInline` 并由 ref 设置 `webkit-playsinline` 属性。
- 全局输入控件字号 16px（`text-base sm:text-sm` 保证移动端不下缩到 14px），防 iOS 聚焦放大。
- 可点击按钮/图标热区 ≥44×44 CSS px；横滑 Tab `touch-action: pan-x` + `scroll-snap`。
- 录音前暂停所有正在播放的音频/视频；`getUserMedia` 开启 `echoCancellation / noiseSuppression / autoGainControl`。
- Studio 视频区移动端 `max-height: 34dvh`、桌面 `min(47dvh, 520px)`；固定展示「AI 生成」角标与非商业科研预览声明。
- 动效遵循 `prefers-reduced-motion`；Mood Orb 6–8s 呼吸、≤12px 指针视差、800ms 系列色过渡。

## M4 设计规范：软质压膜浮雕 + §7 淡彩 + 文案（用户反馈整改）

规范来源：`docs/design/soft-emboss-design.md`（§1–6 软质压膜浮雕，§7 淡彩，§8 浮雕作用范围，§9 两态按钮，§11 hover 整体变亮；§9/§11 为最新优先级，§11 覆盖 §10 水流效果及 §8.2 的按压/悬浮形态描述）。

- 控件「软质压膜浮雕」：移除所有控件轮廓 border 与 backdrop-filter（玻璃拟态），改用多层体积阴影（外阴影 + 外高光 + 内阴影/内高光 + 2–4% 曲率渐变），光源固定左上；焦点为外围柔光环（非细描边）；`prefers-reduced-motion` 关闭位移动画、`forced-colors` 保留系统 outline；移动端 390×844 阴影扩散缩小 30–40%，触控热区 ≥44px。
- 组件基元：`.soft-raised`、`.soft-inset`、`.soft-flat`、`.soft-chip`、`.soft-choice`、`.soft-tab`、`.soft-switch*`、`.soft-checkbox`、`.soft-float`、`.soft-screen`、`.soft-ink`、`.stage-chip`；输入/按钮/标签/Tab/开关/复选框改用该体系。
- §8 浮雕作用范围与移动端按压：
  - 浮雕只用于「重要信息提示」（状态/提示胶囊、Alert/Toast、关键标签）与「可点按控件」（按钮、Tab/选项、输入框、开关、复选框）；外层容器/框架一律平面（无外阴影/内阴影/高光）：`.glass-card`、`.card-hairline`、`.soft-flat`、`.soft-float`（弹窗/抽屉/下拉/移动菜单）、`.soft-screen`、`.soft-ink` 均为 `box-shadow: none` 同层表面；`soft-tab-slot` 外槽类已从全部 TSX 移除，分段控件容器为平面透明。
  - 首页系列选择条：`role="tablist"` 容器无 `soft-tab-slot`（平面透明，仅保留横向滚动与间距）；未选中 Tab 为平面纯文字+系列色点，选中 Tab 轻微凸起（chip 阴影）。
  - **§9 两态（覆盖 §8.2 的移动平面/按压描述）**：所有可点按控件（`.btn`、`.soft-tab`、`.soft-choice`、`.soft-raised`、可点击 chip、开关/复选框）仅保留凸起（默认/未选中/松开）与凹陷（`:active`/选中/已切换）两态；切换瞬时（无形态过渡动画、无位移）；Tab/选项未选中凸起、选中保持凹陷；瞬时按钮按下凹陷松开凸起；输入框/文本域/下拉仍为凹陷材质；focus 柔光环保留。
  - **§11 hover（覆盖 §10 水流效果；仅 `@media (hover: hover) and (pointer: fine)`）**：hover 仅让控件整体平滑变亮约 3–5%（浅色 1.03 / 深色 1.04，`filter: brightness(...)` + 160ms 过渡），不位移、不改变凹凸形态；已彻底移除 sheen、径向光斑、`@keyframes emboss-water-drift` 及相关 CSS 变量/伪元素层；触屏不触发 hover；`prefers-reduced-motion` 保留亮度。
  - **§12 外阴影全包对称**：新增 `--emboss-ambient-1/2/3`（浅色 `rgba(20,24,38,.10/.08/.06)`，深色 `rgba(0,0,0,.40/.28/.22)`）；raised/chip/tinted/reject 外阴影改为 `0 0 ...` 居中全向多层 + 极小 `0 1px/2px` 辅助，四边均有柔和阴影且无单侧大偏移；inset 阴影增加居中 `inset 0 0 ...` 与双向内阴影，四周包裹完整；`.stage-chip` 同步全包；移动端按比例缩小仍保持四边对称。
- §7 低饱和淡彩胶囊（`chip-green/red/amber/rose/lavender` 等旧语义色已移除，无高饱和纯绿/纯红）：`已上线 · 体验开放` = 淡青 `chip-tint-cyan`；`Free · 免费体验` = 淡黄 `chip-tint-yellow`；通行票/角色授权/生效中等 = 同色系淡彩；系列标签用 PRD 五色马卡龙（Mirror 蓝 / Muse 粉 / Mind 紫 / Sense 青 / World 黄）；淡彩胶囊使用同色系低透明阴影与内高光，浅/深色文字对比度均 ≥ 4.5:1（脚本实测 5.4–8.1:1）。墨色仅用于拒绝/不可用状态（`chip-reject`：已下线、维护中、已用完、已过期、已作废等）；主 CTA 仍为墨白胶囊（浅色墨底白字 / 深色月白底墨字）。首页 Hero 的 Muse 标签使用 `.chip-muse` 柔底 + 次级文字，不再使用深玫红 `chip-rose`。
- 全站页脚（`SiteFooter`）在「非商业科研预览」声明旁展示署名淡彩胶囊：中文逐字为「CUG刘袁缘课题组」，英文为「CUG Liu Yuanyuan Research Group」；并展示联系方式：`mailto:link@cug.edu.cn`、`tel:17857509001`、`https://github.com/Linkliketo/Muse-v0.1`（新标签页 + `rel="noopener"`）；390×844 下纵向/横向可换行、不溢出。
- M5/M6 新增页面与工作台（注册验证码、找回密码、`/apply-pass`、个人中心被发放通行票/申请、`/admin/pass-applications` 审核、`/studio/:series` 占位）全部沿用 §6/§7/§8/§9/§10：容器/卡片/弹窗平面无浮雕、输入框凹陷+focus 柔光环、按钮/Tab/选项两态（凸起/凹陷）、状态胶囊淡彩（拒绝/不可用 `chip-reject`）、无边框/无毛玻璃。
- 清理“不是…是/而是…”AI 腔：`home.demoTitle` 改为「声音直达，表情随声而生」/「Voice straight through, expression follows」；`admin.forbiddenDesc` 改为「仅管理员可访问管理后台」/「Administrator access is required for the admin area.」；单元测试对 zh/en 文案做正则防回归。
- 通行票相关中文文案不含“码”字：统一「通行票 / 输入通行票 / 潮汐票 / 涌浪票」；列表脱敏字段为「脱敏展示」；英语统一 Pass / Tide Pass / Swell Pass。

## 冒烟测试

需要 Python Playwright（`python -m playwright install chromium`）。使用 webapp-testing 的 `with_server.py` 启动 Vite 后运行。

### Mock 全流程（`scripts/m0_smoke.py`，M1/M4 已扩展）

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

### M4 冒烟测试

```bash
# Mock 全流程：五系列公开/淡彩+浮雕/无 AI 腔/订阅/通行票弹窗/管理员生成批次/CSV/移动端/页脚署名
python <webapp-testing>/scripts/with_server.py --server "npm run dev:mock" --port 5173 -- python scripts/m4_smoke.py

# M4-06 软质压膜浮雕 + §7 淡彩 + 390×844 浅/深色截图与样式断言
python <webapp-testing>/scripts/with_server.py --server "npm run dev:mock" --port 5173 -- python scripts/soft_emboss_screens.py

# 真实后端联调（需 backend 8000 与管理员账号：脚本读取 root .env 的 BOOTSTRAP_ADMIN_* 或环境变量 M4_ADMIN_EMAIL/M4_ADMIN_PASSWORD）
python <webapp-testing>/scripts/with_server.py --server "npm run dev" --port 5173 -- python scripts/m4_live_smoke.py
```

`m4_live_smoke.py` 覆盖：公开 `/models` 5 系列 released/free、`/muse` 未登录仍跳登录、`/series/world/subscribe` 200、注册 201、`/account/summary` 200、管理员登录 200、`PATCH /admin/models/{id}` 下载开关（验证后还原）、`POST /admin/passes` 201（潮汐票 + 涌浪票，含 `quota_config.daily_turns/daily_video_seconds/max_concurrency`、一次性明文/邀请链接/CSV/脱敏列表）、`GET /admin/passes?status=unused` 200 且列表状态为「未使用」、`POST /passes/preview` 200、`POST /passes/redeem` 200（带 UUID `Idempotency-Key`）、同键重放 `is_replayed=true`、新键重复兑换 409 `PASS_ALREADY_REDEEMED`、个人中心资格卡展示、非管理员 `/admin/passes` 403。

`soft_emboss_screens.py` 覆盖（含 §13）：顶部按钮组/首页系列 Tab/设置 Tab/管理端导航与筛选/工作台模式胶囊与底部操作组/模态按钮组 gap ≥12px；下拉菜单与移动端菜单 overflow visible + padding ≥16px + 菜单项间距；滚动容器上下/左右 padding ≥12px；祖先无 overflow hidden/clip 裁切浮雕阴影；桌面用户菜单与移动端菜单截图；390×844 首页/系列页/登录/注册/找回密码/角色底档/授权核验/通行票/确认弹窗/个人中心/设置/管理端/工作台（Muse 与 Mirror/World 待接入占位）/弹窗（浅色与深色）+ 桌面首页，并逐页断言：控件无 border、全页无 backdrop-filter；外层容器/卡片/弹窗/列表全部平面（`box-shadow: none`）且全站无 `soft-tab-slot`；§9 未选中 Tab/选项凸起、选中/按下凹陷，按钮默认凸起→` :active` 凹陷(outer=0)→松开凸起，触控通过 CDP `forcePseudoState('active')` 模拟且无 hover；§11 桌面 hover 仅整体亮度 1.03/1.04 + 160ms filter 过渡、无伪元素/漂移动画/位移/形态阴影变化，`prefers-reduced-motion` 保留亮度，触屏不触发 hover；§12 逐页解析 box-shadow，断言凸起控件至少 2 层居中 `0 0` 外阴影且水平偏移为 0、纵向偏移 ≤2px，inset 控件含居中内阴影 + 正/负向内阴影，四边完整、无单侧偏移残留；输入框默认凹陷 + focus 柔光环；无横向溢出、主要触控目标 ≥44px；淡彩胶囊文字对比度 ≥4.5:1 且非拒绝状态无黑底白字；页脚中文署名/联系方式/品牌标题 `Sentiluna`；产出 `m6-emboss-desktop-hover.jpg`、`m6-emboss-mobile-01-studio-mirror.jpg`、`m6-emboss-mobile-02-studio-world-dark.jpg`。
