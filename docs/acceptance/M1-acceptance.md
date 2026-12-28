# M1 验收记录（门户与角色底档 CRUD + 授权核验）

- 验收人：Muse-captain
- 日期：2026-12-27
- 结论：**M1 通过**（网页服务已上线 https://sentiluna.linkling.cn）

## 依据

- Muse-PR 门禁：`reviews/M1-review.md` -> APPROVE（commit cca70d1）；分项 `reviews/M1-01-back-review.md`、`reviews/M1-03-review.md`。
- 各角色交付：
  - Muse-back（MUSE-M1-01）：commit e0df81c + 19ac4c1 + 2c0be53 + c092952 + 6bd425e；74 tests + e2e 7 passed；报告 `backend/reports/M1-back.md`。
  - Muse-front（MUSE-M1-02）：commit b306bd6… + e0e0cf6；21/21 tests；报告 `frontend/reports/M1-front.md`。
  - Muse-model（MUSE-M1-03）：commit 56ddb10 + 6153442；CPU ASR 18091；报告 `gpu_workers/reports/M1-model.md`。
- Captain 独立复核：
  - 本地 8000 后端冒烟：注册 201、登录 200、`/models` 200、角色底档 multipart 创建 201、`/voice-consent/start` 200、越权读取/删除 404、未核验创建会话 403 `CONSENT_NOT_VERIFIED`。
  - 线上 `https://sentiluna.linkling.cn`：首页 200（assets/index-D7aPmygg.js）、`/api/v1/health` 200 `status=ok`（db/redis ok）、`/api/v1/models` 200、线上注册 201、登录 200（返回 access_token）。
  - 前端 clean build（无 `.env.local`、`VITE_USE_MOCK=false`）走真实 `/api/v1`，dist 无 127.0.0.1/18091 硬编码；`USE_MOCK` 缺省 false。

## 线上部署状态

- 前端：`/var/www/muse-frontend`（服务器，commit e0e0cf6 构建产物）。
- 后端：`/opt/muse/backend` + `/opt/muse/venv`（Python 3.12，commit 6bd425e），systemd `muse-backend.service`，监听 `127.0.0.1:18100`。
- 数据：服务器本机 MySQL 5.7.44 库 `muse`，Redis-Q 6380 / Redis-C 6381。
- nginx `/etc/nginx/conf.d/muse.conf` + cloudflared tunnel `sentiluna.linkling.cn`。

## 遗留（非阻塞，转 M4/M2）

1. 契约扩展端点尚未入 openapi：`/passes/preview`、`/passes/redeem`、`/account/summary`、`/series/{slug}/subscribe`、`/admin/models` 实现（M4-01 处理）。
2. 高算力服务（M2/M3）等待用户提供 GPU 主机；模型未接入时工作台显示“模型服务待接入”。
3. 服务器无 GPU、内存 1.8GB，仅承担控制面与网页服务。
