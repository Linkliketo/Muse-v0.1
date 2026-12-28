# MUSE-M4 交付报告：M4 完整度、PR 修复、MUSE-M4-06 浮雕/淡彩、MUSE-M4-07 §8 范围与按压

- 任务：`MUSE-M4-02`（M4 主线）+ `MUSE-M4-05`（五系列全部上线公开）+ M4 PR 修复（2 个 P1 + P2）+ `MUSE-M4-06`（软质压膜浮雕、§7 淡彩、全站页脚署名）+ `MUSE-M4-07`（§8 浮雕作用范围与移动端按压）
- 负责角色：Muse-front
- 修改范围：仅 `frontend/`（未触碰 `backend/`、`gpu_workers/`、`contracts/`、`article/`、根配置）
- 契约基线：`contracts/openapi.yaml` v0.2.0（captain 冻结，commit `c7bcc63`）
- 设计基线：`docs/design/soft-emboss-design.md` §1–6（软质压膜浮雕）+ §7（2026-12-27 用户第二轮颜色反馈，优先级最高）+ §8（2026-12-27 用户第三轮反馈：浮雕作用范围与移动端按压，优先级最高）
- 真实后端：`127.0.0.1:8000`（Muse-back M4 commit `752066f`，健康检查 ok）+ 前端 `5173`（`VITE_USE_MOCK=false`）
- 状态：M4 页面、真实 API 联调、PR P1/P2 修复、软质压膜浮雕、§7 淡彩、页脚署名、§8 范围/按压整改、Mock/真实回归全部完成

## 1. 交付物

| 交付物 | 路径 | 说明 |
| --- | --- | --- |
| 前端代码 | `frontend/` | M4 功能 + PR 修复 + M4-06 软质压膜浮雕/淡彩/署名 |
| 交付报告 | `frontend/reports/M4-front.md` | 本文件 |
| README | `frontend/README.md` | 路由、接口、设计规范、冒烟命令更新 |
| Mock 冒烟 | `frontend/scripts/m4_smoke.py` | 五系列公开、淡彩胶囊、无 AI 腔、订阅、通行票弹窗、管理端批次/CSV、页脚署名、移动端 |
| 浮雕/淡彩 QA | `frontend/scripts/soft_emboss_screens.py` | 390×844 浅/深色全页面截图 + 控件无边框/无毛玻璃/多层浮雕阴影/凹陷输入/柔光环/对比度/触控热区/页脚署名断言 |
| 真实联调 | `frontend/scripts/m4_live_smoke.py` | 真实 8000 + 5173 的 M4 全链路（含潮汐/涌浪票、`quota_config.max_concurrency`、`status=unused`） |
| M1/M0 回归 | `frontend/scripts/m0_smoke.py`、`m1_live_smoke.py` | 已同步 v0.2.0 字段与 5 系列公开数据 |
| 截图 | `frontend/reports/screenshots/m4-*.jpg`、`m4-live-*.jpg`、`m4-emboss-*.jpg` | 本地生成（根 `.gitignore` 忽略 `*.jpg`，不入库，可由脚本复现） |

## 2. M4 功能完成情况

### 2.1 全系列上线公开（MUSE-M4-05）

- 首页五系列 Tab（Mirror / Muse / Mind / Sense / World）均展示系列卡片与模型卡：`已上线 · 体验开放` + `Free · 免费体验` +「立即体验」；不再出现「即将推出 / coming soon / 正在准备中」占位。
- 模型数据以后端 `GET /api/v1/models` 的 5 条 `model_versions` 为准（当前：`mirror-rivus/muse-rivus/mind-rivus/sense-rivus/world-rivus`，均 `released` + `free` + `can_use_now=true`，Muse 非 mock、其余 mock）。Mock 数据同步为 5 条 released/free 记录。
- `/models` 未登录可公开获取（API client 在无 token 时不带 Authorization）；门户/系列页公开浏览；`/muse` 工作台仍由 `ProtectedRoute` 要求登录（未登录跳 `/login?redirect=...`）；模型未接入时工作台显示「模型服务待接入 / 高算力服务暂未上线」，不伪造结果。
- 系列详情页 `/models/:series` 始终提供上线通知订阅表单（`POST /series/{slug}/subscribe`，body `{ email, locale }`），全部五系列均可订阅；系列标签使用 PRD 五色马卡龙淡彩胶囊（`SeriesChip`）。

### 2.2 通行票 `/redeem`（契约 v0.2.0）

