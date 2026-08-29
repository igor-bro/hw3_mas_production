# Порівняння LangGraph vs CrewAI (Smart Home OS)

| Критерій | LangGraph (`mas_langgraph.py`) | CrewAI (`mas_crewai.py`) |
|----------|--------------------------------|---------------------------|
| Патерн | StateGraph + conditional edges | Hierarchical Crew + manager |
| Роутинг | supervisor + RouteDecision | delegation менеджера |
| HITL | `interrupt()` + SqliteSaver | потребує зовнішнього шару |
| Guardrails | вузли input/tool/output | обмеження `Agent.tools` |
| Persistence | SqliteSaver / thread_id | інша модель пам'яті |
| MCP | MultiServerMCPClient + payload | обгортки над payload |
| Follow-up зі звіту | improvement_backlog + supervisor | не реалізовано |
| Debugging | граф, checkpoint, LangSmith | логи ролей/тасків |
| Прототип | більше коду | швидше role-based demo |
| Production | явні ребра, HITL, allowlist | зручний PoC |

**Висновок:** LangGraph — основна реалізація (HITL, guardrails, memory, report→action loop).  
CrewAI — альтернатива для порівняння того самого домену.
