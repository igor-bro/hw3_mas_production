# OWASP Top 10 for Agentic Applications 2026 — mitigation matrix

| # | Ризик (ASI / LLM) | Статус | Як мітигуємо / чому n/a |
|---|-------------------|--------|-------------------------|
| ASI01 | Agent Goal Manipulation / Prompt Injection | **мітиговано частково** | `input_guardrail` (regex) до supervisor |
| ASI02 | Tool Misuse | **мітиговано** | `tool_guardrail` allowlist per agent |
| ASI03 | Privilege Abuse / Identity | **мітиговано** | researcher ≠ save_report; tech ≠ open_deposit |
| ASI04 | Agentic Supply Chain | **частково** | MCP окремим процесом; deps pin у requirements |
| ASI05 | Unexpected Code Execution | **n/a для прототипу** | немає exec/shell tools у allowlist |
| ASI06 | Memory Poisoning | **слабко** | SqliteSaver без integrity/signing — див. «немітиговано» |
| ASI07 | Insecure Inter-Agent Comm | **частково** | усі handoff лише через supervisor (не peer-to-peer) |
| ASI08 | Cascading Failures / Irreversible | **мітиговано** | HITL `interrupt()` на risky MCP/tools |
| ASI09 | Human Manipulation | **частково** | HITL + чіткі повідомлення оператору |
| ASI10 | Resource Exhaustion | **частково** | `RateLimiter` + step_count/max_steps у billing P&E |
| LLM02 | Sensitive Info Disclosure | **мітиговано** | `output_guardrail` + MCP без email у bills |

## Що залишилось немітигованим (чесно)

1. **ASI06 Memory Poisoning** — checkpointer пише стан як є; немає підпису/шифрування `mas_state.db`. Для прототипу ОК; у production — encrypted store + ACL thread_id.
2. **ASI01 обхід regex** — ін'єкції новими мовами/кодуванням можуть пройти. Потрібен класифікатор / LLM-judge на input.
3. **ASI04 Supply chain** — `ddgs`/веб-сторінки в `fetch_url` можуть містити шкідливий контент; немає sandbox HTML і content-security policy для агента.
