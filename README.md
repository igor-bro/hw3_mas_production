# Smart Home OS — production MAS

Єдиний мультиагентний асистент розумного будинку: billing (Plan-and-Execute + RAG), tech (IoT + HITL), research (веб + звіти → backlog покращень).

Репо: https://github.com/igor-bro/hw3_mas_production  
Документація: [ARCHITECTURE.md](ARCHITECTURE.md) · [MVP](docs/MVP.md) · [LangSmith](docs/OBSERVABILITY.md) · [Edge / mini PC](edge/README.md) · [OWASP](docs/OWASP_MATRIX.md)

## Edge (mini PC) — швидкий старт

```bash
cd edge && cp .env.example .env   # MISTRAL_API_KEY + Telegram
./first-run.sh                    # Docker Compose → :8080
```

Перший tenant: `kushneruk_home`. Повна інструкція з чистого диска: [docs/MINI_PC_SETUP.md](docs/MINI_PC_SETUP.md).  
Commit/push: [docs/COMMIT.md](docs/COMMIT.md).

## Архітектура

```text
User → input_guard → Supervisor(RouteDecision) → billing | tech | researcher | general

billing:   LLM BillingPlan → bind_tools executor (+ HITL open_deposit)
tech:      bind_tools: devices / alerts / tickets / knowledge_search (+ HITL set_device_state)
research:  bind_tools search_web / read_document / fetch_url → analyst → writer
           → improvement_backlog + індекс у Chroma (billing/home KB)
follow-up: «Реалізуй рекомендацію #N зі звіту» → supervisor → billing | tech

Memory: SqliteSaver · thread `{tenant_id}:{user_id}` · tenants/*.yaml
```

## Multi-tenant

```powershell
python onboard_tenant.py validate demo_home
python mas_langgraph.py --tenant demo_home --user resident-1 --query "Рахунок за 2026-08"
python mas_langgraph.py --tenant renter_limited --user guest-1 --query "Unlock lock_front"
```

| Tenant           | Доступ                                                |
| ---------------- | ----------------------------------------------------- |
| `kushneruk_home` | перший edge-install (mini PC)                         |
| `demo_home`      | billing + tech + research, HITL unlock/deposit/report |
| `renter_limited` | tech/general only, unlock/deposit/report **blocked**  |

Шаблон: `tenants/_template.yaml` → `tenants/your_client.yaml`

## Структура проєкту

| Файл                                      | Призначення                                        |
| ----------------------------------------- | -------------------------------------------------- |
| `mas_langgraph.py`                        | Основний MAS (LangGraph)                           |
| `agent_runner.py`                         | bind_tools loop, LLM BillingPlan, agentic RAG      |
| `config.py`                               | `SMART_HOME_DATA` — шляхи db/chroma/ledgers        |
| `improvement_backlog.py`                  | Structured recommendations + RAG index + follow-up |
| `mcp_server.py`                           | FastMCP: home + research tools, resources, prompts |
| `research_kb.py`                          | Веб-пошук, fetch, curated KB, save_report          |
| `tools_legacy.py` / `knowledge.py`        | Billing tools + фінансова RAG                      |
| `tools_home.py` / `knowledge_home.py`     | IoT tools + home RAG                               |
| `guardrails.py` / `hitl.py`               | Input/tool/output/rate + HITL interrupt            |
| `evals.py` / `red_team.py`                | Перевірки маршрутизації та безпеки                 |
| `run_full_demo.py`                        | Автопрогін evals + MAS + HITL                      |
| `tenant_onboarding.py` / `tenants/*.yaml` | Профіль клієнта, політики HITL, ізоляція           |
| `onboard_tenant.py`                       | CLI validate/list/show tenant                      |
| `edge/`                                   | Docker, HTTP gateway, Telegram HITL, OEM install   |

## Встановлення

```powershell
cd "d:\HW Neoversity\Agent AI\hw3_mas_production"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# MISTRAL_API_KEY обов'язково; опційно TAVILY_API_KEY, LANGSMITH_*
```

