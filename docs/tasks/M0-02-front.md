# MUSE-M0-02 Muse-front：前端骨架与主题/i18n

- 优先级：P0
- 里程碑：M0
- 独占目录：`frontend/`
- 依据：接口契约规范 §4、§5、§6 M0 行；PRD Ch2（美学）、Ch5（i18n/主题/路由）、Ch15

## 交付物

1. `frontend/`：React + TypeScript + Vite + Tailwind 工程骨架
   - Vite dev 端口 5173；`vite.config.ts` 配置 dev proxy：`/api` 与 `/ws` -> `http://127.0.0.1:8000`（`/ws` 需 `ws: true`）。
   - Tailwind 接入 PRD §2.3 色彩 Token（浅色月光白 / 深色月夜深蓝），并预留 5 系列色 `#9DBBF7->#E4EEFF`（Mirror）、`#F2AFCB->#FCE5EF`（Muse）、`#B39DEE->#ECE5FD`（Mind）、`#85D8C1->#E0F8F0`（Sense）、`#F3C58F->#FDF0DC`（World）。
   - i18n：`zh-CN` / `en-US`（建议 `react-i18next` 或轻量自研），5 系列副标题按 PRD §2.2 定稿文案。
   - 主题切换（浅色/深色），状态持久化。
   - 路由：`/`（门户首页）、`/models/:series`、`/login`、`/register`、`/muse`（语音直通工作台）、`/account`、`/settings`、`/admin/*` 占位。
   - API 封装（`fetch` + 统一错误处理）与 WS 封装：二进制帧 12 字节 Big-Endian 头解析/组装（`DataView.getUint8(0)`、`getBigUint64(4, false)`），严格按契约 §5.2。
   - 本地 Mock 数据层（`VITE_USE_MOCK` 开关），Mock 阶段**仅使用契约 §5 已明文字段**，不私自扩展字段；同时首屏按 PRD 占位 5 系列卡片。
2. `frontend/README.md`：环境与启动命令（`npm install`、`npm run dev`、`npm run build`）。
3. `frontend/reports/M0-front.md`：交付报告（`npm run build` 实际输出摘要、目录结构、与契约字段对齐说明）。

## 约束

- 只在 `frontend/` 写文件；不得提交 `node_modules/`、`dist/`。
- `contracts/openapi.yaml` 与 `contracts/ws-protocol.md` 就绪路径：`contracts/`（由 Muse-back 起草，captain 会通知冻结版本）。Mock 字段若与契约冲突，以契约为准并报 captain。
- 美学红线：无 emoji 图标（用 Lucide/Phosphor）、无廉价渐变按钮、无霓虹赛博风。
- 提交前用 `frontend/.git-lock` 互斥；只 `git add frontend/`。
