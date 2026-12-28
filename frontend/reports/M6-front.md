# MUSE-M6-01 交付报告：Sentiluna 平台化、/studio/:series、按钮两态 §9、hover 光感 §10

- 任务：`MUSE-M6-01`（P0，用户反馈：Sentiluna 平台化 + 按钮两态 + hover 光感）
- 负责角色：Muse-front
- 修改范围：仅 `frontend/`（未触碰 `backend/`、`gpu_workers/`、`contracts/`、`article/`、根配置）
- 契约基线：`contracts/openapi.yaml` v0.4.0（冻结；`POST /sessions` 可选 `model_version_id`，`SessionCreated` 回显；非 Muse mock 模型 503 `MODEL_UNAVAILABLE`）
- 设计基线：`docs/design/soft-emboss-design.md` §1–8 + §9（两态按钮，最新）+ §10（hover 变亮 + 水流光感，最新）+ §7 淡彩

## 1. 交付内容

### 1.1 品牌 Sentiluna（非 Sentiluna-Muse）

- `index.html`：`<title>Sentiluna</title>`；meta description 改为平台级「Sentiluna — 感于万象，映于神情。多系列模型门户与非商业科研预览。」。
- `SiteFooter`：底部品牌行 `Sentiluna · 非商业科研预览`（移除 `Sentiluna · Muse-v0.1`）；保留「CUG刘袁缘课题组」淡彩胶囊与邮箱/电话/GitHub 联系方式。
- 平台级文案：`home.footerDesc` 改为「Sentiluna 模型门户 · 中国地质大学（CUG）课题组 · 非商业科研预览」；导航/页脚/按钮 `Muse 工作台` 改为 `Studio 工作台`（英文 `Studio`）；`studio.title` 按系列动态显示 `{series} 工作台` / `{series} Studio`。
- README 标题更新为 `Sentiluna Web Frontend`；单测中的示例域名同步为 `sentiluna.linkling.cn`。

### 1.2 路由平台化

- 新增受保护路由 `/studio/:series`（`ProtectedRoute` 登录保护，`PublicLayout` 对 `/studio/*` 全屏渲染不含门户页头页脚）。
- `/muse` 兼容重定向：`MuseRedirect` 重定向到 `/studio/muse` 并保留 `?query` 与 `#hash`；未登录时由 `/studio/muse` 的 `ProtectedRoute` 跳 `/login?redirect=%2Fstudio%2Fmuse`。
- `/muse/personas` 与 `/muse/personas/:id/consent` 路径保留（任务允许）；所有 `?persona=` 回工作台链接改为 `/studio/muse?persona=...`。
- `ModelAction`：
  - 可体验模型「立即体验」改为 `Link to={studioPath(model.series_slug)}`（`/studio/mirror`、`/studio/muse`、`/studio/mind`、`/studio/sense`、`/studio/world`），不再全部指向 `/muse`；
  - `required_action='login'` 的登录回跳也使用 `studioLoginPath(model.series_slug)`（`/login?redirect=%2Fstudio%2F<series>`）。
- 全站 `/muse` 普通链接改为 `/studio/muse`：SiteHeader（桌面/移动导航、用户菜单）、SiteFooter、HomePage（Hero CTA / Demo CTA）、AccountPage、RedeemPage、PersonasPage、VoiceConsentPage；`/muse/personas*` 链接保持不变。
- `StudioPage` 按 `:series` 工作：
  - `useParams` 取 `series`，校验 `isSeriesSlug`；无效系列显示「页面不存在」+ 返回首页，不串到 Muse。
  - `GET /models` 拉取后在 `series_slug === :series` 的模型中优先选非 mock/非 `adapter_type=mock` 的版本（当前为 Muse `muse-rivus`）；`downloadAllowed` 取所选系列模型的 `is_download_allowed`。
  - 仅在可用系列的 Studio 渲染并加载角色底档；`POST /sessions`（`realtime_stream` 与 `turn_mp4`）均携带 `model_version_id: selectedModel.id`；`SessionCreateRequest` 类型新增可选 `model_version_id`，`SessionResource` 新增回显字段 `model_version_id`。
  - 非 Muse 系列（`is_mock=true` 或 `adapter_type='mock'`，含 Mirror / Mind / Sense / World 占位模型）进入 `/studio/:series` 显示「{series} 系列模型待接入」占位页：系列 Mood Orb、`SeriesChip` 淡彩、模型名/版本、说明「不提供生成结果，也不会跳转到其他系列」、查看系列详情/返回首页按钮；不渲染录音/生成控件、不调用 `/sessions`、不伪造视频/回复、不借用 Muse 模型。
  - 加载 `/models` 期间显示加载态，避免先闪现 Muse 工作台或误触发会话。
  - `modelServiceOnline` / bridge 不可用逻辑保持不变：真实模式下 Muse 首次成功后清除「模型服务待接入」，失败/502/503 保持离线提示。