- 输入 → `POST /passes/preview`（`PassPlainRequest { pass_plain }`）→ **确认弹窗 Modal** 展示适用模型名（`applicable_models.name_zh/name_en`）、票种、时长、额度、并发，不展示批次/备注/人数。
- 确认激活：每次确认生成 UUID `Idempotency-Key`（`crypto.randomUUID`，不可用时使用 `crypto.getRandomValues` 生成合规 UUID v4），网络重试复用；请求中按钮 loading 置灰防双击；成功展示资格有效期；同键重放由后端返回 `is_replayed=true`。
- 错误本地化映射：`PASS_LOGIN_REQUIRED`、`PASS_NOT_FOUND`、`PASS_ALREADY_REDEEMED`、`PASS_EXPIRED`、`PASS_EXHAUSTED`、`PASS_REVOKED`、`AUTH_RATE_LIMITED`、`AUTH_FORBIDDEN` 等；`RESOURCE_NOT_FOUND` / HTTP 404 也映射为 `PASS_NOT_FOUND`。
- `?pass=...` 登录/注册回跳接力保留（`safeRedirect` 校验站内路径），预览前不自动激活。
- 文案规范：通行票相关界面不出现“码”字；统一「通行票 / 输入通行票 / 潮汐票 / 涌浪票」；号码等宽 `JetBrains Mono`；16 位无连字符自动补 `SL-MUSE-XXXX-XXXX-XXXX`。

### 2.3 个人中心 `/account`（契约 v0.2.0）

- 对接 `GET /account/summary`：身份卡（昵称/邮箱/角色/加入时间/编辑资料）、独立资格卡（票种、范围、每日额度、并发、有效期、状态、来源脱敏通行票、剩余天数）、今日用量（`usage_today.usage_date / turns_used / video_seconds_used`）、模型可用状态列表（`models` 的 access/status）。
- 与 `/settings` 完全分离；手机端单列卡片布局。

### 2.4 设置中心 `/settings`

- 语言 zh-CN / en-US、主题 浅色/深色/跟随系统 持久化；新增「登录会话」卡片与「退出登录」按钮（清除本地会话并回到首页）；与 `/account` 独立；开关改为 `.soft-switch` 压膜形态。

### 2.5 管理后台 `/admin/models` 与 `/admin/passes`

- 新增 `AdminNav` 顶部胶囊导航（模型管理 / 通行票管理），仅 admin 路由可见，非 admin 显示 403 卡片。
- `/admin/models`：列表展示系列、名称、版本、状态、`access_type`、`is_guest_allowed`、`is_download_allowed`；支持上下线状态（二次确认）、`access_type` 切换（二次确认 + 访客免登录勾选）、`is_guest_allowed`、`is_download_allowed` 开关；PATCH 携带 `reason` 写入审计；保存后重新 `GET /admin/models` 刷新列表并显示结果提示；错误码本地化。
- `/admin/passes`（最小完整实现）：
  - 两个入口「生成涌浪票（标准限期限量）」「生成潮汐票（限时免费畅行）」。
  - 表单：批次名称/备注、授权范围（restricted 默认选择系列，至少一个目标；unrestricted 必须清空目标；restricted 选择 `model:` 目标时展示可选模型 key 胶囊）、生成数量 1–5000、每张可激活人数 1–100、有效时长 1–8760、可选兑换截止时间（须晚于当前）、每日额度/视频秒数/并发上限（`quota_config` 必填三字段，`max_concurrency` 1–10）、是否允许灰度；校验规则与 v0.2.0 对齐，错误本地化。
  - 生成后弹窗：展示 `AdminPassGenerationResponse.batch` 摘要与 `passes` 一次性 `pass_plain` / `masked_pass` / `invite_url`；支持复制邀请链接、CSV 下载（UTF-8 BOM，含完整明文与邀请链接；以 `= + - @`、Tab、CR 开头的单元格前加 `'` 防公式注入）；关闭后列表仅展示 `masked_pass`（从不回显明文）。
  - 列表：脱敏通行票（支持 3 段/4 段掩码，如 `SL-MUSE-****-****-M4RN`）、批次名、票种、范围、时长/额度、激活/上限、状态、创建时间；状态筛选 `全部 / 未使用 / 部分激活 / 已用完 / 已过期 / 已作废`（契约 `unused | partial | used | expired | revoked`）；移动端改为卡片；桌面/移动端均不出现“码”字。

### 2.6 AI 生成标识、非商业声明与下载控制

