# MUSE-M6 审查与验收准备清单（平台化多系列 + §9/§10 按钮两态 + 主域名）

- 日期：2026-12-28
- 依据：用户反馈「Sentiluna 平台化（Muse 只是系列之一，World/Mirror 等后续接入；点其他模型立即体验不能都去 `/muse`）」、「按钮两态规范」`docs/design/soft-emboss-design.md` §9+§10、`contracts/openapi.yaml` v0.4.0（M6-02 预审 `reviews/M6-01-contract-preview.md`）、主域名 `https://sentiluna.linkling.cn`（`d7aa6c2`）。
- 状态：等待 back/front 提交 M6 `[DONE]` 后按本清单审查；结论写入 `reviews/M6-review.md`。

## 1. 平台化多系列与契约 v0.4.0（M6-02 后端 + M6 前端）

- [ ] 契约冻结记录：back 升版 `0.4.0` + CHANGELOG captain 批准；实现与契约逐字段一致：`SessionCreateRequest.model_version_id` 可选/可空 UUID（缺省/null → 默认非 mock Muse voice_direct `muse-rivus`，兼容旧行为）；`SessionCreated.model_version_id` 必填且为 UUID 回显；未知 id 404 `MODEL_NOT_FOUND`；非上线模型（`draft`/`internal`/`maintenance`/`archived`；`canary` 按 captain 确认统一）403 `MODEL_NOT_AVAILABLE`；`is_mock=true` 或 `adapter_type=mock` 503 `MODEL_UNAVAILABLE` 且 message 清晰；不 500、不创建 session 行、不调用 bridge、不扣配额。
- [ ] 路由/权限：`POST /sessions` 按所选模型校验 `delivery_types`、`access_type` 资格/配额（沿用 M4 `canAccess`，多资格不叠加）、底档归属与 `is_voice_consent_verified`、用户登录；admin 预览规则与 M4 一致；mock 无引擎系列（Mirror/Mind/Sense/World 当前 `is_mock=true`）对普通用户返回清晰 503；Muse `muse-rivus` 走真实 bridge（bridge 未就绪仍 503 `MODEL_UNAVAILABLE`）。
- [ ] 会话/权益一致性：`sessions.model_version_id` 正确落库；turn-mp4/懒创建 worker/会话回复使用所选模型；`/api/v1/models` 5 条各带准确 `series_slug`/`model_key`/`is_mock`/`access_type`/`can_use_now`/`required_action`（无需新增字段但多系列入口按 `model_version_id` 路由）。
- [ ] 前端平台化：首页/系列页「立即体验」按当前选中的模型卡传 `model_version_id` 调 `POST /sessions`，**不再所有入口都跳 `/muse` 默认模型**；按 captain 冻结决策前端按 `series_slug` 路由 `/studio/:series`（旧 `/muse` 保留默认 Muse 兼容/重定向），并将对应模型 `model_version_id` 传给 `sessions.create({..., model_version_id})`；不同系列入口正确显示对应系列模型名/系列色/状态；mock 无引擎系列点击体验显示清晰「模型尚未接入引擎/模型服务待接入」提示，不伪造结果、不误用 Muse 模型生成；已登录/未登录（未登录跳登录保留目标模型与回跳）流程正确；旧书签/无参数 `/muse` 仍默认兼容 Muse 模型；`/studio/:series` 路由对 5 系列均可用，未登录跳登录保留目标路径。
- [ ] `PUBLIC_WEB_BASE_URL=https://sentiluna.linkling.cn`：admin 生成通行票 `invite_url` 使用新主域（验证 e2e/配置）；`muse.linkling.cn` 旧域 301 跳转由 captain infra 配置，前端不硬编码旧域；footer/邮件联系信息/分享链接不混用旧域名（如出现链接应为主域）；deploy_web.sh/server_muse_backend.sh 同步主域（属 captain 目录，仅核查记录）。
- [ ] 测试：backend M6 新单测/接口测试（默认 Muse 兼容、指定 model_version_id、跨系列 mock 503、draft 403、未知 404、无副作用）+ 独立 `tests/e2e/test_m6_platform.py`（真实 8000 + 隧道：`/models` 5 条 → 对每个模型 `POST /sessions`（使用测试已验证底档）验证 `muse-rivus` 503 bridge/或 bridge 就绪正常、其他 mock 系列 503 `MODEL_UNAVAILABLE` 清晰 message、未知 UUID 404 `MODEL_NOT_FOUND`、admin 将某模型改 draft 后非 admin 403 `MODEL_NOT_AVAILABLE` 并恢复；`SessionCreated.model_version_id` 回显）；M1/M4/M5 回归测试保持通过。

