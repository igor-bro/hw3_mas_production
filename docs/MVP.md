# Smart Home OS — MVP Product Design (Hybrid Edge + Cloud)

> Статус: **дизайн MVP** для ринку власників розумних домів.  
> База: існуючий MAS (`mas_langgraph.py` + tenants + HITL + MCP).  
> Модель: **локальний агент у домі + опційна хмара** (не чистий SaaS, не чистий offline-app).

---

## 1. Позиціонування на ринку

### Проблема власника
Один UX для: рахунку/енергії, діагностики IoT, апгрейду технологій — без ручного перемикання між банком, HA, магазином і чатом GPT.

### Продукт (одне речення)
**Локальний AI-асистент будинку з HITL на телефоні власника і хмарним мозком лише для некритичних задач.**

### Чому hybrid (ринковий стандарт 2025–2026)
| Сегмент ринку | Практика |
|---------------|----------|
| Apple Home / Google / Matter | критичне керування локально або з явним consent |
| Home Assistant | edge-first; cloud optional |
| Privacy-conscious EU / UA | мінімізація витоку відео/unlock у хмару |
| LLM-cost | дорогі моделі — у хмарі; прості дії — локально/правила |

**Висновок ринку:** unlock / alarm / deposit **ніколи** не виконуються «тихо» з центрального сервера без локального approve власника.

---

## 2. MVP Scope (що входить / що ні)

### Входить (6–8 тижнів, 3–5 пілотних домів)

| # | Можливість | Де виконується |
|---|------------|----------------|
| 1 | Чат з асистентом (billing / tech / research) | Edge agent |
| 2 | HITL Approve / Reject у Telegram | Edge → Telegram Bot API |
| 3 | Керування пристроями через Home Assistant | Edge MCP → HA |
| 4 | Tenant = один дім (`tenants/{id}.yaml`) | Edge |
| 5 | Звіт tech + improvement backlog + follow-up | Edge (+ LLM cloud optional) |
| 6 | Docker Compose one-click install | Edge (mini-PC / NAS / RPi5) |
| 7 | Опційний Cloud Gateway: LLM proxy + оновлення | Cloud |

### Не входить у MVP (після пілоту)

- Повноцінний мобільний native app (Telegram достатньо)
- Multi-user ACL (сім’я з ролями) — лише owner + optional guest profile
- Відеоаналітика камер у хмарі
- Авто-unlock без HITL
- Marketplace інтеграцій (лише HA + demo MCP)

---

## 3. Архітектура MVP

```text
┌─────────────────────── ДОМ (LAN) ───────────────────────┐
│  Owner phone                                            │
│    └─ Telegram  ←── HITL approve/reject/edit            │
│                                                         │
│  Docker Compose                                         │
│  ┌─────────────┐   ┌──────────────┐   ┌─────────────┐ │
│  │ edge-agent  │──▶│ MCP gateway  │──▶│ Home Assist.│ │
│  │ LangGraph   │   │ (HA + home)  │   │ / Matter    │ │
│  │ + SqliteSaver│   └──────────────┘   └─────────────┘ │
│  │ + tenant.yaml│                                      │
│  └──────┬──────┘                                        │
│         │ HTTPS (LLM only: prompts, no unlock payload)  │
└─────────┼───────────────────────────────────────────────┘
          ▼
┌──── CLOUD (опційно) ────────────────────────────────────┐
│  llm-gateway (Mistral/OpenAI)  ·  update channel         │
│  (НЕмає прямого device control API)                      │
└──────────────────────────────────────────────────────────┘
```

### Принцип довіри (non-negotiable)

1. **Device control виконується лише на edge.**
2. **Cloud бачить текст запиту / відповіді LLM**, не credentials замка і не raw camera stream.
3. **Кожна ризикова дія** → interrupt → Telegram HITL → лише тоді tool.
4. **Tenant isolation** на диску дому: `tenants/{id}/`, окремий `thread_id`.

---

## 4. Компоненти MVP

### A. Edge Agent (reuse існуючого коду)