- 全局页脚与门户 Hero 标注「非商业科研预览（Non-commercial research preview）」；工作台固定「AI 生成」角标、非商业声明与“暂不支持下载”提示；Mock/真实生成结果气泡带「AI 生成」标识。
- 工作台读取 `GET /models` 的 `is_download_allowed`：为 `false` 时隐藏下载按钮并显示「暂不支持下载」；为 `true` 且非 Mock 视频时显示「下载视频」链接（媒体 URL 自动 `withMediaToken`）。Mock 舞台不提供下载。
- 契约新增字段已对齐：`ModelSummary/SessionCreated/TurnMp4Response` 的 `is_ai_generated`、`non_commercial_notice` 已进入类型与 Mock 数据。
- 不接入任何支付/充值入口。

### 2.7 M4 PR 修复（2 个 P1 + P2，已全部解决）

| 级别 | Review 问题 | 修复 |
| --- | --- | --- |
| P1-1 | `AdminPassesPage buildRequest` 的 `quota_config` 缺少必填 `max_concurrency`，真实后端返回 422 `body.quota_config.max_concurrency: Field required`（限量票与涌浪票默认额度均受影响） | `types.ts` 的 `QuotaConfig` 改为三字段全必填（`daily_turns`、`daily_video_seconds`、`max_concurrency`）；`AdminPassesPage` 构建请求必带 `max_concurrency`；Mock 数据/校验与测试同步；真实联调生成潮汐票 + 涌浪票均 201 |
| P1-2 | `PassStatus` 写成 `active`，契约枚举为 `unused`；缺少 `adminPasses.status.unused` 文案；筛选发出 `status=active` 被后端 400 | `PassStatus = 'unused' | 'partial' | 'used' | 'revoked' | 'expired'`；新增 `adminPasses.status.unused`（未使用 / Unused）并移除 `status.active`；筛选提交 `status=unused`；Mock 新建票状态 `unused`；测试与真实联调断言 `GET /admin/passes?status=unused -> 200` 且新票出现、已用票排除 |
| P2 | `createIdempotencyKey` 回退分支非 UUID；CSV 公式注入；restricted `model:` 目标无 UI；404 未映射 `PASS_NOT_FOUND`；`max_activations` 文案写 1–50 与契约 1–100 不一致 | 回退使用 `crypto.getRandomValues` 生成 UUID v4（含单测）；CSV 对 `= + - @ \t \r` 开头单元格前置 `'`；restricted 范围加载模型列表并展示 `model:<key>` 可选胶囊；`RESOURCE_NOT_FOUND`/HTTP 404 → `PASS_NOT_FOUND`；文案/校验统一 1–100 |

### 2.8 软质压膜浮雕（MUSE-M4-06，`docs/design/soft-emboss-design.md` §1–6）

- `src/index.css` 重写设计 Token 与组件层：
  - 新增 `--emboss-*` 浅/深主题 Token（表面、阴影深/浅、ring、各曲率渐变、raised/chip/inset/card/float/disabled/ink inset/screen 阴影组合、focus ring），统一光源左上：凸起左上亮/右下暗，凹陷反向。
  - 组件基元：`.soft-raised`、`.soft-inset`、`.soft-flat`、`.soft-chip`、`.soft-choice`、`.soft-float`、`.soft-screen`、`.soft-ink`、`.soft-tab-slot`/`.soft-tab`、`.soft-switch-track`/`.soft-switch-thumb`、`.soft-checkbox`、`.stage-chip`；所有基元强制 `border: 0 !important`、`backdrop-filter: none !important`、`touch-action: manipulation`。
  - `.btn` 改为压膜胶囊（默认凸起、hover 轻微上抬并增强柔和投影、`:active` 平滑转凹陷、禁用低对比近似平面）；`.btn-primary` 墨白胶囊保留；`.btn-primary.is-recording` 采用墨色凹陷反馈。`.field` 改为凹陷井 + 16px 字号 + 聚焦柔光环；`select.field` 使用 SVG 箭头背景。
  - `.chip` 改为更浅一档凸起胶囊；`.glass-card` / `.card-hairline` 重定义为同层压膜表面（无毛玻璃、无边框）。
  - 焦点统一 `:focus-visible { outline: none; box-shadow: var(--emboss-focus-ring); }`（外围柔光环，≥3px）；`prefers-reduced-motion` 关闭位移与过渡；`forced-colors` 保留系统 outline。
  - 移动端 `@media (max-width: 767px)` 将外阴影/模糊缩小约 30–40%，保持光源方向；`.btn`/`.btn-sm`/`.btn-icon` 触控热区 ≥44px。
  - hover 动效全部包在 `@media (hover: hover)`；触摸端依赖即时 `:active`。
