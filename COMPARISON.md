# LangGraph vs CrewAI (Smart Home OS)

Measurements on repo `smart-home-multi-agent-system` (Windows / Linux dev, mini-PC edge). Summary date: 2026-08.

## Quality metrics (automated)

| Suite | LangGraph | CrewAI |
|-------|-----------|--------|
| Routing evals (`evals.py`) | **10/10** (100%) — see `eval_results.json` | Not covered (no `route_heuristic`) |
| Red-team guardrails (`red_team.py`) | **8/8** (100%) — see `red_team_results.json` | Not integrated |
| MCP async tests (`tests/test_mcp_async.py`) | **13** tests | Shared payloads; no separate MCP layer |
| HITL interrupt + SqliteSaver | Yes (`hitl.py`, `persistence_demo.py`) | No (needs an external layer) |

Run:

```bash
python evals.py          # 10/10
python red_team.py       # 8/8
pytest tests/test_mcp_async.py -q   # 13 passed
```

## Performance (approximate, 1 request, Mistral small)

| Scenario | LangGraph | CrewAI (`mas_crewai.py`) |
|----------|-----------|---------------------------|
| Billing “bill + credit” | ~8–15 s (plan + 2–4 tool_calls + summary) | ~25–45 s (manager delegation + 3 agents) |
| Tech “boiler SE-23” | ~6–12 s (`bind_tools` 2–3 calls) | ~20–35 s |
| Research report (pipeline) | ~45–90 s (researcher→analyst→writer+HITL) | ~60–120 s (separate tasks, no backlog loop) |
| Cold start (import graph) | ~2–4 s | ~5–8 s (crewai + LLM init) |

*Figures depend on `MISTRAL_API_KEY` and network; compared on one key, temperature=0.2.*

## Architecture

| Criterion | LangGraph (`mas_langgraph.py`) | CrewAI (`mas_crewai.py`) |
|-----------|--------------------------------|--------------------------|
| Pattern | StateGraph + conditional edges | Hierarchical Crew + manager |
| Routing | supervisor + `RouteDecision` (LLM) + heuristic fallback | manager delegation |
| Tool calling | **`bind_tools` + `tool_calls`** (`agent_runner.py`) | CrewAI `@tool` on agents |
| Plan-and-Execute | **LLM `BillingPlan`** + executor loop | Not implemented |
| Agentic RAG | `search_knowledge` only when the LLM calls the tool | Depends on agent prompt |
| HITL | `interrupt()` + SqliteSaver + Telegram edge | Needs an external layer |
| Guardrails | input / tool / output / rate per node | Limited by `Agent.tools` |
| Persistence | SqliteSaver / `thread_id` | Different memory model |
| MCP | FastMCP + async tests | Wrappers over payloads |
| Report follow-up | improvement_backlog + supervisor | Not implemented |
| Core LOC (without edge) | ~1200 (`mas_langgraph`) + ~350 (`agent_runner`) | ~140 (`mas_crewai`) |
| Debugging | graph, checkpoint, [LangSmith](docs/OBSERVABILITY.md) | role / task logs |
| Edge / mini PC | Docker + Telegram HITL | No |
| Production fit | Explicit edges, HITL, allowlist, OEM | Convenient PoC / demo |

## Conclusion

**LangGraph** is the primary implementation: HITL, guardrails, memory, report→action loop, edge deploy, and measured evals **10/10 + 8/8**.  
**CrewAI** is a faster role-based PoC (~140 LOC) without HITL / persistence / follow-up, and slower on multi-agent delegation.

Trace details: [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md).
