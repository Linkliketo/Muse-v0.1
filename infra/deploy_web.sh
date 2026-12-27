#!/usr/bin/env bash
# Muse-v0.1 网页服务部署脚本（Captain 维护）。
# 本地(Windows git-bash)执行：bash infra/deploy_web.sh
# 作用：
#   1. 构建 frontend（npm run build，同源走 /api/v1、/ws/v1）
#   2. 上传 dist 到服务器 /var/www/muse-frontend（保留 nginx SPA fallback）
#   3. 上传 backend 源码到服务器 /opt/muse/backend（排除 .venv/__pycache__/.env）
#   4. 调服务器侧 infra/server_muse_backend.sh 完成 venv/systemd 启动
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SSH_KEY="${MUSE_SSH_KEY:-$HOME/.ssh/id_rsa}"
SSH_HOST="${MUSE_SSH_HOST:-47.102.37.46}"
SSH_USER="${MUSE_SSH_USER:-root}"
SSH="ssh -o BatchMode=yes -o ConnectTimeout=10 -i $SSH_KEY $SSH_USER@$SSH_HOST"

echo "[1/4] build frontend"
(cd "$ROOT/frontend" && VITE_USE_MOCK=false npm run build)

echo "[2/4] upload frontend dist -> /var/www/muse-frontend"
$SSH "mkdir -p /var/www/muse-frontend"
tar -czf - -C "$ROOT/frontend/dist" . | $SSH "tar -xzf - -C /var/www/muse-frontend"

echo "[3/4] upload backend source -> /opt/muse/backend"
$SSH "mkdir -p /opt/muse/backend"
tar --exclude='.venv' --exclude='__pycache__' --exclude='.pytest_cache' --exclude='.env' \
    -czf - -C "$ROOT/backend" . | $SSH "tar -xzf - -C /opt/muse/backend"

echo "[4/4] server setup: venv + systemd muse-backend (127.0.0.1:18100)"
$SSH "bash -s" < "$ROOT/infra/server_muse_backend.sh"

echo "done. check: https://muse.linkling.cn/api/v1/health"