- 全站组件/页面替换：`Alert`、`Modal`、`SiteHeader`、`SiteFooter`、`AdminNav`、`ProtectedRoute`、`HomePage`、`SeriesPage`、`LoginPage`、`RegisterPage`、`RedeemPage`、`AccountPage`、`SettingsPage`、`PersonasPage`、`VoiceConsentPage`、`StudioPage`、`AdminModelsPage`、`AdminPassesPage`、`NotFoundPage`。
- 移除所有控件 `border-*` 轮廓（仅保留列表/页眉/页脚结构性 `border-b/t` 极淡 hairline）；移除所有 `backdrop-blur` 与顶栏/抽屉/弹窗背景模糊；所有 `role="switch"`、复选框、分段 Tab 改用统一压膜形态。
- 审计：`src/` 中 `backdrop-filter` 仅剩 `none !important`；`tsx` 中无控件轮廓 `border` 类；无 `shadow-soft` 遗留卡片类（CSS 仅保留兼容 token）。

### 2.9 §7 低饱和淡彩胶囊与全站页脚署名（MUSE-M4-06 增补，优先级最高）

- 覆盖此前“全站墨白单色”的收紧解读；仍禁止 `chip-green/red/amber/rose/lavender` 与高饱和纯绿/纯红。
- `chip-ink` 已删除（无使用残留）；新增 `chip-reject` 仅用于拒绝/不可用：
  - 已下线（archived）、维护中（maintenance）、已用完（used）、已过期、已作废、无权限/被拒绝等 → 墨色（浅色 `#141826` 底白字；深色深墨底 `#eef1f8` 字），不使用红色。
- 新增淡彩胶囊（同色系阴影 + 内高光 + 2–4% 曲率渐变，`--chip-tint-*` 变量）：
  - `chip-tint-cyan`：淡青底 `#E0F8F0` 系 / 中深字 `#2F6B5C`；深色 14% 青底 / 字 `#A6E3D4`。
  - `chip-tint-yellow`：淡黄底 `#FDF0DC` 系 / 中深字 `#7A5A2E`；深色 14% 黄底 / 字 `#F3CFA2`。
  - `chip-tint-pink`：淡粉底 `#FCE5EF` 系 / 中深字 `#8A4A64`；深色 14% 粉底 / 字 `#F4B9D1`。
  - `chip-tint-blue`：淡蓝底 `#E4EEFF` 系 / 中深字 `#3E5A8A`；深色 14% 蓝底 / 字 `#B7CDF8`。
  - `chip-tint-purple`：淡紫底 `#ECE5FD` 系 / 中深字 `#5A4A96`；深色 14% 紫底 / 字 `#C9BCF5`。
- 语义映射（`ModelBadges.tsx` / 各页面）：
  - `已上线 · 体验开放`（`released`）→ 淡青 `chip-tint-cyan`；`Free · 免费体验` → 淡黄 `chip-tint-yellow`；`canary/trial` → 淡蓝；`draft/internal` → 淡紫；`maintenance/archived` → `chip-reject`。
  - 需通行票（`pass`）→ 淡粉；通行票票种：潮汐票 → 淡蓝、涌浪票 → 淡粉；通行票状态：unused → 淡蓝、partial → 淡黄、used/expired/revoked → `chip-reject`。
  - 系列标签 `SeriesChip`：Mirror 淡蓝 / Muse 淡粉 / Mind 淡紫 / Sense 淡青 / World 淡黄（首页系列卡、系列详情页）；系列 Tab 圆点继续使用 PRD 五色。
  - 角色授权已核验 / 通行票生效中 / 实时流已连接 / 对话进行中等正向状态 → 淡青；待核验 → 淡黄。
  - 主按钮（立即体验 / 登录 / 确认激活 / 提交等 CTA）仍为墨白胶囊（浅色墨底白字 / 深色月白底墨字），不做彩色渐变。
- 文字与底色对比度实测（脚本内置 WCAG 相对亮度计算）：浅色 cyan `5.58`、yellow `5.61`、pink `5.42`、blue `5.92`、purple `6.02`；深色对应 `7.21 / 7.03 / 6.42 / 7.46 / 7.07`；`chip-reject` 浅色 `13.81`（实际纯白对比 17.67，脚本按渐变端点计）、深色 `15.26`，全部 ≥ 4.5:1。
- 全站页脚署名（`SiteFooter.tsx`）：
  - 在「Sentiluna · Muse-v0.1 · 非商业科研预览」旁展示淡彩胶囊 `chip chip-tint-pink`。
  - 中文逐字 `CUG刘袁缘课题组`；英文 `CUG Liu Yuanyuan Research Group`；新增 `home.footerAttribution` 双语 key 并在 `translations.test.ts` 断言中文逐字一致。
  - 390×844 浅/深色均可见、可换行、宽度不超出视口；不改变既有「中国地质大学（CUG）课题组」说明。
