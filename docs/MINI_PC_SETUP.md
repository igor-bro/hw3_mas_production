# Mini PC — clean-disk install

## OS and base packages

1. Ubuntu Server **24.04 LTS** (or Desktop) on SSD.
2. SSH + Ethernet.
3. Docker + git (host Python not required).

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y git curl
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker "$USER"
# reconnect SSH
```

## Smart Home OS edge

```bash
git clone https://github.com/igor-bro/smart-home-multi-agent-system.git /opt/smart-home-os
cd /opt/smart-home-os/edge
cp .env.example .env
nano .env   # MISTRAL_API_KEY, TELEGRAM_*, TENANT_ID=kushneruk_home
chmod +x first-run.sh install.sh oem-provision.sh
./first-run.sh
```

Autostart:

```bash
sudo cp /opt/smart-home-os/edge/systemd/smart-home-os.service /etc/systemd/system/
sudo systemctl enable --now smart-home-os
```

## Verify

```bash
curl http://127.0.0.1:8080/health
curl http://127.0.0.1:8080/status
```

Then use the Telegram bot or `POST /chat`.

## Extend without reinstalling the OS

| Change | File / action |
|--------|----------------|
| Devices | `tenants/{id}.yaml` → `devices:` → `docker compose restart` |
| Bills / tariff | YAML: `energy_tariff`, `default_bill_period`, `rag_notes` |
| HITL policies | YAML: `hitl.*` |
| New agent | MAS code + `allowed_agents` → `docker compose up -d --build` |
| Real IoT | Home Assistant (MVP Phase 3) |

Full edge README: [../edge/README.md](../edge/README.md).
