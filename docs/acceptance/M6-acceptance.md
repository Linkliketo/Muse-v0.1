# M6 验收记录（Sentiluna 平台化、多系列路由、按钮两态与 hover 光感、主域切换）

- 验收人：Muse-captain
- 日期：2026-12-28
- 结论：**M6 通过并已上线 https://sentiluna.linkling.cn**

## 依据

- Muse-PR 最终 APPROVE：`reviews/M6-review.md`（commit 3a43d79）；分项 `reviews/M6-back-review.md`、`reviews/M6-01-contract-preview.md`。
- 交付提交：
  - 契约 v0.4.0：`337cbdf`（draft）+ `42d6f29`（freeze）+ `docs/decisions/M6-01-contract-freeze-v040.md`。
  - Muse-back：`156c41e`（146 passed，`tests/test_m6_platform.py`）。
  - Muse-front：`b52f3ae`（tsc 0、Vitest 45、clean build 无 mock/无旧域名、soft_emboss QA PASSED）。
- Captain 线上复核（`https://sentiluna.linkling.cn`）：
  - `<title>Sentiluna</title>`；产物 `assets/index-RFAqGBD2.js` + `index-DGVKn3am.css`；
  - `/studio/muse`、`/studio/mirror`、`/redeem` 均 200；旧域 `https://muse.linkling.cn/` -> 301；`/api/v1/models` 返回 5 条 `released/free`（series_slug 准确）；
  - 服务器 `.env`：`PUBLIC_WEB_BASE_URL=https://sentiluna.linkling.cn`、`EMAIL_SENDER=smtp`、`MODEL_BRIDGE_BASE_URL=http://127.0.0.1:18092`、`MODEL_ASR_BASE_URL=http://127.0.0.1:18091`；本机 `.env` 同步（bridge 18092 / asr 18091）。

## M6 交付内容

1. **Sentiluna 平台化**：品牌 title/header/footer 统一 Sentiluna（footer：Sentiluna · 非商业科研预览）；主域 `sentiluna.linkling.cn`（旧 `muse.linkling.cn` 301 跳转，Cloudflare tunnel + nginx + DNS 已配置）；`PUBLIC_WEB_BASE_URL` 默认主域。
2. **多系列路由**：受保护 `/studio/:series`；`/muse` 兼容重定向 `/studio/muse`（保留 query/hash）；`ModelAction` 立即体验按 `series_slug` 跳转；StudioPage 从 `/models` 匹配模型并在 `POST /sessions` 传 `model_version_id`；非 Muse 占位系列显示「{series} 系列模型待接入」（不调 sessions、不串系列、不伪造结果）；无效系列 404。
3. **会话路由契约 v0.4.0**：`POST /sessions` 可选可空 `model_version_id`（缺省等价 `muse-rivus`），回显；未知模型 404 `MODEL_NOT_FOUND`、非上线 403 `MODEL_NOT_AVAILABLE`、占位/mock 503 `MODEL_UNAVAILABLE`（不落库、不调 bridge、不扣配额）；canary 统一（非 admin 403，`/models` `can_use_now=false`/`coming_soon`，admin 可预览）。
4. **按钮两态与 hover（设计规范 §9/§10）**：控件形态只有 凸起/凹陷 两态；取消 hover 位移与悬停增强阴影；hover 仅鼠标设备：表面亮度 1.03/1.04 + 淡白 sheen + 3 个低对比径向光斑 4.2s 缓慢漂移（6–12px，仅 transform/opacity，pointer-events:none），不改形态不位移；`prefers-reduced-motion` 关闭漂移只留亮度；触屏不触发；focus 柔光环保留。

## 遗留

- 真实 `turn_mp4` 端到端验收待 node-3 的 18091 FlashHead bridge 就绪（18090 omni 曾 `status:ok`，当前 node-3 服务进程已不在，Muse-model 正在排查重启）。隧道已备：阿里云 18091（→本机 ASR）、18092（→本机→node-3 18091）。

## 追加：M6-03 / M6-04（§11 hover 简化 + §12 外阴影全包对称）复验通过

- Muse-PR 复审 APPROVE（`reviews/M6-review.md` rev.2，commit df51447）；Muse-front 提交 `5b37a53`。
- §11：hover 仅整体 `filter: brightness(1.03 浅 / 1.04 深)` 约 160ms，彻底移除 sheen/径向光斑/`@keyframes`/伪元素漂移；不位移、不改凸/凹两态；仅 `(hover:hover) and (pointer:fine)`；触屏不触发；reduced-motion 保留亮度。
- §12：外阴影全包且对称——新增 `--emboss-ambient-1/2/3`，凸起/胶囊/凹陷/移动端全部居中全向多层阴影（`0 0 6px`/`0 0 16px` + 极小居中 `0 2px 4px`），四边均有柔和阴影，删除旧单侧偏移阴影；inset 双向内阴影四周完整。
- 线上部署：`assets/index-DJqR3pWJ.js` + `index-C-mcZCWC.css`（commit 5b37a53 构建产物），CSS 抽查 `water-drift`/`sheen`/`translateY(-1px)`/`6px 6px 14px` 均为 0。