- 颜色整改第一阶段历史说明（M4 初版曾将全站收紧为墨白单色，包括删除 `chip-green/red/amber/rose/lavender`、Alert 单色、hero `.chip-muse` 柔底等）已被本节 §7 取代；其中「移除旧语义色、hero 不用 `chip-rose`、Alert 不再用红绿、CTA 墨白」等约束继续保留。

### 2.10 MUSE-M4-07：§8 浮雕作用范围与移动端按压整改

- 外层容器全部改平面（`box-shadow: none`，同色系极淡表面，无外阴影/高光/内阴影）：
  - `.glass-card`、`.card-hairline`、`.soft-flat`、`.soft-float`（弹窗/抽屉/下拉/移动菜单）、`.soft-screen`（工作台舞台）、`.soft-ink`（用户气泡/录制徽标）统一为平面同层表面；TSX 中容器/头像/步骤/代码块等 `.soft-inset` 全部替换为 `.soft-flat`（`.soft-inset` 仅保留为输入井材质 CSS，不再包裹内容）。
  - 所有 `soft-tab-slot` 外槽类从 TSX 彻底移除（HomePage Tablist、AdminNav、Settings 侧栏、AdminModels 分段、Personas 音频模式、Studio 模式切换），容器透明无阴影；HomePage `role="tablist"` 容器只保留 `tab-scroll no-scrollbar flex gap-1 overflow-x-auto` 横向滚动与间距。
- 首页系列选择条：未选中 Tab 平面纯文字 + 系列色点（`box-shadow: none`）；选中 Tab 轻微凸起（`--emboss-chip-shadow`）；不做凹槽槽体。
- 移动端/触屏/窄屏基础规则（命中 `(hover: none)`、`(pointer: coarse)` 或 `max-width: 767px`）：
  - 可点按控件（`.btn`、`.soft-tab`、`.soft-choice`、`.soft-raised`、可点击 `.chip`、开关滑钮）默认平面（无凸起阴影）；点按 `:active` 或选中态直接轻微凸起（`140ms`，仅背景明度 + box-shadow，`transform: none`），不经过凹陷态；
  - 输入框/文本域 `.field` 保持默认凹陷材质与 `16px` 字号，不参与按压规则；focus 柔光环两端保留；
  - 移动端 390×844 实测：按钮/Tab/选项默认 `box-shadow: none` → 按住 `:active` 为 outer layer ≥2 的凸起阴影、`transform: none`、过渡 `0.14s` → 松开回平面；无 inset-only 按压态。
- 桌面（`@media (hover: hover) and (pointer: fine) and (min-width: 768px)`）：
  - 按钮/选项默认凸起 → 悬停上移 1px 并增强柔和投影 → 按下平滑转 `--emboss-inset-shadow`（outer layer 0）→ 松开回凸起；选中选项保持凸起；
  - 未选中 Tab 默认平面 → 悬停凸起 → 按下凹陷 → 松开回悬停/选中态；选中 Tab 默认凸起；
  - 所有 hover 规则统一由 `hover:hover + pointer:fine + min-width:768px` 门控，不存在裸 `@media (hover: hover)`；按下过渡 `80ms`，悬停 `200ms`。
- 更新 `scripts/soft_emboss_screens.py`：新增 §8 断言（外层容器 flat、全站无 `soft-tab-slot`、tablist 无槽、未选中 Tab 平面/选中凸起、移动端触屏 `:active` 凸起且过渡 ≤160ms/无位移、桌面鼠标 press inset 回归、输入框凹陷 + focus 柔光环），并产出触屏按压态截图 `m4-emboss-mobile-23-touch-btn-active.jpg`、`m4-emboss-mobile-24-touch-tab-active.jpg`。
### 2.11 文案整改（去 AI 腔）

- `home.demoTitle`：中文「声音直达，表情随声而生」；英文「Voice straight through, expression follows」。
- `admin.forbiddenDesc`：中文「仅管理员可访问管理后台。」；英文「Administrator access is required for the admin area.」。
- 全站 zh/en 排查对举否定句式；`translations.test.ts` 增加正则断言防止回归（`不是…是/而是`、`Not a … —`）。
- 通行票文案无“码”：`translations.test.ts` 断言所有 `redeem.*` 与 `adminPasses.*` 中文 key 不含“码”，并断言「通行票/潮汐票/涌浪票」与英文 Pass/Tide Pass/Swell Pass 存在。



