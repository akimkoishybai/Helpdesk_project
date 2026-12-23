#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  cp .env.example .env
  KEY=$(python3 -c "import secrets; print(secrets.token_hex(32))")
  sed -i "s/change-me-in-production/$KEY/" .env
  echo "[start] .env жасалды (SECRET_KEY кездейсоқ орнатылды)"
fi

echo "[start] Контейнерлер жинақталып іске қосылуда..."
docker compose up -d --build

echo "[start] Дайын болғанша күтуде..."
for i in $(seq 1 30); do
  if docker compose exec -T app python -c \
      "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" \
      2>/dev/null; then
    break
  fi
  sleep 2
done

HTTP_PORT=$(grep -E '^HTTP_PORT=' .env | cut -d= -f2)
HTTP_PORT=${HTTP_PORT:-8080}
MAILPIT_PORT=$(grep -E '^MAILPIT_PORT=' .env | cut -d= -f2)
MAILPIT_PORT=${MAILPIT_PORT:-8025}
PROMETHEUS_PORT=$(grep -E '^PROMETHEUS_PORT=' .env | cut -d= -f2)
PROMETHEUS_PORT=${PROMETHEUS_PORT:-9090}
GRAFANA_PORT=$(grep -E '^GRAFANA_PORT=' .env | cut -d= -f2)
GRAFANA_PORT=${GRAFANA_PORT:-3000}

echo ""
echo "✓ HelpDesk іске қосылды!"
echo ""
echo "  HelpDesk     →  http://localhost:${HTTP_PORT}"
echo "  Mailpit      →  http://localhost:${MAILPIT_PORT}"
echo "  Prometheus   →  http://localhost:${PROMETHEUS_PORT}"
echo "  Grafana      →  http://localhost:${GRAFANA_PORT}  (admin / GF_SECURITY_ADMIN_PASSWORD)"
echo ""
echo "  Демо аккаунттар:"
echo "    admin / admin123   (Әкімші)"
echo "    tech1 / tech123    (Маман)"
echo "    user1 / user123    (Қызметкер)"
echo ""
