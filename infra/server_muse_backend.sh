#!/usr/bin/env bash
# 在阿里云服务器 root 下执行：创建/复用 venv、安装依赖、写入 systemd 单元并启动 Muse 后端。
# 由 infra/deploy_web.sh 通过 ssh 调用；也可单独执行。
# 注意：服务器 8000 已被 camera-service 占用，Muse 后端固定 127.0.0.1:18100。
set -euo pipefail

APP_DIR=/opt/muse/backend
VENV=/opt/muse/venv
PY=/opt/muse/py312/bin/python3.12   # conda 装的 Python 3.12（系统 python3 为 3.6 过旧；3.14 缺 pydantic 2.10 轮子）
if [ ! -x "$PY" ]; then PY=$(command -v python3.12 || command -v python3.11 || command -v python3); fi

mkdir -p "$APP_DIR" /opt/muse
if [ ! -x "$VENV/bin/python" ]; then
  "$PY" -m venv "$VENV"
fi
"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --quiet -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com -r "$APP_DIR/requirements.txt"

# 服务器侧 .env（若不存在则生成；JWT 密钥/管理员密码随机生成，不入 git）
ENV_FILE="$APP_DIR/.env"
if [ ! -f "$ENV_FILE" ]; then
  cat > "$ENV_FILE" <<'EOF'
MUSE_ENV=production
TZ=Asia/Shanghai
BACKEND_HOST=127.0.0.1
BACKEND_PORT=18100
BACKEND_CORS_ORIGINS=https://muse.linkling.cn
TRUSTED_PROXY_IPS=127.0.0.1,::1
BACKEND_DATABASE_URL=mysql+aiomysql://muse:REPLACE_ME_MYSQL_PASSWORD@127.0.0.1:3306/muse?charset=utf8mb4
REDIS_Q_URL=redis://:REPLACE_ME_REDISQ_PASSWORD@127.0.0.1:6380/0
REDIS_C_URL=redis://:REPLACE_ME_REDISC_PASSWORD@127.0.0.1:6381/0
JWT_SECRET_KEY=REPLACE_ME_JWT_SECRET
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=30
JWT_REFRESH_TOKEN_EXPIRE_DAYS=7
BOOTSTRAP_ADMIN_EMAIL=admin@linkling.cn
BOOTSTRAP_ADMIN_PASSWORD=REPLACE_ME_ADMIN_PASSWORD
STORAGE_ROOT=/opt/muse/data
UPLOAD_DIR=/opt/muse/data/uploads
OUTPUT_DIR=/opt/muse/data/outputs
MAX_UPLOAD_SIZE_MB=50
MODEL_OMNI_BASE_URL=http://127.0.0.1:18090
MODEL_BRIDGE_BASE_URL=http://127.0.0.1:18091
CONSENT_ASR_BACKEND=faster-whisper
CONSENT_ASR_MODEL=small
CONSENT_MATCH_THRESHOLD=0.80
EOF
  chmod 600 "$ENV_FILE"
  echo "WARN: $ENV_FILE created with REPLACE_ME placeholders; fill real secrets before starting."
fi
mkdir -p /opt/muse/data/uploads /opt/muse/data/outputs

cat > /etc/systemd/system/muse-backend.service <<EOF
[Unit]
Description=Muse-v0.1 FastAPI backend (127.0.0.1:18100)
After=network.target mysqld.service redis.service

[Service]
Type=simple
WorkingDirectory=$APP_DIR
EnvironmentFile=$APP_DIR/.env
ExecStart=$VENV/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 18100 --workers 1 --proxy-headers
Restart=always
RestartSec=3
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
if grep -q "REPLACE_ME" "$ENV_FILE"; then
  echo "SKIP start: fill $ENV_FILE first, then: systemctl enable --now muse-backend"
else
  systemctl enable muse-backend >/dev/null 2>&1 || true
  systemctl restart muse-backend
  sleep 3
  systemctl is-active muse-backend || true
  curl -s -m 5 http://127.0.0.1:18100/api/v1/health || true
  echo
fi