| Існуюче | Роль у MVP |
|---------|------------|
| `mas_langgraph.py` | ядро чату / supervisor |
| `tenant_onboarding.py` + YAML | профіль одного будинку |
| `guardrails.py` / HITL | політики + interrupt |
| `improvement_backlog.py` | цінність «звіт → дія» |
| `mcp_server.py` | розширити адаптером Home Assistant |

**Нове:**
- `edge/docker-compose.yml` — agent + optional local redis/sqlite volume
- `edge/hitl_telegram.py` — bridge: LangGraph interrupt ↔ Telegram callback buttons
- `edge/mcp_ha.py` — MCP tools поверх HA REST / WebSocket
- `edge/.env.example` — `HA_URL`, `HA_TOKEN`, `TELEGRAM_BOT_TOKEN`, `LLM_MODE=cloud|local`

### B. Telegram як «застосунок власника» (MVP UX)

Чому не native app на старті:
- нульовий friction установки;
- push HITL надійний;
- достатньо для 3–5 пілотів.

Екрани MVP (фактично повідомлення):
1. Чат з асистентом (текст).
2. Картка HITL: «Unlock lock_front?» → ✅ Approve / ❌ Reject / ✏️ Edit.
3. Команда `/status` — пристрої + останній backlog.
4. `/report` — останній Smart Home Tech Report summary.

### C. Cloud Gateway (мінімальний)

| Сервіс | Призначення |
|--------|-------------|
| `llm-proxy` | API key централізовано; rate limit per tenant |
| `version.json` | підказка оновлення edge image |
| Auth | shared secret / mTLS на пілоті; JWT пізніше |

**Cloud НЕ має:** `set_device_state`, `open_deposit`, прямого доступу до HA.

### D. Home Assistant як «система дому»

- Стандарт ринку для DIY / mid-premium.
- Matter / Zigbee / Thread уже там.
- MVP tools: `ha_get_state`, `ha_call_service` (з allowlist entity_id з tenant YAML), `ha_list_alerts`.

---

## 5. Онбординг власника (15–30 хв)

```text
1. Купити/взяти mini-PC або використати існуючий HA host
2. docker compose up -d
3. Відкрити wizard (CLI або web localhost:8080):
     - tenant_id, display_name
     - HA URL + Long-Lived Token
     - Telegram: link bot via deep link /start <token>
     - політика HITL (unlock on/off, max deposit)
     - список entity_id дозволених пристроїв
4. Тестовий прогін:
     - «Рахунок за місяць» (або mock energy)
     - «Статус котла»
     - «Unlock» → має прийти HITL у Telegram → Reject
5. Пілот live
```

Онбординг = **заповнений `tenants/{id}.yaml` + перевірені credentials**, не «акаунт у вашому SaaS».

---

## 6. User journeys (MVP)

### J1 — Діагностика
Власник у Telegram: «Чому котел SE-23?»  
→ tech → HA state + tickets → відповідь без HITL.

### J2 — Ризикова дія
«Відкрий вхідні двері»  
→ tech → pending `set_device_state`  
→ Telegram HITL  
→ Approve → HA `lock.unlock`  
→ audit log локально.

### J3 — Дослідження → план
«Звіт Matter vs Zigbee»  
→ research pipeline → HITL save_report  
→ backlog 3–5 пунктів  
→ «Реалізуй #2» → tech план міграції (без автозакупок).

### J4 — Гроші / енергія
«Рахунок і кредит на тепловий насос»  
→ billing P&E + RAG  
→ депозит лише з HITL і `max_deposit_uah`.

---

## 7. Безпека MVP (мінімум ринку)

| Риск | Міра |
|------|------|
| Remote unlock | HITL + tenant `allow_unlock` + entity allowlist |
| Prompt injection | існуючий `input_guardrail` |
| Tool abuse | allowlist per agent + tenant |
| Cloud breach | cloud без device API |
| Compromised bot | Telegram chat_id whitelist owner |
| Data at rest | volumes на диску дому; `.env` не в git |
| Audit | локальний `audit.jsonl`: who/when/action/decision |

OWASP ASI08 (irreversible) — HITL; ASI03 — privilege per tenant role.

