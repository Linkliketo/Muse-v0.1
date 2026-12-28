# 决策记录：网页服务域名与部署入口（sentiluna.linkling.cn）

- 日期：2026-12-27
- 来源：人类用户指示「暂时使用 linkling.cn 的域名」
- 决策人：Muse-captain

## 域名与链路

- 入口域名：**`https://sentiluna.linkling.cn`**（暂定；前端 SPA 与后端 `/api`、`/ws` 同源，免 CORS）。
- 链路：Cloudflare -> cloudflared tunnel（`5221f95d-de6a-412b-8047-8710ea5e0e2f`，服务器常驻 systemd `cloudflared.service`）-> 服务器 nginx `127.0.0.1:80`（`/etc/nginx/conf.d/muse.conf`，`server_name sentiluna.linkling.cn`）->
  - `/` 静态 SPA：`/var/www/muse-frontend`（try_files -> index.html）
  - `/api/` -> `http://127.0.0.1:18100`（Muse FastAPI 后端，服务器本机端口；8000 已被 camera-service 占用，不得使用）
  - `/ws/` -> `http://127.0.0.1:18100`（WebSocket upgrade）

## 已完成的服务器侧配置（2026-12-27）

- `/etc/cloudflared/config.yml` 增加 `sentiluna.linkling.cn -> http://127.0.0.1:80`（原 `dash.linkling.cn` 规则保留，已备份原文件）；`cloudflared tunnel route dns` 已添加 CNAME。
- `/etc/nginx/conf.d/muse.conf` 新建（nginx -t 通过并 reload）；`/var/www/muse-frontend/index.html` 暂为占位页。
- 不改动 `dash.linkling.cn` 及 `/var/www/dash-frontend`、camera-service 等既有服务。

## 待完成（M1/M4 上线准备）

1. 前端 `npm run build` 产物（`frontend/dist/`）同步到服务器 `/var/www/muse-frontend/`（保留 `index.html` 的 SPA fallback）。
2. 后端在服务器部署到 `127.0.0.1:18100`：服务器系统 Python 为 3.6.8，过旧；部署时用独立虚拟环境（服务器已有 `/root/miniconda3`，或安装 Python 3.12），代码可用 git 拉取或 rsync，仅拷贝 `backend/`，不拷贝 `.venv`。
3. 后端 `.env` 在服务器侧填写：`BACKEND_DATABASE_URL=mysql+aiomysql://muse:***@127.0.0.1:3306/muse?charset=utf8mb4`（服务器本机直连 MySQL 5.7，无需隧道）、`REDIS_Q_URL=redis://:***@127.0.0.1:6380/0`、`REDIS_C_URL=redis://:***@127.0.0.1:6381/0`（服务器侧 .env 单独生成，不入 git，JWT 密钥独立）。
4. 模型服务（18090/18091）暂空；后端返回 `MODEL_UNAVAILABLE` 优雅降级，页面显示“模型服务待接入”。
5. 服务器内存 1.8GB：后端单 worker 即可；不要把模型或重负载放到这台机器。

## 上线记录（2026-12-27 已完成服务器后端部署）

- 服务器 Python：系统 3.6 过旧；已用 conda 新建 `/opt/muse/py312`（Python 3.12），venv 位于 `/opt/muse/venv`；pip 使用阿里云镜像安装 `backend/requirements.txt`。
- 后端代码部署在 `/opt/muse/backend`，服务器侧 `.env` 位于 `/opt/muse/backend/.env`（chmod 600，不入 git；含服务器本机 MySQL/Redis 密码、独立随机 JWT 密钥与管理员密码）。
- systemd 单元 `muse-backend.service`：`uvicorn app.main:app --host 127.0.0.1 --port 18100 --workers 1`，`Restart=always`，已 enabled + active。
- nginx `/etc/nginx/conf.d/muse.conf` 的 `/api/` 与 `/ws/` 代理到 `127.0.0.1:18100`（8000 仍归 camera-service）。
- 验证：`https://sentiluna.linkling.cn/api/v1/health` -> 200 `status=ok`（db ok 1.0ms / redis queue+cache ok 0.4ms）。
- 前端静态目录 `/var/www/muse-frontend` 仍为占位页，待 M1 前端审查通过后用 `infra/deploy_web.sh` 发布。
- 服务器 `TRUSTED_PROXY_IPS=127.0.0.1,::1`（nginx 反代下按 X-Forwarded-For 限流）。

## 前端发布记录（2026-12-27）

- M1 前端（commit abce638 / 560ab36）`npm run build` 通过后，`dist/` 已同步到服务器 `/var/www/muse-frontend/`（`assets/index-Bce4CJQp.js` gzip 161KB）；产物无 127.0.0.1/18090/18091 硬编码。
- 实测：`https://sentiluna.linkling.cn/` -> 200（标题 Sentiluna · Muse）；`https://sentiluna.linkling.cn/api/v1/models` -> 200 返回 Muse 系列模型项。
- 注意：本机如设置了 HTTP_PROXY/HTTPS_PROXY（Clash 10090），curl 需加 `--noproxy '*'` 或配 NO_PROXY 才能直连该域名。
