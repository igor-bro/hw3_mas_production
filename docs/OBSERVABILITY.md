# LangSmith observability

MAS traces: supervisor → billing / tech / researcher → `bind_tools` / `tool_calls` → HITL.

## Example trace

![LangSmith trace — Smart Home OS MAS](ScreenShot.jpeg)

The screenshot shows the LangGraph call tree plus LLM spans and tool calls (`get_energy_bill`, `search_knowledge`, and similar).

## Enable

In `.env`:

```env
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=lsv2_pt_...
LANGSMITH_PROJECT=smart-home-mas
```

Restart the session after changing `.env`.

## Capture your own trace

```bash
python observability.py
python mas_langgraph.py --query "Рахунок за 2026-08 і кредит на тепловий насос" --tenant demo_home
python mas_langgraph.py --demo3 --thread langsmith-demo
```

## Where to look

1. [smith.langchain.com](https://smith.langchain.com/) → project `smart-home-mas`
2. Latest run after `mas_langgraph.py`
3. In the tree, look for:
   - `LangGraph` / `mas_langgraph`
   - nodes `supervisor`, `billing`, `tech`, `researcher`
   - child spans: `ChatMistralAI` + `tool_calls` (`get_energy_bill`, `knowledge_search`, `search_web`)
   - `demo_route` — from `observability.py`

Direct run URL (after a run, substitute your ids):

```
https://smith.langchain.com/o/<org-id>/projects/p/<project-id>/r/<run-id>
```

## What is traced

| Component | Mechanism |
|-----------|-----------|
| `observability.traced_route` | `@traceable(run_type="chain")` |
| `guardrails` | `@traceable` on input / tool / output |
| LangGraph nodes | automatic when `LANGSMITH_TRACING=true` |
| `agent_runner.run_tool_agent` | `bind_tools` → `tool_calls` in child spans |
| `generate_billing_plan` | structured output `BillingPlan` |

## Without the cloud

`observability.py` and local `trajectory.json` work without a LangSmith API key.
