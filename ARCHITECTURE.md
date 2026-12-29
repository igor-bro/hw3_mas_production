# Smart Home OS — architecture

Production multi-agent smart-home assistant: billing, tech, research, and report follow-up.

## 1. Component building blocks

| Building block | Role in Smart Home OS |
|----------------|----------------------|
| Finance tools + trajectory logging | Billing tools and run logging |
| Plan-and-Execute, SqliteSaver, RAG, HITL | Billing agent + memory |
| IoT, energy, home RAG | Tech agent |
| Research pipeline, guardrails, optional CrewAI | Researcher sub-pipeline |

Supervisor + one MCP server + shared guardrails / HITL / tracing.

### Billing (Plan-and-Execute)

```text
planner → executor ─┬→ human_review → execute_risky (open_deposit)
                    └→ replanner ⇄ … → finish
```

| Component | Implementation |
|-----------|----------------|
| finance tools + `open_deposit` | Deposit for repair / upgrade |
| `search_knowledge` | Finance + tariffs / home energy |
| `SqliteSaver` | Shared checkpointer (`thread_id`) |
| HITL edit args | `open_deposit`, device, `save_report` |

## 2. Product model

1. Energy bill, heat-pump credit, upgrade deposit.
2. Boiler / lock / alert / ticket diagnostics; risky actions after HITL.
3. Research on Matter / Thread / HEMS / IoT security → report after HITL.
4. **Follow-up:** report recommendations → billing or tech.
5. **Multi-tenant:** YAML profile → HITL policies, devices, allowed_agents.
6. FAQ / policies / dialog memory (`SqliteSaver`).

## 3. Multi-tenant

```text
tenants/demo_home.yaml → load_tenant() → HomeState.tenant_profile
thread_id = demo_home:resident-1
backlog   = tenants/demo_home/improvement_backlog.json
reports   = tenants/demo_home/reports/
```

First edge tenant: `kushneruk_home`. Runtime data (db, chroma, ledgers) → `config.DATA` (`SMART_HOME_DATA`).

## 4. Routing

```text
                    ┌─────────────┐
   User ───────────►│  Supervisor │
                    └──────┬──────┘
           ┌───────────────┼───────────────┬──────────────┐
           ▼               ▼               ▼              ▼
       billing           tech          research        general
```

| Route | When | Tools |
|-------|------|-------|
| **billing** | bills, credit, deposit, HEMS/Matter finance | finance + `search_knowledge` + MCP `get_energy_bill` |
| **tech** | devices, alerts, tickets, protocol migration | home tools + MCP + `knowledge_search` |
| **research** | reports, trends, protocol comparisons | sub-pipeline §5 |
| **general** | fallback without tools | — |

`RouteDecision`: `billing | tech | researcher | general`.

### Report follow-up

```text
HITL save_report
  → extract_improvements (Pydantic ImprovementItem)
  → improvement_backlog.json + state.improvement_backlog
  → index_report_to_rag (knowledge.py + knowledge_home.py)

New query: “Implement recommendation #N from the latest report”
  → supervisor → billing (energy/billing) | tech (protocol/security/tech)
  → active_improvement in billing_node / tech_node context
```

## 5. Research sub-pipeline

```text
Supervisor → researcher → analyst → writer → HITL → save_report → backlog + RAG
```

| Role | Allowlist |
|------|-----------|
| researcher | `search_web`, `fetch_url`, `read_document` |
| analyst | `check_facts`, `read_document`, `fetch_url` |
| writer | `save_report`, `check_facts`, `read_document` |

Web search: Tavily (`TAVILY_API_KEY`) or DuckDuckGo (`ddgs`).

## 6. MCP

**Home:** `get_device_status`, `get_energy_bill`, `list_security_alerts`, `search_service_tickets`, `set_device_state`  
**Research:** `search_web`, `fetch_url`, `read_document`, `check_facts`, `save_report`  
**Resources:** `faq://home`, `policy://security`, `research://info`  
**Prompt:** `home_support_reply`

HITL: `set_device_state`, `device_control`, `save_report`, `open_deposit`.

## 7. Patterns

| Pattern | Where |
|---------|-------|
| ReAct | tech |
| Plan-and-Execute | billing |
| RAG | `search_knowledge`, `knowledge_search`, indexed reports |
| HITL | risky tools |
| Memory | SqliteSaver |
| MAS supervisor | `mas_langgraph.py` |
| MCP | `mcp_server.py` |
| Guardrails | input / tool / output / rate |
| Observability | LangSmith (optional) |

## 8. Example queries

1. “August bill and heat-pump credit” → billing.
2. “Why ALT-002 and what about the boiler?” → tech.
3. “Matter vs Zigbee report, 500+ words” → research → backlog.
4. “Implement recommendation #2 from the latest report” → billing or tech.
5. “Unlock front door” → tech + HITL.

## 9. Edge (mini PC)

```text
Telegram / HTTP :8080 → edge/gateway.py → mas_langgraph
                         edge/hitl_telegram.py (Approve/Reject)
                         SqliteSaver + Chroma → SMART_HOME_DATA (/data)
```

Docker: `edge/Dockerfile` + `edge/docker-compose.yml`. OEM: `edge/oem-provision.sh`.  
Details: [edge/README.md](edge/README.md), product: [docs/MVP.md](docs/MVP.md).

## 10. File map

| File | Role |
|------|------|
| `mas_langgraph.py` | Main MAS |
| `agent_runner.py` | `bind_tools` ReAct, LLM Plan-and-Execute billing |
| `config.py` | `ROOT` / `DATA` (`SMART_HOME_DATA`) |
| `improvement_backlog.py` | recommendations + RAG index + follow-up parser |
| `mcp_server.py` | FastMCP |
| `research_kb.py` | web + KB + `save_report` |
| `tools_legacy.py`, `knowledge.py` | billing |
| `tools_home.py`, `knowledge_home.py` | tech |
| `guardrails.py`, `hitl.py` | security |
| `observability.py`, `evals.py`, `red_team.py` | evals / tracing |
| `mas_crewai.py`, `COMPARISON.md` | CrewAI comparison |
| `tenant_onboarding.py`, `tenants/*.yaml` | multi-tenant profiles |
| `onboard_tenant.py` | onboarding CLI |
| `edge/` | Docker, gateway API, Telegram HITL, OEM scripts |
