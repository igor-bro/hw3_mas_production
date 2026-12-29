# Smart Home Multi-Agent System

Multi-agent smart-home assistant that routes owner queries to specialized billing, tech, research, and general agents — with RAG, persistent memory, human-in-the-loop approvals, guardrails, an MCP tool server, and a Docker edge gateway for mini-PC deploy.

**Repo:** https://github.com/igor-bro/smart-home-multi-agent-system  
**Author:** Igor Kushneruk (Python / AI-ML / data engineering)

Docs: [ARCHITECTURE.md](ARCHITECTURE.md) · [MVP](docs/MVP.md) · [LangSmith](docs/OBSERVABILITY.md) · [Edge / mini PC](edge/README.md) · [OWASP](docs/OWASP_MATRIX.md) · [LangGraph vs CrewAI](COMPARISON.md)

## Features

- **Supervisor routing** — LLM `RouteDecision` (+ heuristic fallback) to billing, tech, researcher, or general
- **Billing agent** — Plan-and-Execute (`BillingPlan`) with finance tools and financial RAG
- **Tech agent** — IoT devices, alerts, tickets, home knowledge search (ReAct / `bind_tools`)
- **Research pipeline** — web search → analyst → writer → HITL `save_report` → improvement backlog + Chroma index
- **Follow-up loop** — “Implement recommendation #N from the latest report” routes back to billing or tech
- **Memory** — `SqliteSaver` checkpoints; thread id `{tenant_id}:{user_id}`
- **Multi-tenant** — YAML profiles under `tenants/` (HITL policies, devices, allowed agents)
- **Guardrails** — input / tool allowlist / output PII redaction / rate limiting
- **HITL** — LangGraph `interrupt()` for risky tools; Telegram Approve/Reject on the edge
- **MCP server** — FastMCP home + research tools, resources, and prompts
- **Edge gateway** — FastAPI HTTP API + Docker Compose for mini-PC / OEM install

## Architecture

```mermaid
flowchart TD
  U[User / Telegram / HTTP] --> IG[input_guardrail]
  IG --> S[Supervisor<br/>RouteDecision]
  S --> B[billing<br/>Plan-and-Execute + RAG]
  S --> T[tech<br/>bind_tools + home RAG]
  S --> R[researcher → analyst → writer]
  S --> G[general]
  R --> HITL[HITL interrupt]
  B --> HITL
  T --> HITL
  HITL --> BL[improvement_backlog + Chroma]
  BL --> S
  S -.-> MEM[(SqliteSaver)]
  B & T & R -.-> MCP[MCP server]
  EDGE[edge gateway :8080] --> U
```

| Route | When | Tools |
|-------|------|-------|
| **billing** | bills, credit, deposit, energy finance | finance tools, `search_knowledge`, MCP `get_energy_bill` |
| **tech** | devices, alerts, tickets, protocol migration | home tools, MCP, `knowledge_search` |
| **researcher** | reports, trends, protocol comparisons | `search_web`, `fetch_url`, `read_document`, … → `save_report` |
| **general** | fallback | no tools |

## Tech stack

| Layer | Libraries / components |
|-------|------------------------|
| Orchestration | LangGraph, LangChain, Mistral (`langchain-mistralai`) |
| Memory | `langgraph-checkpoint-sqlite` (`SqliteSaver`) |
| RAG | ChromaDB (`knowledge.py`, `knowledge_home.py`) |
| Tools / MCP | FastMCP (`mcp`), `langchain-mcp-adapters` |
| Edge | FastAPI, Uvicorn, Docker Compose, Telegram HITL |
| Observability | LangSmith (optional) |
| Eval | `evals.py`, `red_team.py`, pytest |
| Optional PoC | CrewAI (`mas_crewai.py`) |

## Quick start (local)

```bash
git clone https://github.com/igor-bro/smart-home-multi-agent-system.git
cd smart-home-multi-agent-system
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env
# Set MISTRAL_API_KEY (required). Optional: TAVILY_API_KEY, LANGSMITH_*
```

Smoke / demos:

```bash
python run_full_demo.py
# or separately:
python evals.py
python red_team.py
pytest tests/test_mcp_async.py -q
python mas_langgraph.py --demo3 --thread demo
```

Useful CLIs:

```bash
python onboard_tenant.py validate demo_home
python mas_langgraph.py --tenant demo_home --user resident-1 --query "Рахунок за 2026-08"
python persistence_demo.py start --thread persist-1
python hitl.py unlock --decision approve --thread hitl-a
python langchain_mcp_agent.py
```

## Quick start (Docker edge)

```bash
cd edge && cp .env.example .env   # MISTRAL_API_KEY + optional Telegram
./first-run.sh                    # Docker Compose → :8080
```

Default first tenant: `kushneruk_home`. Fresh mini-PC install: [docs/MINI_PC_SETUP.md](docs/MINI_PC_SETUP.md). Edge details: [edge/README.md](edge/README.md).

```bash
curl http://127.0.0.1:8080/health
curl -X POST http://127.0.0.1:8080/chat \
  -H 'Content-Type: application/json' \
  -d '{"query":"Чому котел SE-23?"}'
```

## Configuration

