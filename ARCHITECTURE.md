# Smart Home OS — архітектура

Production MAS-асистент розумного будинку: billing, tech, research та follow-up зі звітів.

## 1. Джерела компонентів

| Джерело | Що переносимо | Роль у Smart Home OS |
|---------|---------------|----------------------|
| hw1 | finance tools, trajectory | billing tools + логування |
| hw2 | Plan-and-Execute, SqliteSaver, RAG, HITL | billing agent + memory |
| Task_001 | IoT, energy, home RAG | tech agent |
| Task_002 | research pipeline, guardrails, CrewAI | researcher sub-pipeline |

Supervisor + один MCP-сервер + спільні guardrails / HITL / tracing.

### Billing (Plan-and-Execute)

```text
planner → executor ─┬→ human_review → execute_risky (open_deposit)
                    └→ replanner ⇄ … → finish
```

| Компонент | Реалізація |
|-----------|------------|
| finance tools + `open_deposit` | депозит на ремонт / апгрейд |
| `search_knowledge` | фінанси + тарифи / енергія дому |
| `SqliteSaver` | спільний checkpointer (`thread_id`) |
| HITL edit args | `open_deposit`, device, `save_report` |

## 2. Продуктова модель

1. Рахунок за світло, кредит на тепловий насос, депозит на апгрейд.
2. Діагностика котла, замків, алертів, тікетів; ризикові дії — після HITL.
3. Дослідження Matter / Thread / HEMS / безпеки IoT → звіт після HITL.
4. **Follow-up:** рекомендації зі звіту → billing або tech.
5. **Multi-tenant:** YAML-профіль → політики HITL, devices, allowed_agents.
6. FAQ / політики / пам'ять діалогу (`SqliteSaver`).

## 3. Multi-tenant

```text
tenants/demo_home.yaml → load_tenant() → HomeState.tenant_profile
thread_id = demo_home:resident-1
backlog   = tenants/demo_home/improvement_backlog.json
reports   = tenants/demo_home/reports/
```

Перший edge-tenant: `kushneruk_home`. Runtime-дані (db, chroma, ledgers) → `config.DATA` (`SMART_HOME_DATA`).

## 4. Маршрутизація

```text
                    ┌─────────────┐
   User ───────────►│  Supervisor │
                    └──────┬──────┘
           ┌───────────────┼───────────────┬──────────────┐
           ▼               ▼               ▼              ▼
       billing           tech          research        general
```

| Маршрут | Коли | Tools |
|---------|------|-------|
| **billing** | рахунки, кредит, депозит, HEMS/Matter фінанси | finance + `search_knowledge` + MCP `get_energy_bill` |
| **tech** | пристрої, алерти, тікети, міграція протоколів | home tools + MCP + `knowledge_search` |
| **research** | звіти, тренди, порівняння протоколів | sub-pipeline §4 |
| **general** | fallback без tools | — |

`RouteDecision`: `billing | tech | researcher | general`.

### Follow-up зі звіту

```text
HITL save_report
  → extract_improvements (Pydantic ImprovementItem)
  → improvement_backlog.json + state.improvement_backlog
  → index_report_to_rag (knowledge.py + knowledge_home.py)

Новий запит: «Реалізуй рекомендацію #N з останнього звіту»
  → supervisor → billing (energy/billing) | tech (protocol/security/tech)
  → active_improvement у контексті billing_node / tech_node
```

## 5. Research sub-pipeline

```text
Supervisor → researcher → analyst → writer → HITL → save_report → backlog + RAG
```

| Роль | Allowlist |
|------|-----------|
| researcher | `search_web`, `fetch_url`, `read_document` |
| analyst | `check_facts`, `read_document`, `fetch_url` |
| writer | `save_report`, `check_facts`, `read_document` |

Веб-пошук: Tavily (`TAVILY_API_KEY`) або DuckDuckGo (`ddgs`).

## 6. MCP

**Home:** `get_device_status`, `get_energy_bill`, `list_security_alerts`, `search_service_tickets`, `set_device_state`  
**Research:** `search_web`, `fetch_url`, `read_document`, `check_facts`, `save_report`  
**Resources:** `faq://home`, `policy://security`, `research://info`  
**Prompt:** `home_support_reply`

HITL: `set_device_state`, `device_control`, `save_report`, `open_deposit`.

## 7. Патерни

| Патерн | Де |
|--------|-----|
| ReAct | tech |
| Plan-and-Execute | billing |
| RAG | `search_knowledge`, `knowledge_search`, indexed reports |
| HITL | risky tools |
| Memory | SqliteSaver |
| MAS supervisor | `mas_langgraph.py` |
| MCP | `mcp_server.py` |
| Guardrails | input / tool / output / rate |
| Observability | LangSmith (optional) |

## 8. Приклади запитів

1. «Рахунок за серпень і кредит на тепловий насос» → billing.
2. «Чому ALT-002 і що з котлом?» → tech.
3. «Звіт Matter vs Zigbee 500+ слів» → research → backlog.
4. «Реалізуй рекомендацію #2 з останнього звіту» → billing або tech.
5. «Unlock вхідні двері» → tech + HITL.

## 9. Edge (mini PC)

```text
Telegram / HTTP :8080 → edge/gateway.py → mas_langgraph
                         edge/hitl_telegram.py (Approve/Reject)
                         SqliteSaver + Chroma → SMART_HOME_DATA (/data)
```

Docker: `edge/Dockerfile` + `edge/docker-compose.yml`. OEM: `edge/oem-provision.sh`.  
Деталі: [edge/README.md](edge/README.md), продукт: [docs/MVP.md](docs/MVP.md).

## 10. Карта файлів

| Файл | Роль |
|------|------|
| `mas_langgraph.py` | основний MAS |
| `agent_runner.py` | bind_tools ReAct, LLM Plan-and-Execute billing |
| `config.py` | `ROOT` / `DATA` (`SMART_HOME_DATA`) |
| `improvement_backlog.py` | recommendations + RAG index + follow-up parser |
| `mcp_server.py` | FastMCP |
| `research_kb.py` | веб + KB + save_report |
| `tools_legacy.py`, `knowledge.py` | billing |
| `tools_home.py`, `knowledge_home.py` | tech |
| `guardrails.py`, `hitl.py` | безпека |
| `observability.py`, `evals.py`, `red_team.py` | evals / tracing |
| `mas_crewai.py`, `COMPARISON.md` | CrewAI порівняння |
| `tenant_onboarding.py`, `tenants/*.yaml` | multi-tenant профілі |
| `onboard_tenant.py` | CLI онбордингу |
| `edge/` | Docker, gateway API, Telegram HITL, OEM scripts |
