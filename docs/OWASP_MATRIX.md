# OWASP Top 10 for Agentic Applications 2026 — mitigation matrix

| # | Risk (ASI / LLM) | Status | How we mitigate / why n/a |
|---|------------------|--------|---------------------------|
| ASI01 | Agent Goal Manipulation / Prompt Injection | **partially mitigated** | `input_guardrail` (regex) before supervisor |
| ASI02 | Tool Misuse | **mitigated** | `tool_guardrail` allowlist per agent |
| ASI03 | Privilege Abuse / Identity | **mitigated** | researcher ≠ `save_report`; tech ≠ `open_deposit` |
| ASI04 | Agentic Supply Chain | **partial** | MCP as a separate process; pinned deps in requirements |
| ASI05 | Unexpected Code Execution | **n/a for this prototype** | no exec/shell tools in the allowlist |
| ASI06 | Memory Poisoning | **weak** | SqliteSaver without integrity/signing — see gaps below |
| ASI07 | Insecure Inter-Agent Comm | **partial** | all handoffs go through the supervisor (not peer-to-peer) |
| ASI08 | Cascading Failures / Irreversible | **mitigated** | HITL `interrupt()` on risky MCP/tools |
| ASI09 | Human Manipulation | **partial** | HITL + clear messages to the operator |
| ASI10 | Resource Exhaustion | **partial** | `RateLimiter` + step_count/max_steps in billing P&E |
| LLM02 | Sensitive Info Disclosure | **mitigated** | `output_guardrail` + MCP bills without email |

## Remaining gaps (honest)

1. **ASI06 Memory Poisoning** — the checkpointer writes state as-is; no signing/encryption of `mas_state.db`. Acceptable for a prototype; production needs an encrypted store + ACL on `thread_id`.
2. **ASI01 regex bypass** — injections in new languages/encodings may slip through. Needs a classifier / LLM-judge on input.
3. **ASI04 Supply chain** — `ddgs` / pages from `fetch_url` can carry hostile content; no HTML sandbox or content-security policy for the agent.