## 3. 契约 v0.2.0 对齐清单

| 端点 / Schema | 前端对齐 |
| --- | --- |
| `GET /models` | 公开（无 token 不带 Authorization）；`ModelSummary` 含 `is_ai_generated`、`non_commercial_notice`；5 系列全部 released/free 显示 |
| `POST /series/{slug}/subscribe` | body `{ email, locale }`；响应 `{ series_slug, email, locale, is_subscribed }`；系列详情常驻表单 |
| `POST /passes/preview` | body `{ pass_plain }`；`PassPreview` 含 `applicable_models`、`quota_config` 可为 null；404/`RESOURCE_NOT_FOUND` → `PASS_NOT_FOUND` |
| `POST /passes/redeem` | 请求头 `Idempotency-Key`（UUID）；响应 `RedeemResult { entitlement: EntitlementSummary, is_replayed }`；同键重放、重复兑换 409 已真实联调 |
| `GET /account/summary` | `{ user, role, entitlements: EntitlementSummary[], usage_today, models }`；页面按此渲染，无自造字段 |
| `GET/PATCH /admin/models/{id}` | `AdminModelPatchRequest` 支持 `reason`；PATCH 后重新拉取列表；支持 `is_download_allowed` |
| `GET/POST /admin/passes`、`GET /admin/passes/batches` | `PassBatchCreateRequest.quota_config` 三字段（`daily_turns`、`daily_video_seconds`、`max_concurrency`）；`PassStatus = unused | partial | used | revoked | expired`；响应 `{ batch, passes }`；列表 `{ items, total }` 仅掩码字段；`status=unused` 真实筛选 200 |
| `SessionCreated` / `TurnMp4Response` | 类型与 Mock 补齐 `is_ai_generated`、`non_commercial_notice` |
| 错误码 | `PASS_LOGIN_REQUIRED` 401、`PASS_NOT_FOUND` 404、`PASS_ALREADY_REDEEMED`/`PASS_EXHAUSTED` 409、`PASS_EXPIRED` 410、`PASS_REVOKED` 403 等按 code 本地化；`PASS_REQUIRED`/`ENTITLEMENT_*`/`QUOTA_EXCEEDED` 已映射 |
| WS 协议 | 未变；`reply.text_delta.is_final`、`reply.done.audio_duration_ms` 等严格必填校验保持 |

## 4. 真实联调证据（backend 8000 + frontend 5173，VITE_USE_MOCK=false）

脚本 `frontend/scripts/m4_live_smoke.py`（管理员凭据从 root `.env` 或 `M4_ADMIN_EMAIL/M4_ADMIN_PASSWORD` 读取，不写入仓库或报告）最新运行输出摘要（`M4 LIVE SMOKE PASSED`）：

```text
backend health: ok
[1] Public portal (5 series released/free) + subscribe + /muse login gate
  POST /series/world/subscribe -> 200
[2] Register user -> GET /account/summary (models + usage_today)
  POST /auth/register -> 201
  GET /account/summary -> 200
[3] Admin login -> PATCH /admin/models download toggle (restored) -> POST /admin/passes
  POST /auth/login (admin) -> 200
  PATCH /admin/models/{id} (download=true) -> 200
  POST /admin/passes -> 201 body bytes: 758
  POST /admin/passes (swell) -> 201
  GET /admin/passes?status=unused -> 200
[4] User redeem: preview -> modal -> redeem (Idempotency-Key) -> account entitlement
  POST /passes/preview -> 200
  POST /passes/redeem -> 200 idempotency-key present: True
  replay same Idempotency-Key -> 200 is_replayed: True
  redeem same pass with new key -> 409 PASS_ALREADY_REDEEMED
M4 LIVE SMOKE PASSED
```