### 1.3 按钮两态 §9

- `src/index.css` 控制层重写为统一两态：
  - **凸起（raised）**：默认 / 未选中 / 松开；**凹陷（inset）**：`:active` / 选中 / 已切换。
  - `.btn`（primary/secondary/ghost/danger）默认凸起；按下 `:active` 转凹陷；`btn-primary` 按下使用 ink inset shadow；`btn-primary.is-recording` 为凹陷态；禁用为 flat/disabled 低对比。
  - `.soft-tab`：未选中凸起、选中（`aria-selected/aria-pressed/aria-current`）或按下保持凹陷；`.soft-choice`：未选中凸起、选中或按下保持凹陷；`.soft-raised` 同理；可点击 `button.chip/a.chip` 默认凸起、按下凹陷。
  - 开关：轨道凹陷，滑钮默认凸起、选中/按下凹陷；复选框凹陷井，选中/按下深凹陷。
  - 移除了全部 hover `translateY(-1px)` 位移与 `--emboss-raised-hover-shadow` 悬停增强；控件默认无形态过渡动画（shape-switch 瞬时），仅 hover 的 filter/pseudo opacity 有 160ms 亮度过渡；`transform` 不参与控件状态切换。
  - 输入框/文本域/下拉 `.field` 保持凹陷材质与 focus 柔光环；focus-visible 仍显示外围柔光环（选中/按下状态叠加 inset shadow）。
  - 桌面与 390×844 移动端静态两态一致。

### 1.4 Hover 光感 §10

- 仅在 `@media (hover: hover) and (pointer: fine)` 生效；触屏不触发。
- 仅作用于未按下/未选中的可点击控件（`.btn`、`.soft-tab`、`.soft-choice`、`.soft-raised`、可点击 chip）：
  - 表面亮度：`filter: brightness(var(--emboss-hover-brightness))`（浅色 1.03 / 深色 1.04）+ 淡白 sheen 伪元素（`--emboss-hover-sheen`）；
  - 水流光感：`::before` 三个低对比白色径向光斑（`--emboss-water-1/2/3`），4.2s `ease-in-out` 缓慢漂移，位移约 6–12px（`translate3d`/轻微 scale），`pointer-events:none`，`z-index:-1` 位于内容之下、背景之上；`overflow:hidden` 限定在控件圆角内；
  - 不改凹凸形态、不位移、不增强形态阴影、不使用彩色渐变或强发光；
  - `prefers-reduced-motion: reduce`：关闭漂移动画并隐藏光斑，仅保留亮度/sheen；
  - 选中/按下的凹陷控件不叠加 hover 光感，松手后回到对应两态。

## 2. 测试与验证

### 2.1 静态/单元测试

- `npx tsc --noEmit`：零报错。
- `npm test`：**12 文件 / 45 条通过**。
  - 新增 `src/lib/platform.test.ts`（2 条）：五系列 `/studio/:series` 生成、`studioLoginPath` 编码、缺失/mock/adapter-mock 模型判定为待接入、真实非 mock 模型判定可用。

### 2.2 构建与 clean build

