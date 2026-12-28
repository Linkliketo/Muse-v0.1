# M4 验收记录（门户完整度、通行票、管理端、合规与软质压膜浮雕 UI）

- 验收人：Muse-captain
- 日期：2026-12-27
- 结论：**M4 通过并已上线 https://sentiluna.linkling.cn**

## 依据

- Muse-PR 门禁：`reviews/M4-review.md` -> 最终 APPROVE（commit 6878dde）；分项 `reviews/M4-01-review.md`（backend APPROVE：106 unit + 11 真实隧道 e2e）、`reviews/M4-01-contract-preview.md`。
- 交付提交：
  - Muse-back：`c7bcc63`（契约 v0.2.0 冻结）+ `752066f`（M4-01/M4-04：通行票/权益/管理员模型管理/账户摘要/订阅/AI 标识/审计/bootstrap admin/5 系列公开）。
  - Muse-front：`f849ece` + `71f982d`（M4-02/M4-06：通行票页/管理端/账户/设置/订阅/AI 标识与非商用声明/降级态；软质压膜浮雕 §1–6；§7 淡彩胶囊；footer 署名「CUG刘袁缘课题组」）。
- Captain 线上复核（`https://sentiluna.linkling.cn`，curl）：
  - 首页 200，产物 `assets/index-Ce-Pjp7-.js` + `index-CkLU9TAn.css`；footer 含「CUG刘袁缘课题组」；CSS 无 `chip-green/chip-red`，`chip-reject` 4 处、`soft-raised` 10 处、`chip-muse` 2 处。
  - `/api/v1/health` 200 `status=ok`（db/redis ok）。
  - `/api/v1/models` 公开返回 5 系列：`released / free / is_guest_allowed=true / can_use_now=true`；Muse `is_mock=false`，其余 4 系列暂 `is_mock=true`；均含 `is_ai_generated=true` 与 `non_commercial_notice`。
  - 新用户注册 201、登录 200、`/account/summary` 200（返回 5 模型与 `usage_today`）；普通用户访问 `/admin/passes` 403 `AUTH_FORBIDDEN`；`/series/world/subscribe` 200；管理员登录 200、`/admin/models` 200、`/admin/passes` 200（列表仅 `masked_pass`，状态 `unused/used/expired` 正常）。
  - 通行票真实创建（潮汐票/涌浪票）201（`71f982d` 修复后）、`status=unused` 筛选 200、`/passes/preview` 与 `/passes/redeem` 幂等/重复激活 409/非管理员 403 均经前后端联调与 PR e2e 确认。

## 设计规范落地

- `docs/design/soft-emboss-design.md`（§1–§6 软质压膜浮雕 + §7 淡彩胶囊/墨色仅用于拒绝）已被 Muse-front 全站实现并经 Muse-PR 独立复验（tsc 0 错、vitest 35/35、clean build 无 mock、22 张 390×844 浅/深截图 SOFT EMBOSS QA PASSED、对比度 5.4–8.1、无控件 border/backdrop-filter、hover 仅 hover:hover、focus 柔光环、reduced-motion/forced-colors）。
- 此前的颜色与文案整改保持有效：无红/绿语义色、无「不是…而是/是…」AI 腔文案、通行票文案无“码”字。

## 线上部署状态

- 前端：`/var/www/muse-frontend`（commit 71f982d 构建产物，`VITE_USE_MOCK=false`）。
- 后端：`/opt/muse/backend` + `/opt/muse/venv`（Python 3.12，commit 752066f），systemd `muse-backend.service` 监听 `127.0.0.1:18100`。
- 数据库：服务器 MySQL 5.7.44 库 `muse`（Alembic 已 head，含 0003 五系列公开发布迁移）；Redis-Q 6380 / Redis-C 6381。
- 入口：Cloudflare -> cloudflared tunnel -> nginx `/etc/nginx/conf.d/muse.conf`（`/api/`、`/ws/` -> 18100）。

## 遗留（非阻塞）

1. M2/M3 高算力服务（2×3090 MiniCPM-o 4.5 + SoulX-FlashHead Lite）等待用户提供 GPU 主机接入方式；当前工作台显示“模型服务待接入”，`/sessions` 优雅降级 `MODEL_UNAVAILABLE`。
2. 除 Muse 外的四个系列为 `is_mock=true` 占位模型版本，待各自引擎接入后替换。
3. 开发/联调与线上共用同一 MySQL，库内存在测试账号/测试通行票数据，上线后可按需清理。

## 追加：M4-07（软质压膜浮雕 §8 整改）复验通过

- Muse-PR 复验 APPROVE（`reviews/M4-review.md` final rev.3，commit 8adedcc）；Muse-front 提交 `5f2a496`。
- §8.1：浮雕仅作用于重要信息提示与可点按控件；外层容器（Tab 条外槽、卡片、弹窗、面板、列表容器）全部平面；首页系列 tablist 去掉 `soft-tab-slot` 浮雕槽，未选中 Tab 平面纯文字 + 系列色点，选中项轻微凸起。
- §8.2：触屏/窄屏点按为 平 → 凸（140ms、无位移、无凹陷态）；桌面端保留 凸起 → 悬停轻抬 → 按下凹陷（80ms）；输入框/文本域保持凹陷材质；focus 柔光环两端保留。
- 复验证据：tsc 0 错、vitest 35/35、build + clean build 无 mock、`soft_emboss_screens.py`（390×844，浅/深色 24 张，含触屏按压态与桌面 press inset 回归）全部 PASS；§6 体积配方、§7 淡彩/对比度、footer「CUG刘袁缘课题组」、颜色与文案整改保持。
- 线上部署：`assets/index-B5Et3DZ7.js` + `index-DlufTNE8.css`（commit 5f2a496 构建产物）已发布至 `/var/www/muse-frontend`；GitHub `Linkliketo/Muse-v0.1` main 已同步。
