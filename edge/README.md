# Smart Home OS — Edge (mini PC)

Локальний запуск MAS на mini PC: **1 дім = 1 Docker Compose**, Telegram для чату та HITL, той самий образ масштабується на OEM-поставку клієнтам.

Чистий диск → [docs/MINI_PC_SETUP.md](../docs/MINI_PC_SETUP.md).

## Швидкий старт (перший користувач — ви)

### Варіант A: Linux mini PC (рекомендовано)

```bash
curl -fsSL https://raw.githubusercontent.com/igor-bro/hw3_mas_production/main/edge/install.sh | bash
```

Або вручну:

```bash
git clone https://github.com/igor-bro/hw3_mas_production.git /opt/smart-home-os
cd /opt/smart-home-os/edge
cp .env.example .env
# Відредагуйте: MISTRAL_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_OWNER_CHAT_ID
./first-run.sh
```

Перевірка:

```bash
curl http://127.0.0.1:8080/health
curl http://127.0.0.1:8080/status
curl -X POST http://127.0.0.1:8080/chat \
  -H 'Content-Type: application/json' \
  -d '{"query":"Чому котел SE-23?"}'
```

### Варіант B: Windows (розробка перед flash на mini PC)

```powershell
cd hw3_mas_production
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r edge/requirements-edge.txt
copy edge\.env.example edge\.env
# MISTRAL_API_KEY у .env або edge\.env
$env:SMART_HOME_DATA = ".\data"
$env:TENANT_ID = "kushneruk_home"
python -m uvicorn edge.gateway:app --host 127.0.0.1 --port 8080
```

Tenant для першого дому: `tenants/kushneruk_home.yaml` (`TENANT_ID=kushneruk_home`).

## Telegram (чат + HITL)

1. Створіть бота через [@BotFather](https://t.me/BotFather) → `TELEGRAM_BOT_TOKEN`
2. Дізнайтесь свій chat id ([@userinfobot](https://t.me/userinfobot)) → `TELEGRAM_OWNER_CHAT_ID`
3. Додайте в `edge/.env`, перезапустіть: `docker compose restart`

Ризикові дії (unlock, deposit, save_report) → кнопки **Approve / Reject** у Telegram.

## OEM: продаж mini PC з готовою ОС

Один клієнт = один tenant + один volume даних.

### Factory workflow

```text
1. Golden image Ubuntu + Docker + smart-home-os-edge:latest (docker pull/build)
2. oem-provision.sh --tenant client_xyz --name "Клієнт XYZ" --serial SHOS-00042
3. edge/.env: MISTRAL_API_KEY (ваш proxy) + TELEGRAM_* клієнта
4. docker compose up -d
5. Запакувати disk image → відвантажити mini PC
```

```bash
cd /opt/smart-home-os/edge
sudo ./oem-provision.sh \
  --tenant client_ivanenko \
  --name "Іваненко Smart Home" \
  --serial SHOS-00042 \
  --devices lock_front,alarm_main,boiler
docker compose up -d --build
```

Метадані пристрою: `/etc/smart-home-os/device.json` (tenant_id, serial).

### Автозапуск після reboot

```bash
sudo cp edge/systemd/smart-home-os.service /etc/systemd/system/
sudo systemctl enable --now smart-home-os
```

## Архітектура edge

```text
┌──────────── mini PC (LAN) ────────────┐
│  Telegram ←→ hitl_telegram (async)    │
│  LAN HTTP  ←→ gateway :8080           │
│       ↓                               │
│  mas_langgraph + SqliteSaver (/data)  │
│  tenants/{id}.yaml                    │
└───────────────────────────────────────┘
          │ HTTPS (лише LLM)
          ▼
     Mistral API (cloud)
```

Принцип: **керування пристроями та HITL — лише на edge**, хмара — LLM (див. [docs/MVP.md](../docs/MVP.md)).

## API

| Method | Path      | Опис                                      |
| ------ | --------- | ----------------------------------------- |
| GET    | `/health` | liveness                                  |
| GET    | `/status` | tenant, devices, telegram                 |
| POST   | `/chat`   | `{"query":"...", "user_id":"owner-1"}`    |
| POST   | `/hitl`   | `{"approved": true, "user_id":"owner-1"}` |

Дані персистять у Docker volume `smart-home-data` → `/data` (DB, Chroma, ledgers, trajectory).

## Оновлення

```bash
cd /opt/smart-home-os
git pull
cd edge && docker compose up -d --build
```

## Наступні кроки (MVP Phase 3)

- Home Assistant MCP (`HA_URL`, `HA_TOKEN`)
- Web onboarding wizard → `tenants/{id}.yaml`
- Cloud LLM gateway (без device API)