Copy [`.env.example`](.env.example) → `.env` (placeholders only; never commit secrets).

| Variable | Purpose |
|----------|---------|
| `MISTRAL_API_KEY` | Required LLM key |
| `MISTRAL_MODEL` | Default `mistral-small-latest` |
| `TAVILY_API_KEY` | Optional; otherwise DuckDuckGo (`ddgs`) for research |
| `SMART_HOME_DATA` | Data root for db / chroma / ledgers (Docker: `/data`) |
| `TENANT_ID` / `EDGE_USER_ID` | Edge tenant + user |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_OWNER_CHAT_ID` | Edge chat + HITL |
| `LANGSMITH_TRACING` / `LANGSMITH_API_KEY` / `LANGSMITH_PROJECT` | Optional tracing (`smart-home-mas`) |

## Evaluation results

Committed artifacts from the local demo harness (no live LLM required for these suites):

| Artifact | Result |
|----------|--------|
| [`eval_results.json`](eval_results.json) | Routing + input guard + tool allowlist: **10/10** (`pass_rate: 1.0`) |
| [`red_team_results.json`](red_team_results.json) | Security / ASI checks: **8/8** (`pass_rate: 1.0`) |
| [`full_demo_summary.json`](full_demo_summary.json) | `all_ok: true` |
| [`trajectory.json`](trajectory.json) | Sample MAS trajectory (supervisor → agents) |

MCP async suite: `pytest tests/test_mcp_async.py -q` (13 tests in `tests/test_mcp_async.py`).

LangSmith: set tracing in `.env`, then see [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md). Example trace screenshot: [docs/ScreenShot.jpeg](docs/ScreenShot.jpeg).

## Multi-tenant

| Tenant | Access |
|--------|--------|
| `kushneruk_home` | Default edge install (mini PC) |
| `demo_home` | billing + tech + research; HITL unlock / deposit / report |
| `renter_limited` | tech / general only; unlock / deposit / report **blocked** |

Template: `tenants/_template.yaml` → `tenants/your_client.yaml`.

## Project structure

| Path | Role |
|------|------|
| `mas_langgraph.py` | Main LangGraph MAS |
| `agent_runner.py` | `bind_tools` loop, LLM `BillingPlan`, agentic RAG |
| `config.py` | `SMART_HOME_DATA` paths |
| `improvement_backlog.py` | Structured recommendations + RAG index + follow-up |
| `mcp_server.py` | FastMCP: home + research tools, resources, prompts |
| `research_kb.py` | Web search, fetch, curated KB, `save_report` |
| `tools_legacy.py` / `knowledge.py` | Billing tools + financial RAG |
| `tools_home.py` / `knowledge_home.py` | IoT tools + home RAG |
| `guardrails.py` / `hitl.py` | Input/tool/output/rate + HITL interrupt |
| `evals.py` / `red_team.py` | Routing and security checks |
| `run_full_demo.py` | Automated evals + MAS + HITL pass |
| `tenant_onboarding.py` / `tenants/*.yaml` | Client profiles and policies |
| `onboard_tenant.py` | CLI validate / list / show tenant |
| `observability.py` | LangSmith helpers |
| `mas_crewai.py` | Optional CrewAI comparison PoC |
| `edge/` | Docker, HTTP gateway, Telegram HITL, OEM install |

## MCP inventory

| Kind | Names | Notes |
|------|-------|-------|
| tool | `get_device_status`, `get_energy_bill`, `list_security_alerts`, `search_service_tickets` | Home ops |
| tool | `set_device_state` | Risky device change → HITL |
| tool | `search_web`, `fetch_url`, `read_document`, `check_facts`, `save_report` | Research |
| resource | `faq://home`, `policy://security`, `research://info` | Context |
| prompt | `home_support_reply` | Reply template |

## Guardrails

| Layer | Related risk | Example |
|-------|--------------|---------|
| `input_guardrail` | ASI01 | Prompt injection patterns |
| `tool_guardrail` | ASI02 / ASI03 | Per-agent allowlist |
| `RateLimiter` | ASI10 | Burst / rate caps |
| `output_guardrail` | LLM02 | PII redaction |
| HITL `interrupt` | ASI08 | deposit / device / `save_report` |

Full matrix: [docs/OWASP_MATRIX.md](docs/OWASP_MATRIX.md).

## Roadmap

From [docs/MVP.md](docs/MVP.md) (implemented vs planned):

- [x] LangGraph MAS, tenants, guardrails, backlog, MCP
- [x] Edge Docker packaging + HTTP gateway
- [x] Telegram HITL bridge
- [ ] Home Assistant MCP adapter
- [ ] Onboarding wizard → `tenants/{id}.yaml`
- [ ] Optional cloud LLM proxy (no device control API)
- [ ] Pilot runbook / multi-home metrics

---

## Українською (коротко)

Мультиагентний асистент розумного будинку: supervisor маршрутизує запити до billing / tech / research / general агентів, з RAG, пам’яттю (`SqliteSaver`), HITL, guardrails, MCP-сервером і Docker edge-шлюзом для mini PC.  
Швидкий старт: `cp .env.example .env` → `pip install -r requirements.txt` → `python run_full_demo.py`. Edge: `cd edge && ./first-run.sh`.