逐项：
- 未登录门户：5 个系列 Tab 均显示 `Free · 免费体验` + `已上线`，无 Coming soon；Hero Muse 标签为浅柔底且非深玫红；全站无红/绿/琥珀语义 class；状态/开放/Free/系列为淡彩胶囊（`soft_emboss` 脚本断言）。
- 未登录 `/muse` → `/login?redirect=...`；`/models/world` 订阅 200 并显示成功提示。
- 注册新用户 201 → `/account` 调 `/account/summary` 200，展示今日用量与 5 个模型可用状态（淡彩胶囊）；非管理员访问 `/admin/passes` 显示 403。
- 管理员登录 200 → `PATCH /admin/models/{id}` 切换 `is_download_allowed=true` 返回 200，界面刷新显示「允许下载」，随后恢复为 false 并确认「禁止下载」。
- `POST /admin/passes` 生成 1 张潮汐票 201；再生成 1 张涌浪票 201（默认限量 `quota_config` 带齐三字段 `max_concurrency=1`，不再 422）；弹窗一次性明文与 API 响应一致，含 `/redeem?pass=...` 邀请链接；关闭后列表仅掩码、无明文；两票状态均为 `unused`（「未使用」）；`GET /admin/passes?status=unused -> 200` 且仅返回未使用票，包含新生成潮汐/涌浪票、排除已用票。
- 用户 `/redeem`：`POST /passes/preview` 200 → 确认弹窗展示适用模型 + 潮汐票淡蓝胶囊 → `POST /passes/redeem` 200 且请求带 `Idempotency-Key` → 成功页 → `/account` 显示该资格卡（生效中淡青胶囊）。
- API 重放同 `Idempotency-Key` → 200 `is_replayed=true` 且返回原 entitlement；新 UUID 键重复兑换同一张票 → 409 `PASS_ALREADY_REDEEMED`。

真实截图（本地 `reports/screenshots/`，未入库）：`m4-live-01-home.jpg`、`m4-live-02-series-world.jpg`、`m4-live-03-account-new-user.jpg`、`m4-live-04-admin-models.jpg`、`m4-live-05-admin-models-toggled.jpg`、`m4-live-06-admin-passes.jpg`、`m4-live-07-admin-pass-generated.jpg`、`m4-live-08-admin-passes-list.jpg`、`m4-live-09-admin-swell-generated.jpg`、`m4-live-10-admin-passes-unused-filter.jpg`、`m4-live-11-redeem-preview.jpg`、`m4-live-12-redeem-success.jpg`、`m4-live-13-account-entitlement.jpg`。

M4-06 截图（本地 `reports/screenshots/`，`soft_emboss_screens.py` 复现）：
- 桌面：`m4-emboss-desktop-home.jpg`。
- 390×844 浅色：`m4-emboss-mobile-01-home.jpg`、`02-home-tab-mind.jpg`、`04-series-mind.jpg`、`05-login-focus.jpg`、`06-register.jpg`、`07-studio.jpg`、`08-personas.jpg`、`09-persona-form.jpg`、`10-consent.jpg`、`11-redeem.jpg`、`12-redeem-modal.jpg`、`13-account.jpg`、`14-settings.jpg`、`15-admin-models.jpg`、`16-admin-passes.jpg`、`17-admin-pass-modal.jpg`。
- 390×844 深色：`m4-emboss-mobile-18-home-dark.jpg`、`19-account-dark.jpg`、`20-redeem-modal-dark.jpg`、`21-settings-dark.jpg`、`22-admin-passes-dark.jpg`。
- 390×844 触屏按压态：`m4-emboss-mobile-23-touch-btn-active.jpg`（按钮平→凸）、`m4-emboss-mobile-24-touch-tab-active.jpg`（未选中 Tab 平→凸）。
- Mock 回归截图：`m4-01-account.jpg`、`m4-02-home-all-series.jpg` 等原有 `m4_*.jpg` 亦已重新生成。

## 5. 构建与测试结果

### 5.1 `npm test`（Vitest，8 文件 / 35 条）

```text
 Test Files  8 passed (8)
      Tests  35 passed (35)
```

新增/更新：
- `src/lib/pass.test.ts`：通行票格式化/幂等键生成（含 `crypto.getRandomValues` 回退 UUID v4 断言）/明文格式与字符集/CSV（BOM、表头、转义、公式注入防护、掩码）。
- `src/lib/mock/m4.test.ts`：preview→redeem→同键重放→重复兑换；过期/作废/不存在/已用错误码；新建票 `unused`；`status=unused` 筛选；`quota_config.max_concurrency` 缺失被拒、涌浪默认三字段；非管理员管理端 403；管理员模型 PATCH 与刷新；批次校验规则。
- `src/lib/auth/permissions.test.ts`：仅 admin 可进入管理端。
- `src/lib/i18n/translations.test.ts`（9 条）：双语 key/占位符/空文案；通行票文案无“码”；「未使用 / Unused」与 `active` 移除；页脚署名中文逐字 `CUG刘袁缘课题组`、英文 `CUG Liu Yuanyuan Research Group`；AI 腔对举句防回归。
- 原有 `client.test.ts`（6）、`errorText.test.ts`（2）、`protocol.test.ts`（6）、`pcm.test.ts`（4）。

### 5.2 `tsc --noEmit`、`npm run build` 与 clean build

