# MUSE-M6-05 交付报告：浮雕阴影不被裁剪与控件间距（§13）

- 任务：`MUSE-M6-05`（P0-UX；`docs/design/soft-emboss-design.md` §13）
- 修改范围：仅 `frontend/`

## 1. 修复内容

### 1.1 顶部导航右侧按钮组
- `SiteHeader`：右上语言/主题/头像（或移动端菜单）容器由 `gap-0.5 sm:gap-1` 改为 `gap-3 lg:gap-4`（12px / 16px）；桌面导航链接组 `gap-1` → `gap-3`；登录/注册组 `gap-2` → `gap-3`。
- 下拉菜单：`w-64 p-4 overflow-visible rounded-2xl`（padding 16px、容器不裁剪）；菜单项包裹 `flex flex-col gap-2.5`（10px）；分隔线 `my-3`；头像菜单按钮 hover 不变；点击外部/Escape 关闭逻辑保留。
- 移动端菜单面板：`px-4 pb-5 pt-4`（左右 16 / 下 20 / 上 16）、导航 `flex-col gap-3`、登录/注册 `grid gap-3`。
- 用户菜单与移动菜单分别加 `data-testid` 供几何断言。

### 1.2 外层容器不裁剪浮雕阴影（全站排查）
- `HomePage`：Hero 装饰光斑移入独立 `absolute inset-0 overflow-hidden` 背景层，section 不再 `overflow-hidden`；五系列卡片与底部 Demo 卡片的装饰光斑移入独立圆角 `overflow-hidden` 背景层，内容层不再裁切；系列 Tab 横向滚动容器 `-mx-4 gap-3 overflow-x-auto px-4 py-4`；Hero 标签、系列状态/权限胶囊、CTA/空态按钮组 gap 12px。
- `SeriesPage`：头部卡片装饰光斑移入独立背景层，去掉内容级 `overflow-hidden`；状态/权限胶囊、模态标签 gap 12px；订阅表单输入+按钮 gap 12px。
- `AdminNav` / `AdminPassApplicationsPage` 筛选 / `SettingsPage` 侧栏 / `RedeemPage` 步骤 / `VoiceConsentPage` 步骤：横向滚动容器改为 `px-4 py-4 gap-3`（上下左右 16px、控件间距 12px），去掉 `rounded-full` 外槽；滚动区域不再裁切上下/左右阴影。
- `AdminModelsPage`：桌面表格外层移除 `overflow-hidden`，内层滚动容器 `overflow-x-auto p-4`；`AccessControl` 分段组去掉外槽并 `gap-3`；移动端卡片芯片行 gap 12px。
- `AdminPassesPage`：桌面表格滚动容器 `overflow-x-auto p-4`；生成结果滚动列表 `-mx-4 px-4 py-4 space-y-3`、条目 `p-4`、复制按钮行 gap 12px；生成弹窗内 scope/delivery 选项组 gap 12px；顶部按钮组/筛选组/移动端芯片行 gap 12px。
- `Modal`：关闭按钮去掉负 margin，footer `gap-3 sm:gap-4`；`StudioPage` 设置抽屉关闭按钮去掉负 margin、选项组与底部按钮组 gap 12px；聊天滚动区域 `px-4`。
- `StudioPage`：移除根 `app-viewport` 的 `overflow-hidden`（避免裁切顶部/底部控件阴影），顶部栏/侧栏/聊天/底部 dock 使用足够内边距；AI 标识与字幕覆盖层从 `overflow-hidden` 的舞台内移到相对外层（舞台本体仅保留画布圆角裁切），AI 标识不再被舞台边缘裁切；模式胶囊组改为 `data-testid="studio-mode-tabs"` + `gap-3` 且移除外槽；底部操作组 `gap-3 md:gap-4` + `data-testid="studio-dock-actions"`。
- `SettingsPage`/`AccountPage`/`ApplyPassPage`/`RedeemPage`/`VoiceConsentPage`/`PersonasPage`/登录/注册/找回密码/管理端：所有选项/芯片/按钮组 gap 统一 12px；登录 Mock 面板 padding 16px；输入+按钮行 gap 12px；`Modal` footer 测试锚点 `data-testid="modal-footer"`。

### 1.3 测试与截图
- `scripts/soft_emboss_screens.py` 新增辅助函数 `assert_group_spacing` / `assert_unclipped_container` / `assert_container_shadow_room`：
  - 断言同排/同列浮雕控件（含 chip）间距 ≥12px；滚动容器四边 padding ≥12px；祖先无 `overflow: hidden/clip`（body/固定视口遮罩除外）；滚动祖先需 ≥12px padding。
  - 断言下拉菜单/移动端菜单 `overflow: visible`、padding ≥16px（移动端 ≥12px）、子控件四周留白 ≥12px、菜单项间距 ≥8px。
  - 覆盖：桌面 header actions、桌面 user menu / menu items、移动端 header actions、移动端首页 Tab、footer 外观组、移动端菜单面板与链接、移动端 Studio 模式胶囊与 dock 操作组、Redeem 模态 footer、Settings Tabs、管理端导航与申请筛选。
- 新增截图：`m6-emboss-desktop-user-menu.jpg`、`m6-emboss-mobile-menu.jpg`；既有 m4/m5/m6 全量 390×844 截图全部重跑。
- 验证结果：`npx tsc --noEmit` 0 错；Vitest **15 文件 / 58 条通过**；`npm run build` 通过；`soft_emboss_screens.py` **QA PASSED**（含 §13 全部断言）；`m0_smoke.py`、`m4_smoke.py`、`m5_smoke.py`、`m2_turn_smoke.py`、`m3_realtime_smoke.py` 全部 PASS。
