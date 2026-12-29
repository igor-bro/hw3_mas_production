#!/usr/bin/env bash
# One-liner install на Ubuntu mini PC (Docker + Smart Home OS edge)
set -euo pipefail

REPO_URL="${SMART_HOME_REPO:-https://github.com/igor-bro/smart-home-multi-agent-system.git}"
INSTALL_DIR="${SMART_HOME_INSTALL_DIR:-/opt/smart-home-os}"

echo "== Smart Home OS edge install → $INSTALL_DIR"

if ! command -v docker >/dev/null 2>&1; then
  echo "Встановлення Docker..."
  curl -fsSL https://get.docker.com | sh
  sudo usermod -aG docker "$USER" || true
fi

if [[ ! -d "$INSTALL_DIR/.git" ]]; then
  sudo mkdir -p "$INSTALL_DIR"
  sudo chown "$USER:$USER" "$INSTALL_DIR"
  git clone "$REPO_URL" "$INSTALL_DIR"
else
  git -C "$INSTALL_DIR" pull --ff-only || true
fi

cd "$INSTALL_DIR/edge"
chmod +x first-run.sh oem-provision.sh 2>/dev/null || true
./first-run.sh

if [[ -f "$INSTALL_DIR/edge/systemd/smart-home-os.service" ]]; then
  echo ""
  echo "Опційно: автозапуск через systemd"
  echo "  sudo cp edge/systemd/smart-home-os.service /etc/systemd/system/"
  echo "  sudo systemctl enable --now smart-home-os"
fi

echo "Готово."
