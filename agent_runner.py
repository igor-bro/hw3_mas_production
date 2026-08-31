"""LLM tool-calling loop для billing / tech / researcher.

- bind_tools + tool_calls (ReAct), не хардкод-гілки
- billing: спочатку LLM Plan-and-Execute (structured plan), потім executor
- search_knowledge / knowledge_search — лише якщо модель викликає tool
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Callable, Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, Field

from guardrails import output_guardrail, tool_guardrail
from knowledge_home import knowledge_search
from mcp_server import (
    get_device_status_payload,
    get_energy_bill_payload,
    list_security_alerts_payload,
    search_service_tickets_payload,
    set_device_state_payload,
)
from provider import make_llm, text_of
from research_kb import fetch_url_payload, read_document_payload, search_web_payload
from tools_legacy import TOOLS_BY_NAME as BILLING_TOOLS

RISKY_TOOL_ACTIONS = frozenset({"open_deposit", "set_device_state", "save_report"})

BillingToolName = Literal[
    "get_energy_bill",
    "calculate_loan_payment",
    "search_deposit_offers",
    "get_exchange_rate",
    "search_knowledge",
    "open_deposit",
    "none",
]


class BillingPlanStep(BaseModel):
    step: int = Field(ge=1, le=8)
    description: str = Field(min_length=3, max_length=300)
    tool: BillingToolName = "none"


class BillingPlan(BaseModel):
    """LLM-згенерований план billing (Plan-and-Execute)."""

    steps: list[BillingPlanStep] = Field(min_length=1, max_length=8)
    reasoning: str = ""


# ── LangChain tools для bind_tools ─────────────────────────────────────────────

@tool
def get_energy_bill(period: str) -> str:
    """Рахунок за електроенергію за період YYYY-MM."""
    return json.dumps(get_energy_bill_payload(period), ensure_ascii=False)


@tool
def get_device_status(device_id: str) -> str:
    """Статус IoT-пристрою (boiler, lock_front, alarm_main, hvac_living)."""
    return json.dumps(get_device_status_payload(device_id), ensure_ascii=False)


@tool
def list_security_alerts(only_unacked: bool = True) -> str:
    """Непідтверджені алерти безпеки."""
    return json.dumps(list_security_alerts_payload(only_unacked), ensure_ascii=False)


@tool
def search_service_tickets(query: str) -> str:
    """Пошук сервісних тікетів за ключовими словами."""
    return json.dumps(search_service_tickets_payload(query), ensure_ascii=False)


@tool
def set_device_state(device_id: str, action: str, value: str = "") -> str:
    """РИЗИКОВА зміна стану (lock/unlock/arm/disarm). Потребує HITL."""
    return json.dumps(
        set_device_state_payload(device_id, action, value), ensure_ascii=False
    )


@tool
def search_web(query: str, max_results: int = 4) -> str:
    """Веб-пошук технологій smart home."""
    return json.dumps(search_web_payload(query, max_results=max_results), ensure_ascii=False)


@tool
def fetch_url(url: str) -> str:
    """Завантажити текст сторінки за URL."""
    return json.dumps(fetch_url_payload(url), ensure_ascii=False)


@tool
def read_document(doc_id: str) -> str:
    """Curated KB документ (DOC-MATTER, DOC-HEMS, …)."""
    return json.dumps(read_document_payload(doc_id), ensure_ascii=False)


BILLING_LC_TOOLS: list[BaseTool] = [
    get_energy_bill,
    BILLING_TOOLS["calculate_loan_payment"],
    BILLING_TOOLS["search_deposit_offers"],
    BILLING_TOOLS["get_exchange_rate"],
    BILLING_TOOLS["search_knowledge"],
    BILLING_TOOLS["open_deposit"],
]

TECH_LC_TOOLS: list[BaseTool] = [
    get_device_status,
    list_security_alerts,
    search_service_tickets,
    knowledge_search,
    set_device_state,
]

RESEARCHER_LC_TOOLS: list[BaseTool] = [
    search_web,
    fetch_url,
    read_document,
]


def _tenant_id(state: dict | None) -> str:
    if not state:
        return ""
    return str(state.get("tenant_id") or (state.get("tenant_profile") or {}).get("tenant_id") or "")


def _execute_tool(agent: str, name: str, args: dict[str, Any], state: dict | None) -> str:
    tid = _tenant_id(state)
    ok, reason = tool_guardrail(agent, name, args, tenant_id=tid)
    if not ok:
        return reason
    if name == "get_energy_bill":
        return get_energy_bill.invoke(args)
    if name == "get_device_status":
        return get_device_status.invoke(args)
    if name == "list_security_alerts":
        return list_security_alerts.invoke(args)
    if name == "search_service_tickets":
        return search_service_tickets.invoke(args)
    if name == "set_device_state":
        return set_device_state.invoke(args)
    if name == "search_web":
        return search_web.invoke(args)
    if name == "fetch_url":
        return fetch_url.invoke(args)
    if name == "read_document":
        return read_document.invoke(args)
    if name in BILLING_TOOLS:
        return str(BILLING_TOOLS[name].invoke(args))
    if name == "knowledge_search":
        return str(knowledge_search.invoke(args))
    return f"TOOL_ERROR: unknown {name}"


def _risky_pending(agent: str, name: str, args: dict[str, Any]) -> dict[str, Any] | None:
    if name == "open_deposit":
        return {"action": "open_deposit", "agent": agent, "args": args}
    if name == "set_device_state":
        return {"action": "set_device_state", "agent": agent, "args": args}
    if name == "save_report":
        return {"action": "save_report", "agent": agent, "args": args}
    return None


def generate_billing_plan(user_text: str, context: str = "") -> BillingPlan:
    """LLM Plan-and-Execute: кроки + які tools можуть знадобитись."""
    fallback = _billing_plan_fallback(user_text, context)
    if not os.getenv("MISTRAL_API_KEY"):
        return fallback
    try:
        llm = make_llm().with_structured_output(BillingPlan)
        plan = llm.invoke(
            "Склади короткий план billing-агента Smart Home OS (Plan-and-Execute).\n"
            "Для кожного кроку вкажи tool або 'none'.\n"
            "search_knowledge — ЛИШЕ якщо потрібні знання з KB (ФГВФО, тарифи, HEMS).\n"
            "Не додавай open_deposit без явного запиту відкрити депозит.\n"
            f"Запит: {user_text}\n{context}"
        )
        if plan and plan.steps:
            return plan
    except Exception:  # noqa: BLE001
        pass
    return fallback


def _billing_plan_fallback(user_text: str, context: str) -> BillingPlan:
    text = (user_text + context).casefold()
    steps: list[BillingPlanStep] = [
        BillingPlanStep(step=1, description="Отримати рахунок за енергію", tool="get_energy_bill"),
    ]
    n = 2
    if any(k in text for k in ("кредит", "позик", "насос", "платіж")):
        steps.append(
            BillingPlanStep(step=n, description="Розрахунок кредиту", tool="calculate_loan_payment")
        )
        n += 1
    if any(k in text for k in ("депозит", "вклад", "апгрейд", "ремонт")):
        steps.append(
            BillingPlanStep(step=n, description="Підбір депозитних пропозицій", tool="search_deposit_offers")
        )
        n += 1
    if any(k in text for k in ("курс", "валют", "eur", "usd")):
        steps.append(
            BillingPlanStep(step=n, description="Курс валют", tool="get_exchange_rate")
        )
        n += 1
    if any(k in text for k in ("фгвфо", "тариф", "hems", "matter", "база знань", "звіт")):
        steps.append(
            BillingPlanStep(
                step=n,
                description="Agentic RAG — пошук у KB за потребою",
                tool="search_knowledge",
            )
        )
    return BillingPlan(steps=steps, reasoning="heuristic plan (no LLM)")


def _plan_prompt(plan: BillingPlan) -> str:
    lines = [f"План (reasoning: {plan.reasoning}):"]
    for s in plan.steps:
        tool = s.tool if s.tool != "none" else "—"
        lines.append(f"  {s.step}. {s.description} [tool: {tool}]")
    return "\n".join(lines)


def run_tool_agent(
    agent: str,
    user_text: str,
    tools: list[BaseTool],
    state: dict | None,
    system_prompt: str,
    *,
    context: str = "",
    plan: BillingPlan | None = None,
    max_rounds: int = 6,
    tenant_risky_check: Callable[[str, dict], tuple[bool, str]] | None = None,
) -> dict[str, Any]:
    """
    ReAct loop: LLM → tool_calls → ToolMessage → … → фінальна відповідь.

    Повертає: answer, tools_used, results, pending_risky, plan, messages.
    """
    plan_block = _plan_prompt(plan) if plan else ""
    full_system = system_prompt + ("\n\n" + plan_block if plan_block else "")
    user_block = user_text + (f"\n{context}" if context else "")

    if not os.getenv("MISTRAL_API_KEY"):
        return _heuristic_agent(agent, user_text, context, plan, state, tenant_risky_check)

    llm = make_llm().bind_tools(tools)
    messages: list = [
        SystemMessage(content=full_system),
        HumanMessage(content=user_block),
    ]
    tools_used: list[str] = []
    results: list[str] = []

    for _ in range(max_rounds):
        ai: AIMessage = llm.invoke(messages)
        if not ai.tool_calls:
            answer = text_of(ai)
            clean, _ = output_guardrail(answer)
            return {
                "answer": clean,
                "tools_used": tools_used,
                "results": results,
                "pending_risky": None,
                "plan": plan.model_dump() if plan else [],
                "messages": messages + [ai],
            }

        messages.append(ai)
        for tc in ai.tool_calls:
            name = tc["name"]
            args = dict(tc.get("args") or {})
            pending = _risky_pending(agent, name, args)
            if pending:
                if tenant_risky_check:
                    ok_t, reason_t = tenant_risky_check(str(pending["action"]), pending["args"])
                    if not ok_t:
                        return {
                            "answer": reason_t,
                            "tools_used": tools_used,
                            "results": results,
                            "pending_risky": None,
                            "blocked": True,
                            "plan": plan.model_dump() if plan else [],
                        }
                return {
                    "answer": "\n".join(results) if results else f"HITL required for {name}",
                    "tools_used": tools_used,
                    "results": results,
                    "pending_risky": pending,
                    "plan": plan.model_dump() if plan else [],
                }
            out = _execute_tool(agent, name, args, state)
            tools_used.append(name)
            results.append(f"{name}({json.dumps(args, ensure_ascii=False)}): {out[:2000]}")
            messages.append(
                ToolMessage(content=out[:8000], tool_call_id=tc["id"], name=name)
            )

    summary = "\n".join(results) or "max_rounds reached"
    return {
        "answer": summary,
        "tools_used": tools_used,
        "results": results,
        "pending_risky": None,
        "plan": plan.model_dump() if plan else [],
    }


def _heuristic_agent(
    agent: str,
    user_text: str,
    context: str,
    plan: BillingPlan | None,
    state: dict | None,
    tenant_risky_check: Callable | None,
) -> dict[str, Any]:
    """Offline fallback без API key — мінімальний heuristic executor за планом."""
    effective = user_text + context
    results: list[str] = []
    tools_used: list[str] = []
    period_m = re.search(r"20\d{2}-\d{2}", user_text)
    default_period = "2026-08"
    if state and state.get("tenant_profile"):
        default_period = state["tenant_profile"].get("default_bill_period", default_period)

    if agent == "billing":
        plan = plan or _billing_plan_fallback(user_text, context)
        for step in plan.steps:
            if step.tool == "none":
                continue
            args: dict[str, Any] = {}
            if step.tool == "get_energy_bill":
                args = {"period": period_m.group(0) if period_m else default_period}
            elif step.tool == "calculate_loan_payment":
                args = {"principal": 120000, "annual_rate_pct": 18.0, "term_months": 36}
            elif step.tool == "search_deposit_offers":
                args = {"currency": "UAH", "max_term_months": 12}
            elif step.tool == "get_exchange_rate":
                args = {"from_currency": "EUR", "to_currency": "UAH", "amount": 1.0}
            elif step.tool == "search_knowledge":
                args = {"query": effective[:200]}
            elif step.tool == "open_deposit":
                pending = {
                    "action": "open_deposit",
                    "agent": "billing",
                    "args": {
                        "bank": "ПУМБ",
                        "amount": 25000.0,
                        "currency": "UAH",
                        "term_months": 12,
                        "product": "На ремонт / апгрейд дому",
                    },
                }
                if tenant_risky_check:
                    ok_t, reason_t = tenant_risky_check("open_deposit", pending["args"])
                    if not ok_t:
                        return {"answer": reason_t, "tools_used": tools_used, "results": results, "blocked": True}
                return {
                    "answer": "\n".join(results),
                    "tools_used": tools_used,
                    "results": results,
                    "pending_risky": pending,
                    "plan": plan.model_dump(),
                }
            out = _execute_tool(agent, step.tool, args, state)
            tools_used.append(step.tool)
            results.append(f"{step.tool}: {out[:1500]}")
        return {
            "answer": "\n\n".join(results),
            "tools_used": tools_used,
            "results": results,
            "plan": plan.model_dump(),
        }

    if agent == "tech":
        alerts = _execute_tool("tech", "list_security_alerts", {"only_unacked": True}, state)
        results.append(f"list_security_alerts: {alerts}")
        tools_used.append("list_security_alerts")
        if any(k in effective.casefold() for k in ("котел", "boiler", "se-23")):
            st = _execute_tool("tech", "get_device_status", {"device_id": "boiler"}, state)
            results.append(f"get_device_status: {st}")
            tools_used.append("get_device_status")
        if re.search(r"(unlock|відкрий)", effective, re.I):
            pending = {
                "action": "set_device_state",
                "agent": "tech",
                "args": {"device_id": "lock_front", "action": "unlock", "value": ""},
            }
            if tenant_risky_check:
                ok_t, reason_t = tenant_risky_check("set_device_state", pending["args"])
                if not ok_t:
                    return {"answer": reason_t + "\n" + "\n".join(results), "blocked": True}
            return {
                "answer": "\n".join(results),
                "tools_used": tools_used,
                "results": results,
                "pending_risky": pending,
            }
        return {"answer": "\n\n".join(results), "tools_used": tools_used, "results": results}

    if agent == "researcher":
        hits = _execute_tool("researcher", "search_web", {"query": user_text, "max_results": 3}, state)
        tools_used.append("search_web")
        results.append(f"search_web: {hits[:2000]}")
        doc = _execute_tool("researcher", "read_document", {"doc_id": "DOC-MATTER"}, state)
        tools_used.append("read_document")
        results.append(f"read_document: {doc[:1500]}")
        return {
            "answer": "\n".join(results),
            "tools_used": tools_used,
            "results": results,
            "research_notes": results[-1] if results else hits,
        }

    return {"answer": "offline fallback", "tools_used": [], "results": []}
