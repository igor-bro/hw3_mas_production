#!/usr/bin/env bash
# OEM / factory flash: один mini PC = один клієнт
# Приклад:
#   sudo ./oem-provision.sh --tenant client_ivanenko --name "Іваненко Smart Home" --serial SHOS-00042
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ENV_FILE="$SCRIPT_DIR/.env"

TENANT_ID=""
DISPLAY_NAME=""
SERIAL=""
DEVICES=""

usage() {
  echo "Usage: $0 --tenant ID --name \"Display Name\" [--serial SN] [--devices d1,d2]"
  exit 1
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --tenant) TENANT_ID="$2"; shift 2 ;;
    --name) DISPLAY_NAME="$2"; shift 2 ;;
    --serial) SERIAL="$2"; shift 2 ;;
    --devices) DEVICES="$2"; shift 2 ;;
    *) usage ;;
  esac
done

[[ -n "$TENANT_ID" && -n "$DISPLAY_NAME" ]] || usage

TENANT_FILE="$ROOT/tenants/${TENANT_ID}.yaml"
mkdir -p "$ROOT/tenants/${TENANT_ID}"

cat > "$TENANT_FILE" <<EOF
tenant_id: ${TENANT_ID}
display_name: "${DISPLAY_NAME}"
locale: uk
currency: UAH
energy_tariff: day_night
default_bill_period: "2026-08"

devices:
EOF

if [[ -n "$DEVICES" ]]; then
  IFS=',' read -ra ARR <<< "$DEVICES"
  for d in "${ARR[@]}"; do
    echo "  - ${d// /}" >> "$TENANT_FILE"
  done
else
  cat >> "$TENANT_FILE" <<'EOF'
  - lock_front
  - alarm_main
  - hvac_living
EOF
fi

cat >> "$TENANT_FILE" <<'EOF'

allowed_agents:
  - billing
  - tech
  - researcher
  - general

hitl:
  operator_role: owner
  allow_unlock: true
  allow_open_deposit: true
  allow_save_report: true
  max_deposit_uah: 120000

onboarding_complete: true
EOF

if [[ ! -f "$ENV_FILE" ]]; then
  cp "$SCRIPT_DIR/.env.example" "$ENV_FILE"
fi

grep -q '^TENANT_ID=' "$ENV_FILE" && sed -i "s/^TENANT_ID=.*/TENANT_ID=${TENANT_ID}/" "$ENV_FILE" || \
  echo "TENANT_ID=${TENANT_ID}" >> "$ENV_FILE"

META_DIR="/etc/smart-home-os"
if [[ -w /etc ]] || [[ "$(id -u)" -eq 0 ]]; then
  sudo mkdir -p "$META_DIR"
  echo "{\"tenant_id\":\"${TENANT_ID}\",\"serial\":\"${SERIAL}\",\"display_name\":\"${DISPLAY_NAME}\"}" | \
    sudo tee "$META_DIR/device.json" >/dev/null
fi

echo "Provision OK: tenant=${TENANT_ID} → ${TENANT_FILE}"
echo "Далі: cd edge && docker compose up -d --build"
