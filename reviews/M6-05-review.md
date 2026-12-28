# REVIEW — MUSE-M6-05 §13 阴影不被裁剪 & 控件间距

- 结论：**APPROVE（通过，无阻塞项；附 2 条 P2 建议）**
- 审查范围：commit `3bdbd7b`（仅 `frontend/`，23 文件）；报告 `frontend/reports/M6-05-front.md`；规范 `docs/design/soft-emboss-design.md` §13
- 审查日期：2026-12-29
- 审查人：Muse-PR

## 独立验证
| 项目 | 结果 |
| --- | --- |
| `npx tsc --noEmit` | 零报错 |
| `npx vitest run` | **15 files / 58 tests passed** |
| `npm run build` | 通过 |
| `soft_emboss_screens.py`（通过 webapp-testing `with_server.py --server "npm run dev:mock"` 独立执行） | **SOFT EMBOSS QA PASSED**（含新增 §13 几何断言与全量 390×844 截图） |
| 文件边界/安全 | 23 文件全部在 `frontend/`；无密钥/凭据/内部地址；无后端/契约/模型改动 |
| 逐文件抽查 | `SiteHeader` 右侧 `gap-3 lg:gap-4`、下拉 `w-64 p-4 overflow-visible` + 菜单项 `gap-2.5` + 留白 room；`HomePage` 装饰光斑移入独立 `aria-hidden` 背景层、内容层不再 `overflow-hidden`；`StudioPage` 根移除 `overflow-hidden`（`.app-viewport` 仅设高度）、AI 标识/字幕移出舞台裁剪层、模式胶囊/底部 dock `gap-3/4`、设置抽屉去除负 margin；`AdminModelsPage`/`AdminPassesPage` 滚动容器 `p-4`；`Modal` footer `gap-3 sm:gap-4`；`AdminNav`/`AdminPassApplicationsPage`/`SettingsPage`/`RedeemPage`/`VoiceConsentPage` 横向滚动容器 `px-4 py-4 gap-3`；`SiteFooter` 外观/主题组 `gap-3`；全部与报告一致 |

## §13 逐条核对
1. **容器不裁剪子控件阴影**：PASS。全站排查后剩余 `overflow-hidden` 均为独立装饰/背景层、图片/头像缩略图、舞台画布/内容层与进度条（`HomePage` 背景光斑层、`SeriesPage` 背景光斑层、`AuthShell` 装饰侧栏、`PersonasPage`/`VoiceConsentPage` 缩略图、`StudioPage` 舞台/头像、`HomePage` 进度条）；包裹浮雕控件的下拉菜单/弹层/卡片/分组已去除 `overflow-hidden` 或移入独立背景层，padding ≥12–16px；独立 QA 断言祖先无 `overflow: hidden/clip`、滚动祖先 padding ≥12px。
2. **相邻控件间距**：PASS。顶部右侧按钮组 `gap-3 lg:gap-4`（12/16px）、桌面/移动导航与登录注册组 `gap-3`、用户菜单菜单项 `gap-2.5`（10px）、移动菜单项 `gap-3`；首页 Tab、设置 Tab、AdminNav、申请筛选、步骤条 `gap-3` + `px-4 py-4`；Studio 模式胶囊/底部操作组 `gap-3 md:gap-4`；Modal/设置/账户/申请/兑换/管理端各选项与按钮组统一 `gap-3`。独立 QA 几何断言 ≥12px 通过。整站只剩 `SiteHeader` 语言按钮内部 icon 与文字 `gap-1.5`，非控件间间距，符合 §13。
3. **全站与移动端**：PASS。QA 覆盖桌面 1440×900、移动 390×844、深浅主题、下拉/移动菜单截图（新增 `m6-emboss-desktop-user-menu.jpg`、`m6-emboss-mobile-menu.jpg`）与 `assert_no_overflow` 全部通过；无横向溢出。
4. **构建/回归**：PASS。tsc/vitest/build 通过；报告记录 m0/m4/m5/m2/m3 smoke 全部 PASS，本次独立复跑 soft_emboss QA PASSED。
5. **§6–§12 无回归**：PASS。去 `overflow-hidden` 仅作用于装饰/容器布局，未改动压膜配方/淡彩/两态按钮/hover 仅亮度等样式；QA 的 emboss/pastel/§8/§10 断言仍通过。

## P2 建议（不阻塞）
1. `frontend/scripts/soft_emboss_screens.py` §13 几何断言目前覆盖 header/menus/home tabs/footer/studio/settings/redeem/admin-nav/admin-filters 等关键组；`AdminModelsPage`/`AdminPassesPage` 桌面表格滚动容器 `p-4` 与部分表单/弹窗选项组只做了代码检查与截图，可后续补充 `assert_group_spacing`/padding 断言，防回归更完整。
2. 用户下拉菜单在窄屏（<640px）打开时依赖 `right-0 w-64` 定位，当前 QA 用桌面宽屏验证；建议后续在 390×844 补一条打开用户菜单的无溢出/不裁剪断言（本轮移动端菜单面板已验证，用户菜单在移动端通过移动菜单替代，实际风险低）。

## 结论
**MUSE-M6-05（§13）APPROVE。** 变更范围合规、独立验证通过、§13 验收项全部满足，无 P1/P0 问题。
