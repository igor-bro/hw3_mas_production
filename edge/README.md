# Smart Home OS — Edge (mini PC)

Run the MAS on a mini PC: **one home = one Docker Compose**, Telegram for chat and HITL, same image for OEM delivery.

Clean disk → [docs/MINI_PC_SETUP.md](../docs/MINI_PC_SETUP.md).

## Quick start (first user — you)

### Option A: Linux mini PC (recommended)

```bash
curl -fsSL https://raw.githubusercontent.com/igor-bro/smart-home-multi-agent-system/main/edge/install.sh | bash
```

Or manually:

```bash
git clone https://github.com/igor-bro/smart-home-multi-agent-system.git /opt/smart-home-os
cd /opt/smart-home-os/edge
cp .env.example .env
# Edit: MISTRAL_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_OWNER_CHAT_ID
./first-run.sh
```

Verify:

```bash
curl http://127.0.0.1:8080/health
curl http://127.0.0.1:8080/status
curl -X POST http://127.0.0.1:8080/chat \
  -H 'Content-Type: application/json' \
  -d '{"query":"Чому котел SE-23?"}'
```

### Option B: Windows / local (before flashing a mini PC)

```bash
cd smart-home-multi-agent-system
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt -r edge/requirements-edge.txt
cp edge/.env.example edge/.env
# Set MISTRAL_API_KEY in .env or edge/.env
export SMART_HOME_DATA=./data
export TENANT_ID=kushneruk_home
python -m uvicorn edge.gateway:app --host 127.0.0.1 --port 8080
```

First-home tenant: `tenants/kushneruk_home.yaml` (`TENANT_ID=kushneruk_home`).

## Telegram (chat + HITL)

1. Create a bot via [@BotFather](https://t.me/BotFather) → `TELEGRAM_BOT_TOKEN`
2. Get your chat id ([@userinfobot](https://t.me/userinfobot)) → `TELEGRAM_OWNER_CHAT_ID`
3. Put them in `edge/.env`, restart: `docker compose restart`

Risky actions (unlock, deposit, save_report) → **Approve / Reject** buttons in Telegram.

## OEM: mini PC with a ready image

One client = one tenant + one data volume.

### Factory workflow

```text
1. Golden image Ubuntu + Docker + smart-home-os-edge:latest (docker pull/build)
2. oem-provision.sh --tenant client_xyz --name "Client XYZ" --serial SHOS-00042
3. edge/.env: MISTRAL_API_KEY (your proxy) + client TELEGRAM_*
4. docker compose up -d
5. Package disk image → ship mini PC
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

Device metadata: `/etc/smart-home-os/device.json` (tenant_id, serial).

### Autostart after reboot

```bash
sudo cp edge/systemd/smart-home-os.service /etc/systemd/system/
sudo systemctl enable --now smart-home-os
```

## Edge architecture

```text
┌──────────── mini PC (LAN) ────────────┐
│  Telegram ←→ hitl_telegram (async)    │
│  LAN HTTP  ←→ gateway :8080           │
│       ↓                               │
│  mas_langgraph + SqliteSaver (/data)  │
│  tenants/{id}.yaml                    │
└───────────────────────────────────────┘
          │ HTTPS (LLM only)
          ▼
     Mistral API (cloud)
```

Principle: **device control and HITL stay on the edge**; the cloud is for the LLM only (see [docs/MVP.md](../docs/MVP.md)).

## API

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | liveness |
| GET | `/status` | tenant, devices, telegram |
| POST | `/chat` | `{"query":"...", "user_id":"owner-1"}` |
| POST | `/hitl` | `{"approved": true, "user_id":"owner-1"}` |

Data persists in Docker volume `smart-home-data` → `/data` (DB, Chroma, ledgers, trajectory).

## Updates

```bash
cd /opt/smart-home-os
git pull
cd edge && docker compose up -d --build
```

## Next steps (MVP Phase 3+)

- Home Assistant MCP (`HA_URL`, `HA_TOKEN`)
- Web onboarding wizard → `tenants/{id}.yaml`
- Cloud LLM gateway (no device API)