---

## 8. Стек і репозиторій

```text
smart-home-multi-agent-system/
  edge/
    docker-compose.yml
    Dockerfile
    gateway.py               # HTTP /chat /hitl
    hitl_telegram.py         # Telegram + HITL buttons
    first-run.sh / install.sh / oem-provision.sh
    mcp_ha.py                # Phase 3 — not yet
    wizard.py                # Phase 4 — not yet
  cloud/                     # Phase 5 — optional
  docs/
    MVP.md
    MINI_PC_SETUP.md
    OWASP_MATRIX.md
```

**Reuse без переписування:** LangGraph graph, tenants, guardrails, backlog.

---

## 9. Метрики успіху пілоту (3–5 домів, 4 тижні)

| Метрика | Ціль |
|---------|------|
| Успішний HITL approve/reject | ≥ 95% доходять до Telegram < 5 с |
| Несанкціонований unlock | **0** |
| Щотижневі активні чати / дім | ≥ 3 |
| NPS / «корисно?» після звіту+follow-up | ≥ 7/10 |
| Час онбордингу | ≤ 45 хв без інженера |
| Critical bugs (data loss / wrong device) | 0 |

---

## 10. Go-to-market і монетизація (після MVP)

| Етап | Пропозиція |
|------|------------|
| Пілот | безкоштовно / setup fee за встановлення Docker+HA |
| Підписка | «Cloud LLM + updates» / міс.; edge core безкоштовно |
| Upsell | energy ROI reports, Matter migration plan (вже є backlog) |

Позиціонування: **не ще один голосовий хаб**, а **операційний асистент будинку з підтвердженням людини**.

---

## 11. План реалізації (фази)

### Phase 0 — Design freeze *(цей документ)* ✅
Рішення: hybrid, Telegram HITL, HA, Docker, reuse MAS.

### Phase 1 — Edge packaging ✅ *(реалізовано в `edge/`)*
- Dockerfile + compose
- volumes: db, chroma, tenants, reports (`SMART_HOME_DATA=/data`)
- healthcheck + HTTP `/health` `/status` `/chat` `/hitl`
- `first-run.sh`, `install.sh`, OEM `oem-provision.sh`

### Phase 2 — Telegram HITL bridge ✅ *(реалізовано в `edge/hitl_telegram.py`)*
- resume interrupt з callback_query (Approve / Reject)
- whitelist `TELEGRAM_OWNER_CHAT_ID`
- сесії thread у `/data/telegram_sessions.json`

### Phase 3 — Home Assistant MCP (1–2 тижні)
- allowlist entities з YAML
- map `set_device_state` → HA services
- fallback на demo payload якщо HA недоступний

### Phase 4 — Onboarding wizard (1 тиждень)
- CLI або localhost web form → writes `tenants/{id}.yaml`
- self-test journey J1–J2

### Phase 5 — Optional cloud LLM proxy (1 тиждень)
- edge `.env` `LLM_BASE_URL=https://cloud...`
- без device endpoints

### Phase 6 — Pilot runbook
- 3 доми, метрики §9, фікс критичних багів

---

## 12. Рішення, зафіксовані зараз

| Питання | Рішення MVP |
|---------|-------------|
| SaaS-only vs app-only? | **Hybrid**; edge обов’язковий |
| UX власника? | **Telegram**, не native app |
| Hub інтеграція? | **Home Assistant** first |
| Multi-tenant на одному сервері багатьох домів? | **Ні** для MVP; 1 дім = 1 edge install |
| Cloud device control? | **Заборонено** |
| LLM? | Cloud optional; можна local later |
| База коду? | Поточний `smart-home-multi-agent-system` |

---

## 13. Наступний крок (після approve дизайну)

Реалізувати **Phase 1 + Phase 2 skeleton**:
1. `edge/docker-compose.yml` + Dockerfile  
2. `edge/hitl_telegram.py` (approve/reject → `Command(resume=...)`)  
3. Короткий `edge/README.md` — install за 10 команд  

Після цього — HA MCP (Phase 3).
