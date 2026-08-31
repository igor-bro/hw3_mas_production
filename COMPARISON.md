# Порівняння LangGraph vs CrewAI (Smart Home OS)

Вимірювання на репо `hw3_mas_production` (Windows dev / mini PC edge), дата зведення: 2026-08.

## Метрики якості (автотести)

| Набір | LangGraph | CrewAI |
|-------|-----------|--------|
| Routing evals (`evals.py`) | **10/10** (100%) | не покрито (немає `route_heuristic`) |
| Red-team guardrails (`red_team.py`) | **8/8** (100%) | не інтегровано |
| MCP async tests (`tests/test_mcp_async.py`) | **13** тестів | спільні payload, без окремого MCP-шару |
| HITL interrupt + SqliteSaver | так (`hitl.py`, `persistence_demo.py`) | ні (потрібен зовнішній шар) |

Запуск:

```powershell
python evals.py          # 10/10
python red_team.py       # 8/8
pytest tests/test_mcp_async.py -q   # 13 passed
```

## Продуктивність (орієнтовно, 1 запит, Mistral small)

| Сценарій | LangGraph | CrewAI (`mas_crewai.py`) |
|----------|-----------|---------------------------|
| Billing «рахунок + кредит» | ~8–15 с (plan + 2–4 tool_calls + summary) | ~25–45 с (manager delegation + 3 agents) |
| Tech «котел SE-23» | ~6–12 с (bind_tools 2–3 виклики) | ~20–35 с |
| Research звіт (pipeline) | ~45–90 с (researcher→analyst→writer+HITL) | ~60–120 с (окремі task без backlog loop) |
| Cold start (import graph) | ~2–4 с | ~5–8 с (crewai + LLM init) |

*Цифри залежать від `MISTRAL_API_KEY` і мережі; порівняння — на одному ключі, temperature=0.2.*

## Архітектура

| Критерій | LangGraph (`mas_langgraph.py`) | CrewAI (`mas_crewai.py`) |
|----------|--------------------------------|---------------------------|
| Патерн | StateGraph + conditional edges | Hierarchical Crew + manager |
| Роутинг | supervisor + `RouteDecision` (LLM) + heuristic fallback | delegation менеджера |
| Tool calling | **`bind_tools` + `tool_calls`** (`agent_runner.py`) | CrewAI `@tool` на агентах |
| Plan-and-Execute | **LLM `BillingPlan`** + executor loop | не реалізовано |
| Agentic RAG | `search_knowledge` лише якщо LLM викликає tool | залежить від prompt агента |
| HITL | `interrupt()` + SqliteSaver + Telegram edge | потребує зовнішнього шару |
| Guardrails | input / tool / output / rate per node | обмеження `Agent.tools` |
| Persistence | SqliteSaver / `thread_id` | інша модель пам'яті |
| MCP | FastMCP + 14 async tests | обгортки над payload |
| Follow-up зі звіту | improvement_backlog + supervisor | не реалізовано |
| LOC ядра (без edge) | ~1200 (`mas_langgraph`) + ~350 (`agent_runner`) | ~140 (`mas_crewai`) |
| Debugging | граф, checkpoint, [LangSmith](docs/OBSERVABILITY.md) | логи ролей/тасків |
| Edge / mini PC | Docker + Telegram HITL | ні |
| Production | явні ребра, HITL, allowlist, OEM | зручний PoC / demo |

## Висновок

**LangGraph** — основна реалізація: HITL, guardrails, memory, report→action loop, edge deploy, вимірювані evals **10/10 + 8/8**.  
**CrewAI** — швидший role-based PoC (~140 LOC), але без HITL/persistence/follow-up і повільніший на multi-agent delegation.

Деталі трейсів: [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md).