## 2. 按钮两态与 hover 光感（§9 + §10，覆盖 §8.2 关于 hover/过渡的旧描述）

> §9：控件形态只有两种静态状态——**凸起（默认/未选中）**、**凹陷（`:active`/选中/按下）**；取消 hover 位移抬升与「凸→凹→凸」过渡动画作为第三态。§10：hover 保留为**同一凸起态上的轻微光感增强**（不是第三种形态状态）。

- [ ] **静止两态**：可点按控件（`.btn`/`.soft-raised`/`.soft-tab`/`.soft-choice`/button.chip/switch thumb 等）仅 raised / inset 两态；瞬时按钮默认凸起，`:active` 按下凹陷（桌面与触屏均如此，触屏不再 §8.2 的平→凸规则？注意：§9 覆盖 §8.2 关于 hover/过渡描述；"未点击/未选中/默认=凸起；已点击/已选中/正在按下=凹陷；移动端点按直接切换 凸↔凹，选中/激活保持凹陷"——因此移动端默认也应为凸起，按下/选中凹陷，不再是"默认平面→按下凸起"）；Tab/分段/开关/复选/Radio/选中 chip：未选中凸起，选中保持凹陷；输入框/文本域/下拉仍为凹陷材质。
- [ ] **取消中间态**：全站无 `translateY(-1px)` 等 hover 位移/悬停增强阴影/抬升；无凸→凹→凸过渡动画；过渡仅允许 ≤120ms 颜色/阴影瞬时切换（或直接瞬时），禁止 transform 位移与弹跳；`transition` 不用于形态动画。
- [ ] **§10 hover 光感**：hover 仅 `@media (hover: hover) and (pointer: fine)` 生效；同一凸起态上表面明度提升约 3%–5%（浅色更亮/深色略提亮），叠加 2–3 个低对比半透明径向高光以 3–5s 周期在 6–12px 内缓慢漂移（`transform/opacity` 微幅 `@keyframes`）；不改变凸凹形态、不位移、不强发光、不彩色流光/闪烁；伪元素 `pointer-events: none` 不阻塞点击；触屏不触发；`prefers-reduced-motion: reduce` 关闭漂移仅保留轻微亮度变化。
- [ ] **无障碍与触控**：`:focus-visible` 柔光环保留（不算第三态）；`prefers-reduced-motion` 生效；`forced-colors` 保留；移动端 390×844 触控 ≥44px、无横溢、输入 ≥16px、安全区/100dvh 保留；静置截图桌面与移动端只有凸/凹两态。
- [ ] **既有规范保持**：§6 浮雕多层配方/无 border/无 backdrop-filter；§7 淡彩胶囊/墨色拒绝/CTA 墨白/对比度 ≥4.5/footer「CUG刘袁缘课题组」与联系方式；无 emoji/AI 腔/通行票无「码」。

## 3. 验证方式

- 静态扫描：grep `translateY`/hover 规则/`@keyframes`/`@media (hover: hover) and (pointer: fine)`/`prefers-reduced-motion`/`.soft-*` `.btn` 状态；确认无 hover 位移与旧过渡，确认流动高光 keyframes 仅 transform/opacity 小幅。
- Playwright（390×844 与桌面）：计算样式断言默认凸起（raised shadow）、`:active`/选中凹陷（inset shadow）、hover 无 transform 位移但 background/高光变化、reduced-motion 无漂移动画；截图对比。
- 前端：`npx tsc --noEmit`、`vitest`、`npm run build` + clean build（无 `.env.local`、无 Mock、无硬编码旧域名/本地主机）。
- 后端：`pytest` 全量、M6 e2e、M1/M4/M5 e2e 回归、alembic 状态；域名 invite_url 检查。
- 最终写 `reviews/M6-review.md`（文件+行号+原因+修改要求），仅提交 `reviews/` 与 `tests/e2e/`。