- `npx tsc --noEmit`：零报错。
- `npm run build`：通过；产物 `dist/assets/index-DKYmdc9W.js`（约 569 kB，gzip 约 167 kB）、`dist/assets/index-v30qUxfl.css`（约 64 kB）；仅 Vite >500 kB 体积提示（非错误）。
- 临时移走 `.env.local` 的 clean build（`VITE_USE_MOCK` 缺省 false）：`has /api/v1`、`NO mock demo email`、`NO mock pass`、`NO 127.0.0.1`、`NO 18090/18091`、`has attribution zh` 全部通过；构建产物含 `/api/v1` 与署名中文字符串，不含 Mock 演示邮箱/演示票号与 Worker 端口。

### 5.3 Mock 冒烟与 M4-06 样式 QA

- `scripts/m0_smoke.py`（`npm run dev:mock`）：`M0 SMOKE PASSED`（已适配 5 系列公开、通行票确认弹窗、压膜样式后的 `main .soft-screen` 舞台选择器）。
- `scripts/m4_smoke.py`（`npm run dev:mock`）：`M4 SMOKE PASSED`（五系列公开/淡彩胶囊/页脚署名中英文验证/无 AI 腔/订阅/下载提示/通行票弹窗/账户/设置主题持久化与退出/管理员下载开关/通行票批次校验 + CSV + 脱敏列表/非管理员 403/移动端 390×844 无溢出、16px 输入、44px 热区、弹窗不超宽）。
- `scripts/soft_emboss_screens.py`（`npm run dev:mock`）：`SOFT EMBOSS QA PASSED`；覆盖 390×844 浅/深色截图（含 23/24 触屏按压态）与桌面 home，逐页断言：
  - `.btn/.field/.chip/.soft-*` 与卡片 `border` 全为 `0px`，全页无任何 `backdrop-filter`（无玻璃拟态）；
  - §8：外层容器/卡片/弹窗/列表 `.soft-flat/.glass-card/.card-hairline/.soft-float/.soft-screen/.soft-ink` 全部 `box-shadow: none`；全站无 `soft-tab-slot`；首页 tablist 无槽且 `box-shadow: none`；未选中 Tab 平面、选中 Tab 凸起；触屏上下文 `hover:none`/`pointer:coarse` 为 true（390×844 非 desktop 媒体查询），按钮/Tab/选项默认平面，按住 `:active` outer layer ≥2、非 inset-only、`transform: none`、过渡 `0.14s`（≤160ms），松开回平面；桌面上下文按钮默认凸起→悬停凸起→按下 inset（outer=0）→松开凸起，未选中 Tab 平面→悬停凸起→按下 inset→松开凸起；输入框默认凹陷、聚焦后 `outline: none` + 柔光环；
  - 390×844 无横向溢出；`.btn/.field/switch` 高度 ≥44px；
  - 淡彩胶囊：`已上线` / `Free` / 系列标签浅色与深色均为同色系淡彩渐变 + 同色阴影，非拒绝胶囊无黑底白字；`chip-reject` 浅色白字/深色月白字；对比度均 ≥4.5:1（输出实测值）；
  - 页脚 `CUG刘袁缘课题组` 逐字存在且淡彩胶囊宽度 ≤ 视口宽度，浅/深色均不溢出。

## 6. 说明与待办

- 线上 `sentiluna.linkling.cn` 仍是 M1 旧构建（因此用户当前看到的仍是旧绿色/深玫红、旧 footer）；本次提交后请 captain 用新 `dist/` 部署即可生效（`VITE_API_BASE_URL=/api/v1`、`VITE_WS_BASE_URL=/ws/v1` 同源相对路径）。
- 真实联调会向共享数据库写入测试用户与测试批次（唯一时间戳前缀）；管理员下载开关已还原为 false。
- 脚本 `m4_live_smoke.py` 不包含任何账号密码；读取 root `.env` 的 `BOOTSTRAP_ADMIN_EMAIL/PASSWORD` 或环境变量 `M4_ADMIN_EMAIL/M4_ADMIN_PASSWORD`。
- M2/M3 真实 `turn-mp4` 与实时 WS 音画仍未接入；工作台继续显示「模型服务待接入 / 高算力服务暂未上线」，不伪造结果；所有五系列卡片进入 `/muse` 仍走登录/权限逻辑。
- 截图因根 `.gitignore` 忽略 `*.jpg` 仅保留在工作区，可分别通过 `scripts/m4_smoke.py`、`scripts/m4_live_smoke.py` 与 `scripts/soft_emboss_screens.py` 复现。