- `npm run build`：通过（仅 Vite >500 kB 体积提示，非错误）。
- clean build（临时移走 `.env.local`，`VITE_USE_MOCK=false`）全部 PASS：
  - `title Sentiluna`（`dist/index.html` 为 `<title>Sentiluna</title>`，无 `Sentiluna · Muse`）；
  - `no Sentiluna Muse footer brand`、`api`、`studio route`、`login redirect studio`、`model_version_id`；
  - `water drift css`、`hover brightness`、`no hover translate -1px`；
  - `no mock`、`no local/worker`（无 demo 数据、无 127.0.0.1/18090/18091）、`contacts`（邮箱/电话/GitHub）；
  - 产物：`dist/assets/index-bPVybQdD.js`（约 641 kB）、`dist/assets/index-bqwRygbT.css`（约 69 kB）。

### 2.3 端到端/视觉 QA

- `scripts/m0_smoke.py`（Mock，已适配 `/studio/muse` 与注册验证码）：`M0 SMOKE PASSED`。
- `scripts/m4_smoke.py`（Mock，已适配 `/studio/muse` 并逐系列断言「立即体验」href=`/studio/<series>`）：`M4 SMOKE PASSED`。
- `scripts/m5_smoke.py`（Mock）：`M5 SMOKE PASSED`。
- `scripts/m2_turn_smoke.py`（真实前端模式 + 网络拦截 + 伪麦克风，`/studio/muse`）：`M2 TURN SMOKE PASSED`，并断言 `POST /sessions` 携带 `model_version_id`。
- `scripts/soft_emboss_screens.py`（Mock）：`SOFT EMBOSS QA PASSED`，新增/更新断言：
  - 文档 `title == Sentiluna`；页脚/页头无 `Sentiluna · Muse-v0.1`、Studio 链接为 `/studio/muse`；
  - `/muse?from=legacy` 重定向到 `/studio/muse?from=legacy`；
  - `/studio/mirror` 与深色 `/studio/world` 显示「{series} 系列模型待接入」，页面不含 Muse 内容、无录音/生成控件、无 video；
  - §9：未选中 Tab/选项凸起（outer≥2）、选中 Tab/选项为 inset（outer=0 且 inset）；按钮默认凸起、` :active` 凹陷、松开回凸起；触屏通过 CDP `CSS.forcePseudoState('active')` 在 `hover:none/pointer:coarse` 上下文中模拟，断言无 hover 光感、无位移、形态切换不过渡 box-shadow/transform；
  - §10：桌面 hover 断言 `filter: brightness(...)`、`::before` `emboss-water-drift` 动画与 opacity 1、`::after` sheen opacity 1、元素 `transform:none`、`box-shadow` 与默认凸起完全一致；`reduced_motion="reduce"` 上下文断言 hover 仍有 `brightness(` 但 `::before` animationName 为 none；
  - §6/§7/§8 原有断言全部保持：无 border/backdrop-filter、容器/卡片/弹窗/列表全平面、无 `soft-tab-slot`、输入框凹陷+focus 柔光环、淡彩对比度≥4.5:1、页脚署名/联系方式、390×844 无横溢、触控热区≥44px；
  - 截图：`m6-emboss-desktop-hover.jpg`（§10 hover 光感）、`m6-emboss-mobile-01-studio-mirror.jpg`、`m6-emboss-mobile-02-studio-world-dark.jpg` + 既有 `m4-emboss-*`/`m5-emboss-*` 浅/深色 390×844 全套。

## 3. 说明

- 后端 M6 已上线并支持 `model_version_id`；非 Muse 占位模型由前端在进入 Studio 时直接展示待接入占位（不发 `/sessions`），后端对占位模型的 503 `MODEL_UNAVAILABLE` 与 canary 的 `can_use_now=false/coming_soon` 语义保持一致；`ModelAction` 对 `can_use_now=false` / `archived/maintenance` 仍显示禁用或待开放提示。
- 截图因根 `.gitignore` 忽略 `*.jpg` 仅保留本地，可由 `scripts/soft_emboss_screens.py` 等复现。