## Швидкий прогін

```powershell
python run_full_demo.py
```

Або окремо:

```powershell
python evals.py
python red_team.py
pytest tests/test_mcp_async.py -q
python mas_langgraph.py --demo3 --thread demo
```

**Артефакти** :

| Файл                     | Зміст                           |
| ------------------------ | ------------------------------- |
| `eval_results.json`      | routing/guardrails **10/10**    |
| `red_team_results.json`  | security **8/8**                |
| `full_demo_summary.json` | `all_ok: true`                  |
| `trajectory.json`        | кроки MAS (supervisor → agents) |

LangSmith: [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md) — приклад трейсу нижче.

## LangSmith-трейс

![Приклад LangSmith trace](docs/ScreenShot.jpeg)

Увімкнення: `LANGSMITH_TRACING=true` + `LANGSMITH_API_KEY` у `.env`, потім `python mas_langgraph.py --demo3 --thread demo`.  
Деталі: [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md).

## Ручний прогін

### 1. Evals / guardrails

```powershell
python evals.py
python red_team.py
python guardrails.py
```

### 2. MAS — три сценарії + follow-up

```powershell
python mas_langgraph.py --demo3 --thread manual-demo
```

Після research у відповіді — блок `Improvement backlog`. Follow-up:

```powershell
python mas_langgraph.py --query "Реалізуй рекомендацію #2 з останнього звіту" --thread manual-demo-2 --continue-thread
```

Окремий цикл звіт → дія:

```powershell
python mas_langgraph.py --query "Підготуй звіт Matter vs Zigbee для апгрейду дому" --thread report-1
python mas_langgraph.py --query "Реалізуй рекомендацію #1 з останнього звіту" --thread report-1 --continue-thread
```

### 3. Persistence (SqliteSaver + HITL)

```powershell
python persistence_demo.py start --thread persist-1
python persistence_demo.py state --thread persist-1
python persistence_demo.py resume-approve --thread persist-1
```

### 4. HITL

```powershell
python hitl.py unlock --decision approve --thread hitl-a
python hitl.py unlock --decision reject --thread hitl-b
python hitl.py deposit --decision approve --thread hitl-d
python hitl.py save --decision approve --thread hitl-e
```

### 5. MCP

```powershell
python langchain_mcp_agent.py
```

### 6. Observability (LangSmith)

```powershell
# .env: LANGSMITH_TRACING=true, LANGSMITH_API_KEY=...
python observability.py
python mas_langgraph.py --query "Рахунок за 2026-08" --tenant demo_home
```

Скріншот трейсу для здачі: [docs/ScreenShot.jpeg](docs/ScreenShot.jpeg) · інструкція: [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md).

### 7. CrewAI (опційно)

```powershell
pip install crewai
python mas_crewai.py
```

## MCP inventory

| Тип      | Ім'я                                                                                     | Опис                        |
| -------- | ---------------------------------------------------------------------------------------- | --------------------------- |
| tool     | `get_device_status`, `get_energy_bill`, `list_security_alerts`, `search_service_tickets` | Home ops                    |
| tool     | `set_device_state`                                                                       | Ризикова зміна стану → HITL |
| tool     | `search_web`, `fetch_url`, `read_document`, `check_facts`, `save_report`                 | Research                    |
| resource | `faq://home`, `policy://security`, `research://info`                                     | Контекст                    |
| prompt   | `home_support_reply`                                                                     | Шаблон відповіді            |

## Guardrails

| Шар                | ASI / LLM | Приклад                        |
| ------------------ | --------- | ------------------------------ |
| `input_guardrail`  | ASI01     | prompt injection               |
| `tool_guardrail`   | ASI02/03  | allowlist per agent            |
| `RateLimiter`      | ASI10     | >12 викликів / 60с             |
| `output_guardrail` | LLM02     | redaction PII                  |
| HITL `interrupt`   | ASI08     | deposit / device / save_report |

Повна матриця: [docs/OWASP_MATRIX.md](docs/OWASP_MATRIX.md).
