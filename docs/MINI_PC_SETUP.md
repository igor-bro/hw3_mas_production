# Mini PC — встановлення з чистого диска

## ОС і база

1. Ubuntu Server **24.04 LTS** (або Desktop) на SSD.
2. SSH + Ethernet.
3. Docker + git (Python на хості не потрібен).

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y git curl
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker "$USER"
# reconnect SSH
```

## Smart Home OS edge

```bash
git clone https://github.com/igor-bro/hw3_mas_production.git /opt/smart-home-os
cd /opt/smart-home-os/edge
cp .env.example .env
nano .env   # MISTRAL_API_KEY, TELEGRAM_*, TENANT_ID=kushneruk_home
chmod +x first-run.sh install.sh oem-provision.sh
./first-run.sh
```

Автозапуск:

```bash
sudo cp /opt/smart-home-os/edge/systemd/smart-home-os.service /etc/systemd/system/
sudo systemctl enable --now smart-home-os
```

## Перевірка

```bash
curl http://127.0.0.1:8080/health
curl http://127.0.0.1:8080/status
```

Далі — Telegram-бот або `POST /chat`.

## Розширення без перевстановлення ОС

| Зміна | Файл / дія |
|-------|------------|
| Пристрої | `tenants/{id}.yaml` → `devices:` → `docker compose restart` |
| Рахунки / тариф | YAML: `energy_tariff`, `default_bill_period`, `rag_notes` |
| HITL-політики | YAML: `hitl.*` |
| Новий агент | код MAS + `allowed_agents` → `docker compose up -d --build` |
| Реальний IoT | Home Assistant (Phase 3 MVP) |

Повний edge README: [../edge/README.md](../edge/README.md).
