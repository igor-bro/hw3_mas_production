#!/usr/bin/env bash
# Перший запуск на mini PC: tenant + .env + перевірка
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ENV_FILE="$SCRIPT_DIR/.env"
EXAMPLE="$SCRIPT_DIR/.env.example"

if [[ ! -f "$ENV_FILE" ]]; then
  cp "$EXAMPLE" "$ENV_FILE"
  echo "Створено $ENV_FILE — відредагуйте MISTRAL_API_KEY та Telegram."
fi

# shellcheck disable=SC1090
source "$ENV_FILE"

TENANT_ID="${TENANT_ID:-kushneruk_home}"
TENANT_FILE="$ROOT/tenants/${TENANT_ID}.yaml"

if [[ ! -f "$TENANT_FILE" ]]; then
  cp "$ROOT/tenants/_template.yaml" "$TENANT_FILE"
  sed -i "s/tenant_id: .*/tenant_id: ${TENANT_ID}/" "$TENANT_FILE" 2>/dev/null || \
    sed -i '' "s/tenant_id: .*/tenant_id: ${TENANT_ID}/" "$TENANT_FILE"
  echo "Створено tenant: $TENANT_FILE"
fi

if [[ -z "${MISTRAL_API_KEY:-}" ]]; then
  echo "WARN: MISTRAL_API_KEY порожній — LLM не працюватиме."
fi

cd "$SCRIPT_DIR"
docker compose build
docker compose up -d

echo ""
echo "Edge API: http://$(hostname -I 2>/dev/null | awk '{print $1}'):${EDGE_API_PORT:-8080}/health"
echo "Tenant: $TENANT_ID"
echo "Перевірка:"
curl -sf "http://127.0.0.1:${EDGE_API_PORT:-8080}/status" | python3 -m json.tool || true
