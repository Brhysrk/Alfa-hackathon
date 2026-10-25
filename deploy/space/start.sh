#!/bin/bash
# Запускает backend и nginx; если упал любой из них, контейнер завершается и Space перезапускается.
set -eu
: "${DEMO_PASSWORD:?Задайте секрет DEMO_PASSWORD (не короче 12 символов) в настройках Space}"
export SECRET_KEY="${SECRET_KEY:-$(python -c 'import secrets; print(secrets.token_hex(32))')}"
export DATABASE_URL="${DATABASE_URL:-sqlite:////home/user/alfa.db}"
export PIPELINE_MODE="${PIPELINE_MODE:-background}"
export MOCK_LATENCY_MS="${MOCK_LATENCY_MS:-300}"
export CORS_ORIGIN="${CORS_ORIGIN:-http://localhost:7860}"
mkdir -p /tmp/nginx_body /tmp/nginx_proxy /tmp/nginx_fastcgi /tmp/nginx_uwsgi /tmp/nginx_scgi
cd /app/backend
python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 &
nginx -c /app/nginx.conf -g 'daemon off;' &
wait -n
exit 1
