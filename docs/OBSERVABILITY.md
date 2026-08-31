# LangSmith observability

Трейси MAS: supervisor → billing/tech/researcher → `bind_tools` / `tool_calls` → HITL.

## Приклад трейсу (здача)

![LangSmith trace — Smart Home OS MAS](ScreenShot.jpeg)

На скріншоті видно дерево викликів LangGraph + LLM spans і tool calls (`get_energy_bill`, `search_knowledge` тощо).

## Увімкнення

У `.env`:

```env
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=lsv2_pt_...
LANGSMITH_PROJECT=hw3-mas-smart-home
```

Перезапустіть сесію після зміни `.env`.

## Як отримати свій трейс

```powershell
python observability.py
python mas_langgraph.py --query "Рахунок за 2026-08 і кредит на тепловий насос" --tenant demo_home
python mas_langgraph.py --demo3 --thread langsmith-demo
```

## Де дивитись

1. [smith.langchain.com](https://smith.langchain.com/) → проєкт `hw3-mas-smart-home`
2. Останній run після `mas_langgraph.py`
3. У дереві шукайте:
   - `LangGraph` / `mas_langgraph`
   - вузли `supervisor`, `billing`, `tech`, `researcher`
   - дочірні spans: `ChatMistralAI` + `tool_calls` (`get_energy_bill`, `knowledge_search`, `search_web`)
   - `hw3_demo_route` — з `observability.py`

Пряме посилання на run (після прогону, підставте свій id):

```
https://smith.langchain.com/o/<org-id>/projects/p/<project-id>/r/<run-id>
```

## Що трейситься

| Компонент | Механізм |
|-----------|----------|
| `observability.traced_route` | `@traceable(run_type="chain")` |
| `guardrails` | `@traceable` на input / tool / output |
| LangGraph nodes | авто при `LANGSMITH_TRACING=true` |
| `agent_runner.run_tool_agent` | `bind_tools` → `tool_calls` у дочірніх spans |
| `generate_billing_plan` | structured output `BillingPlan` |

## Без хмари

`observability.py` і локальний `trajectory.json` працюють без LangSmith API key.
