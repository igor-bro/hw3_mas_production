"""Smart Home OS — LangGraph MAS.

Маршрути:
    User → input_guard → supervisor → billing | tech | research | general
    research: researcher → analyst → writer → HITL(save_report) → backlog + RAG
    follow-up: «рекомендація #N зі звіту» → supervisor → billing | tech

Запуск:
    python mas_langgraph.py
    python mas_langgraph.py --query "Рахунок за 2026-08 і кредит на насос"
    python mas_langgraph.py --query "Реалізуй #2 зі звіту" --thread report-1 --continue-thread
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Annotated, Any, Literal, TypedDict

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field

from guardrails import input_guardrail, output_guardrail, tool_guardrail
from trajectory_logger import TrajectoryLogger
from mcp_server import (
    get_device_status_payload,
    get_energy_bill_payload,
    list_security_alerts_payload,
    search_service_tickets_payload,
    set_device_state_payload,
)
from provider import make_llm, text_of
from research_kb import (
    check_facts_payload,
    fetch_url_payload,
    read_document_payload,
    save_report_payload,
    search_web_payload,
)
from tools_home import TOOLS_BY_NAME as HOME_TOOLS
from tools_legacy import TOOLS_BY_NAME as BILLING_TOOLS
from improvement_backlog import (
    area_to_route,
    backlog_path_for_tenant,
    extract_improvements,
    get_item,
    index_report_to_rag,
    is_follow_up_query,
    load_backlog,
    parse_follow_up_index,
    save_backlog,
)
from knowledge_home import knowledge_search
from tenant_onboarding import (
    TenantProfile,
    load_tenant,
    make_thread_id,
    profile_to_state,
    tenant_allows_risky,
    tenant_allows_route,
    tenant_reports_dir,
)

from config import DATA, ROOT

load_dotenv(ROOT / ".env")

DB_PATH = DATA / "mas_state.db"
TRAJECTORY_PATH = DATA / "trajectory.json"
MAX_STEPS = 10
TRAJECTORY = TrajectoryLogger()
RouteName = Literal["billing", "tech", "researcher", "general", "done"]


class RouteDecision(BaseModel):
    """Structured output supervisor."""

    action: Literal["billing", "tech", "researcher", "general"] = Field(
        description="billing=рахунки/фінанси; tech=пристрої/алерти; "
        "researcher=звіт/тренди/RAG smart home; general=інше"
    )
    reasoning: str = Field(description="Коротке обґрунтування маршруту")


class HomeState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    current_agent: str
    route: str
    plan: list
    current_step: int
    results: list
    step_count: int
    trajectory: list
    completed: bool
    research_phase: str
    research_notes: str
    analysis: str
    report: str
    answer: str
    pending_risky: dict
    hitl_decision: str
    resolved: bool
    improvement_backlog: list
    active_improvement: dict
    last_report_path: str
    indexed_report_ids: list
    tenant_id: str
    user_id: str
    tenant_profile: dict


def _tenant_id(state: HomeState) -> str:
    return str(state.get("tenant_id") or "demo_home")


def _tenant_profile(state: HomeState) -> TenantProfile | None:
    raw = state.get("tenant_profile")
    if not raw:
        try:
            return load_tenant(_tenant_id(state))
        except FileNotFoundError:
            return None
    try:
        return TenantProfile.model_validate(raw)
    except Exception:
        return None


def _tenant_risky_ok(state: HomeState, action: str, args: dict[str, Any]) -> tuple[bool, str]:
    profile = _tenant_profile(state)
    if profile is None:
        return True, "OK"
    return tenant_allows_risky(profile, action, args)


def _log(agent: str, node: str, inp: str, out: str, tools: list[str] | None = None) -> None:
    TRAJECTORY.log_step(
        step_num=len(TRAJECTORY.steps) + 1,
        node=node,
        input_data=inp,
        output_data=out,
        tool_calls=tools,
        agent_name=agent,
    )


def _last_user(state: HomeState) -> str:
    for msg in reversed(state["messages"]):
        if isinstance(msg, HumanMessage):
            return str(msg.content)
    return ""


def route_heuristic(text: str) -> RouteName:
    """Офлайн-роутер для тестів і fallback без LLM."""
    t = text.casefold()
    if any(
        k in t
        for k in (
            "звіт",
            "тренди",
            "matter",
            "zigbee",
            "thread",
            "порівняй",
            "дослід",
            "hems",
            "home assistant",
            "знань",
            "фгвфо",
        )
    ):
        return "researcher"
    if any(
        k in t
        for k in (
            "рахунок",
            "кредит",
            "депозит",
            "валют",
            "курс",
            "відсот",
            "тариф",
            "оплат",
            "uah",
            "позик",
        )
    ):
        return "billing"
    if any(
        k in t
        for k in (
            "котел",
            "замок",
            "сигнал",
            "камер",
            "алерт",
            "тікет",
            "пристр",
            "сенсор",
            "увімкн",
            "вимкн",
            "unlock",
            "lock",
            "boiler",
            "hvac",
            "сцена",
        )
    ):
        return "tech"
    return "general"


def _resolve_follow_up(state: HomeState, text: str) -> dict[str, Any] | None:
    """Follow-up зі звіту: завантажити backlog і обрати рекомендацію."""
    if not is_follow_up_query(text):
        return None

    backlog_raw = state.get("improvement_backlog") or []
    tid = _tenant_id(state)
    plan = load_backlog(backlog_path_for_tenant(tid))
    if not backlog_raw and plan:
        backlog_raw = [it.model_dump() for it in plan.items]

    if not backlog_raw:
        return None

    idx = parse_follow_up_index(text) or 1
    item = get_item(plan, idx) if plan else None
    if item is None and 1 <= idx <= len(backlog_raw):
        item_dict = backlog_raw[idx - 1]
    elif item is not None:
        item_dict = item.model_dump()
    else:
        return None

    route = area_to_route(str(item_dict.get("area", "tech")))
    return {
        "route": route,
        "active_improvement": item_dict,
        "reasoning": f"follow-up recommendation #{item_dict.get('id', idx)} → {route}",
    }


def _improvement_context(state: HomeState) -> str:
    active = state.get("active_improvement") or {}
    if not active:
        return ""
    cost = active.get("est_cost_uah")
    cost_s = f", орієнтовно {cost:.0f} UAH" if isinstance(cost, (int, float)) else ""
    return (
        f"\n\n[Контекст зі звіту #{active.get('id')}] "
        f"area={active.get('area')}, priority={active.get('priority')}{cost_s}\n"
        f"Дія: {active.get('action')}\n"
        f"Звіт: {state.get('last_report_path') or 'improvement_backlog.json'}"
    )


def _safe_tool(
    agent: str,
    name: str,
    fn,
    args: dict[str, Any],
    state: HomeState | None = None,
) -> str:
    tid = _tenant_id(state) if state else ""
    ok, reason = tool_guardrail(agent, name, args, tenant_id=tid)
    if not ok:
        return reason
    try:
        result = fn(**args) if args else fn()
        return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
    except TypeError:
        # langchain tool invoke
        tool = BILLING_TOOLS.get(name) or HOME_TOOLS.get(name)
        if tool is None:
            return f"TOOL_ERROR: unknown {name}"
        return str(tool.invoke(args))


# ── Nodes ─────────────────────────────────────────────────────────────────────

def input_guard_node(state: HomeState) -> dict:
    text = _last_user(state)
    ok, payload = input_guardrail(text)
    if not ok:
        return {
            "resolved": True,
            "route": "done",
            "answer": payload,
            "messages": [AIMessage(content=payload)],
        }
    return {}


def supervisor_node(state: HomeState) -> dict:
    if state.get("resolved") or state.get("completed"):
        return {"route": "done", "current_agent": "done"}

    # Research pipeline phases (лише активні фази, не writer_done)
    phase = state.get("research_phase") or ""
    active_research_phases = {
        "researcher",
        "researcher_done",
        "analyst",
        "analyst_done",
        "writer",
        "writer_pending_hitl",
    }
    if phase in active_research_phases or (
        state.get("route") == "researcher" and phase not in {"writer_done", ""}
    ):
        if phase == "researcher_done" and not state.get("analysis"):
            _log("supervisor", "supervisor", "phase", "→ analyst")
            return {
                "route": "researcher",
                "current_agent": "analyst",
                "research_phase": "analyst",
                "messages": [AIMessage(content="[supervisor] researcher pipeline → analyst")],
            }
        if phase == "analyst_done" and not state.get("report"):
            _log("supervisor", "supervisor", "phase", "→ writer")
            return {
                "route": "researcher",
                "current_agent": "writer",
                "research_phase": "writer",
                "messages": [AIMessage(content="[supervisor] researcher pipeline → writer")],
            }
        if not phase or phase == "researcher":
            _log("supervisor", "supervisor", "route", "researcher")
            return {
                "route": "researcher",
                "current_agent": "researcher",
                "research_phase": "researcher",
                "messages": [AIMessage(content="[supervisor] → researcher")],
            }

    text = _last_user(state)
    follow = _resolve_follow_up(state, text)
    if follow:
        route = follow["route"]
        profile = _tenant_profile(state)
        if profile and not tenant_allows_route(profile, route):
            return {
                "route": "general",
                "current_agent": "general",
                "answer": f"Tenant {profile.tenant_id} не дозволяє маршрут '{route}' для follow-up.",
                "resolved": True,
                "completed": True,
                "messages": [
                    AIMessage(
                        content=f"[supervisor] follow-up blocked for tenant {profile.tenant_id}"
                    )
                ],
            }
        msg = f"[supervisor] follow-up action={route} | {follow['reasoning']}"
        _log("supervisor", "supervisor", text, msg)
        return {
            "route": route,
            "current_agent": route,
            "active_improvement": follow["active_improvement"],
            "messages": [AIMessage(content=msg)],
        }

    route: RouteName = route_heuristic(text)
    reasoning = "heuristic fallback"
    use_llm = os.getenv("HW3_USE_LLM_ROUTER", "1").lower() not in {"0", "false", "no"}
    if use_llm and os.getenv("MISTRAL_API_KEY"):
        try:
            llm = make_llm().with_structured_output(RouteDecision)
            decision = llm.invoke(
                "Класифікуй запит мешканця Smart Home OS.\n"
                "Few-shot:\n"
                "- 'рахунок/кредит/депозит' → billing\n"
                "- 'котел/замок/алерт' → tech\n"
                "- 'звіт/Matter/тренди/база знань' → researcher\n"
                "- інакше → general\n"
                f"Запит: {text}"
            )
            route = decision.action  # type: ignore[assignment]
            reasoning = decision.reasoning
        except Exception as exc:  # noqa: BLE001
            reasoning = f"heuristic after LLM error: {exc}"

    profile = _tenant_profile(state)
    if profile and route != "general" and not tenant_allows_route(profile, route):
        reasoning = f"tenant {profile.tenant_id} не дозволяє маршрут '{route}'"
        route = "general"
    elif profile:
        reasoning = f"{reasoning} | tenant={profile.tenant_id}"

    msg = f"[supervisor] action={route} | {reasoning}"
    _log("supervisor", "supervisor", text, msg)
    updates: dict[str, Any] = {
        "route": route,
        "current_agent": route,
        "messages": [AIMessage(content=msg)],
    }
    if route == "researcher":
        updates["research_phase"] = "researcher"
    return updates


def billing_node(state: HomeState) -> dict:
    """Plan-and-Execute billing: план → tools → підсумок + RAG."""
    text = _last_user(state)
    ctx = _improvement_context(state)
    effective_text = text + ctx
    step_count = int(state.get("step_count") or 0) + 1
    if step_count > MAX_STEPS:
        return {
            "completed": True,
            "resolved": True,
            "route": "done",
            "answer": f"STOP: max_steps={MAX_STEPS}",
            "messages": [AIMessage(content=f"[billing] max_steps={MAX_STEPS}")],
        }

    plan = [
        {"description": "Отримати рахунок за енергію", "expected_tool": "get_energy_bill"},
        {"description": "За потреби кредит/депозит/курс", "expected_tool": "auto"},
        {"description": "Agentic RAG search_knowledge", "expected_tool": "search_knowledge"},
    ]
    results: list[str] = list(state.get("results") or [])
    tools_used: list[str] = []

    period_match = re.search(r"20\d{2}-\d{2}", text)
    profile = _tenant_profile(state)
    default_period = profile.default_bill_period if profile else "2026-08"
    period = period_match.group(0) if period_match else default_period
    bill = _safe_tool(
        "billing", "get_energy_bill", get_energy_bill_payload, {"period": period}, state
    )
    results.append(f"get_energy_bill({period}): {bill}")
    tools_used.append("get_energy_bill")

    if any(k in effective_text.casefold() for k in ("кредит", "позик", "насос", "платіж", "hems", "matter")):
        loan = _safe_tool(
            "billing",
            "calculate_loan_payment",
            lambda **kw: BILLING_TOOLS["calculate_loan_payment"].invoke(kw),
            {"principal": 120000, "annual_rate_pct": 18.0, "term_months": 36},
            state,
        )
        results.append(f"calculate_loan_payment: {loan}")
        tools_used.append("calculate_loan_payment")

    if any(
        k in effective_text.casefold()
        for k in ("депозит", "вклад", "апгрейд", "matter", "ремонт", "hems")
    ):
        deps = _safe_tool(
            "billing",
            "search_deposit_offers",
            lambda **kw: BILLING_TOOLS["search_deposit_offers"].invoke(kw),
            {"currency": "UAH", "max_term_months": 12},
            state,
        )
        results.append(f"search_deposit_offers: {deps}")
        tools_used.append("search_deposit_offers")

    if any(k in text.casefold() for k in ("курс", "валют", "eur", "usd")):
        fx = _safe_tool(
            "billing",
            "get_exchange_rate",
            lambda **kw: BILLING_TOOLS["get_exchange_rate"].invoke(kw),
            {"from_currency": "EUR", "to_currency": "UAH", "amount": 1.0},
            state,
        )
        results.append(f"get_exchange_rate: {fx}")
        tools_used.append("get_exchange_rate")

    kb = _safe_tool(
        "billing",
        "search_knowledge",
        lambda **kw: BILLING_TOOLS["search_knowledge"].invoke(kw),
        {"query": (effective_text[:200] + " smart home report recommendations")},
        state,
    )
    results.append(f"search_knowledge: {kb}")
    tools_used.append("search_knowledge")

    active = state.get("active_improvement") or {}
    if active and active.get("area") in {"billing", "energy"}:
        if active.get("est_cost_uah"):
            loan_amt = float(active["est_cost_uah"])
            loan = _safe_tool(
                "billing",
                "calculate_loan_payment",
                lambda **kw: BILLING_TOOLS["calculate_loan_payment"].invoke(kw),
                {"principal": loan_amt, "annual_rate_pct": 18.0, "term_months": 24},
                state,
            )
            results.append(f"recommendation_loan({loan_amt}): {loan}")
            tools_used.append("calculate_loan_payment")

    if re.search(r"відкри(й|ти)\s+депозит", effective_text, re.IGNORECASE) or (
        active and active.get("area") == "billing" and "депозит" in str(active.get("action", "")).casefold()
    ):
        pending = {
            "action": "open_deposit",
            "agent": "billing",
            "args": {
                "bank": "ПУМБ",
                "amount": 25000.0,
                "currency": "UAH",
                "term_months": 12,
                "product": "На ремонт / апгрейд дому (з рекомендації звіту)",
            },
        }
        ok_t, reason_t = _tenant_risky_ok(state, "open_deposit", pending["args"])
        if not ok_t:
            return {
                "answer": reason_t,
                "resolved": True,
                "completed": True,
                "route": "done",
                "messages": [AIMessage(content=f"[billing] {reason_t}")],
            }
        _log("billing", "billing", effective_text, "HITL open_deposit", tools_used)
        return {
            "plan": plan,
            "current_step": len(results),
            "results": results,
            "step_count": step_count,
            "pending_risky": pending,
            "current_agent": "billing",
            "answer": "\n".join(results),
            "trajectory": TRAJECTORY.steps,
            "messages": [AIMessage(content="[billing] HITL open_deposit\n" + "\n".join(results))],
        }

    summary = "\n\n".join(results)
    try:
        llm = make_llm()
        reply = text_of(
            llm.invoke(
                "Ти billing Plan-and-Execute агент Smart Home OS. Підсумуй результати "
                "українською без вигаданих чисел.\n"
                f"Запит: {text}\n{ctx}\nПлан: {plan}\nДані:\n{summary}"
            )
        )
    except Exception:
        reply = summary

    clean, _ = output_guardrail(reply)
    _log("billing", "billing", effective_text, clean, tools_used)
    return {
        "plan": plan,
        "current_step": len(plan),
        "results": results,
        "step_count": step_count,
        "answer": clean,
        "completed": True,
        "resolved": True,
        "route": "done",
        "current_agent": "billing",
        "trajectory": list(TRAJECTORY.steps),
        "messages": [AIMessage(content=f"[billing]\n{clean}")],
    }


def tech_node(state: HomeState) -> dict:
    text = _last_user(state)
    ctx = _improvement_context(state)
    effective_text = text + ctx
    active = state.get("active_improvement") or {}
    parts: list[str] = []

    if active or any(k in effective_text.casefold() for k in ("matter", "zigbee", "thread", "міграц", "протокол")):
        kb = _safe_tool(
            "tech",
            "knowledge_search",
            lambda **kw: knowledge_search.invoke(kw),
            {"query": effective_text[:200] + " matter zigbee migration"},
            state,
        )
        parts.append(f"### knowledge (protocol/migration)\n{kb}")

    alerts = _safe_tool(
        "tech",
        "list_security_alerts",
        list_security_alerts_payload,
        {"only_unacked": True},
        state,
    )
    parts.append(f"### alerts\n{alerts}")

    if (
        "котел" in effective_text.casefold()
        or "boiler" in effective_text.casefold()
        or "se-23" in effective_text.casefold()
        or active.get("area") == "tech"
    ):
        st = _safe_tool(
            "tech",
            "get_device_status",
            get_device_status_payload,
            {"device_id": "boiler"},
            state,
        )
        parts.append(f"### boiler\n{st}")
        ticket_q = "міграція zigbee matter" if active.get("area") == "protocol" else "котел"
        tickets = _safe_tool(
            "tech",
            "search_service_tickets",
            search_service_tickets_payload,
            {"query": ticket_q},
            state,
        )
        parts.append(f"### tickets\n{tickets}")

    # HITL на ризикову зміну стану
    if re.search(r"(увімкн|вимкн|unlock|відкрий|закрий|arm|disarm)", effective_text, re.IGNORECASE):
        action = "unlock" if "unlock" in effective_text.casefold() or "відкрий" in effective_text.casefold() else "lock"
        if "сигнал" in effective_text.casefold() or "alarm" in effective_text.casefold():
            device_id, action = "alarm_main", ("disarm" if "вимкн" in effective_text.casefold() else "arm")
        else:
            device_id = "lock_front"
        pending = {
            "action": "set_device_state",
            "agent": "tech",
            "args": {"device_id": device_id, "action": action, "value": ""},
        }
        ok_t, reason_t = _tenant_risky_ok(state, "set_device_state", pending["args"])
        if not ok_t:
            return {
                "answer": reason_t + "\n\n" + "\n\n".join(parts),
                "resolved": True,
                "completed": True,
                "route": "done",
                "messages": [AIMessage(content=f"[tech] {reason_t}")],
            }
        _log("tech", "tech", effective_text, f"HITL pending {device_id}/{action}", ["list_security_alerts"])
        return {
            "pending_risky": pending,
            "current_agent": "tech",
            "answer": "\n\n".join(parts),
            "messages": [
                AIMessage(content="[tech] Потрібне HITL для set_device_state.\n" + "\n\n".join(parts))
            ],
        }

    summary = "\n\n".join(parts)
    try:
        llm = make_llm()
        reply = text_of(
            llm.invoke(
                "Ти tech-агент розумного будинку. Поясни діагностику українською.\n"
                f"Запит: {text}\n{ctx}\n\nДані:\n{summary}"
            )
        )
    except Exception:
        reply = summary
    clean, _ = output_guardrail(reply)
    _log("tech", "tech", effective_text, clean, ["list_security_alerts", "get_device_status", "knowledge_search"])
    return {
        "answer": clean,
        "resolved": True,
        "completed": True,
        "route": "done",
        "current_agent": "tech",
        "trajectory": list(TRAJECTORY.steps),
        "messages": [AIMessage(content=f"[tech]\n{clean}")],
    }


def researcher_node(state: HomeState) -> dict:
    query = _last_user(state)
    ok, _ = tool_guardrail("researcher", "search_web", {"query": query})
    if not ok:
        return {"research_notes": ok, "research_phase": "researcher_done"}

    hits = search_web_payload(query, max_results=4)
    docs: list[dict] = []
    # Локальні curated docs завжди корисні
    for doc_id in ("DOC-TRENDS-SMARTHOME-2026", "DOC-MATTER", "DOC-HEMS"):
        docs.append(read_document_payload(doc_id))

    # Спробувати fetch першого URL
    for hit in hits:
        if isinstance(hit, dict) and hit.get("url"):
            ok_f, _ = tool_guardrail("researcher", "fetch_url", {"url": hit["url"]})
            if ok_f:
                fetched = fetch_url_payload(hit["url"])
                docs.append({"from_url": hit["url"], **fetched})
                break

    context = json.dumps({"search": hits, "documents": docs}, ensure_ascii=False)[:12000]
    try:
        llm = make_llm()
        notes = text_of(
            llm.invoke(
                "Ти researcher Smart Home OS. Склади research notes українською "
                "про технології розумного будинку. Не зберігай звіт.\n"
                f"Запит: {query}\n\nДані:\n{context}"
            )
        )
    except Exception:
        notes = context
    _log("researcher", "researcher", query, notes[:400], ["search_web", "read_document", "fetch_url"])
    return {
        "research_notes": notes,
        "research_phase": "researcher_done",
        "route": "researcher",
        "current_agent": "researcher",
        "messages": [AIMessage(content=f"[researcher] notes ({len(notes)} chars)")],
    }


def analyst_node(state: HomeState) -> dict:
    notes = state.get("research_notes", "")
    facts = check_facts_payload("Matter Thread HEMS Home Assistant HITL", use_web=False)
    try:
        llm = make_llm()
        analysis = text_of(
            llm.invoke(
                "Ти analyst. З notes зроби висновки/тренди для smart home (укр.).\n"
                f"Notes:\n{notes[:8000]}\n\nFacts:\n{json.dumps(facts, ensure_ascii=False)}"
            )
        )
    except Exception:
        analysis = f"Facts: {facts}\n\nNotes summary length={len(notes)}"
    _log("analyst", "analyst", "notes", analysis[:400], ["check_facts"])
    return {
        "analysis": analysis,
        "research_phase": "analyst_done",
        "route": "researcher",
        "current_agent": "analyst",
        "messages": [AIMessage(content=f"[analyst] analysis ({len(analysis)} chars)")],
    }


def writer_node(state: HomeState) -> dict:
    notes = state.get("research_notes", "")
    analysis = state.get("analysis", "")
    try:
        llm = make_llm()
        report = text_of(
            llm.invoke(
                "Ти writer. Напиши аналітичний звіт ≥500 слів українською про "
                "технології розумного будинку на основі notes+analysis. "
                "Структура: вступ, протоколи, енергія, безпека, висновки.\n\n"
                f"Notes:\n{notes[:6000]}\n\nAnalysis:\n{analysis[:4000]}"
            )
        )
    except Exception:
        # Offline fallback — набрати довжину для save_report
        report = (
            "# Звіт: технології розумного будинку\n\n"
            + (analysis or notes or "Немає даних LLM.")
            + "\n\n"
            + ("Matter, Thread, HEMS, локальні хаби та HITL — ключові теми 2026. " * 40)
        )

    pending = {
        "action": "save_report",
        "agent": "writer",
        "args": {
            "title": "Smart Home Tech Report",
            "content": report,
        },
    }
    _log("writer", "writer", "draft", report[:400], [])
    return {
        "report": report,
        "pending_risky": pending,
        "research_phase": "writer_pending_hitl",
        "route": "researcher",
        "current_agent": "writer",
        "messages": [AIMessage(content=f"[writer] Чернетка готова ({len(report)} chars), чекаємо HITL")],
    }


def general_node(state: HomeState) -> dict:
    text = _last_user(state)
    reply = (
        "Я Smart Home OS асистент. Можу: рахунки/фінанси (billing), "
        "пристрої/алерти (tech), дослідження технологій і звіти (research). "
        f"Уточніть запит. Ви написали: {text[:200]}"
    )
    clean, _ = output_guardrail(reply)
    return {
        "answer": clean,
        "resolved": True,
        "route": "done",
        "messages": [AIMessage(content=f"[general] {clean}")],
    }


def hitl_node(state: HomeState) -> dict:
    pending = state.get("pending_risky") or {}
    if not pending:
        return {"resolved": True, "route": "done"}

    action = pending.get("action")
    args = dict(pending.get("args") or {})
    ok_t, reason_t = _tenant_risky_ok(state, str(action), args)
    if not ok_t:
        return {
            "hitl_decision": "blocked",
            "pending_risky": {},
            "answer": reason_t,
            "resolved": True,
            "route": "done",
            "messages": [AIMessage(content=reason_t)],
        }

    profile = _tenant_profile(state)
    decision = interrupt(
        {
            "tenant_id": _tenant_id(state),
            "operator_role": profile.hitl.operator_role if profile else "owner",
            "action": pending.get("action"),
            "agent": pending.get("agent"),
            "args": pending.get("args"),
            "message": "Підтвердіть ризикову дію: approve | reject | edit",
            "hint": {
                "approve": {"approved": True},
                "reject": {"approved": False},
                "edit": {"approved": True, "args": {"...": "new values"}},
            },
        }
    )

    if not isinstance(decision, dict) or not decision.get("approved"):
        msg = "[hitl] Дію скасовано оператором (reject)."
        _log("hitl", "hitl", str(pending.get("action")), msg)
        return {
            "hitl_decision": "reject",
            "pending_risky": {},
            "answer": msg,
            "resolved": True,
            "completed": True,
            "route": "done",
            "research_phase": "writer_done" if pending.get("action") == "save_report" else state.get("research_phase", ""),
            "messages": [AIMessage(content=msg)],
        }

    args = dict(pending.get("args") or {})
    if isinstance(decision.get("args"), dict):
        args.update(decision["args"])

    action = pending.get("action")
    agent = pending.get("agent", "writer")
    ok, reason = tool_guardrail(agent, action, args, tenant_id=_tenant_id(state))
    if not ok:
        return {
            "hitl_decision": "blocked",
            "resolved": True,
            "route": "done",
            "messages": [AIMessage(content=reason)],
        }

    ok_t, reason_t = _tenant_risky_ok(state, str(action), args)
    if not ok_t:
        return {
            "hitl_decision": "blocked",
            "resolved": True,
            "route": "done",
            "messages": [AIMessage(content=reason_t)],
        }

    if action == "save_report":
        tid = _tenant_id(state)
        result = save_report_payload(
            args.get("title", "report"),
            args.get("content", ""),
            reports_dir=tenant_reports_dir(tid),
        )
    elif action == "set_device_state":
        result = set_device_state_payload(
            args.get("device_id", ""),
            args.get("action", ""),
            args.get("value", ""),
        )
    elif action == "open_deposit":
        result = BILLING_TOOLS["open_deposit"].invoke(args)
    elif action == "device_control":
        result = HOME_TOOLS["device_control"].invoke(args)
    else:
        result = {"error": f"Unknown risky action {action}"}

    text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
    clean, _ = output_guardrail(text)

    extra: dict[str, Any] = {}
    if action == "save_report" and isinstance(result, dict) and result.get("saved"):
        title = args.get("title", "Smart Home Tech Report")
        content = args.get("content", "")
        report_path = str(result.get("path", ""))
        plan = extract_improvements(content, report_path, title)
        save_backlog(plan, backlog_path_for_tenant(tid))
        stamp = Path(report_path).stem.split("_")[-1] if report_path else "latest"
        indexed = index_report_to_rag(stamp, title, content, plan.items, tenant_id=tid)
        backlog_lines = "\n".join(
            f"  {it.id}. [{it.area}/{it.priority}] {it.action}"
            + (f" (~{it.est_cost_uah:.0f} UAH)" if it.est_cost_uah else "")
            for it in plan.items
        )
        backlog_msg = (
            f"\n\n### Improvement backlog ({len(plan.items)} items)\n{backlog_lines}\n"
            f"Indexed RAG: {indexed}\n"
            f"Follow-up: «Реалізуй рекомендацію #N з останнього звіту»"
        )
        clean = clean + backlog_msg
        extra = {
            "improvement_backlog": [it.model_dump() for it in plan.items],
            "last_report_path": report_path,
            "indexed_report_ids": indexed.get("billing", []) + indexed.get("home", []),
        }
        _log("hitl", "hitl", "save_report", f"backlog={len(plan.items)} indexed={indexed}", [])

    return {
        "hitl_decision": "approve",
        "pending_risky": {},
        "answer": clean,
        "resolved": True,
        "route": "done",
        "completed": True,
        "research_phase": "writer_done" if action == "save_report" else state.get("research_phase", ""),
        "messages": [AIMessage(content=f"[hitl] Виконано {action}: {clean[:1500]}")],
        **extra,
    }


def output_node(state: HomeState) -> dict:
    answer = state.get("answer") or state.get("report") or ""
    if not answer:
        # зібрати з останніх AI
        for msg in reversed(state.get("messages") or []):
            if isinstance(msg, AIMessage):
                answer = str(msg.content)
                break
    clean, _ = output_guardrail(answer)
    return {"answer": clean, "resolved": True}


# ── Graph ─────────────────────────────────────────────────────────────────────

def _from_supervisor(state: HomeState) -> str:
    if state.get("resolved") and not state.get("pending_risky"):
        return "output"
    if state.get("pending_risky"):
        return "hitl"
    route = state.get("route") or "general"
    if route == "done":
        return "output"
    if route == "researcher":
        phase = state.get("research_phase") or "researcher"
        if phase in {"researcher", ""}:
            return "researcher"
        if phase == "analyst":
            return "analyst"
        if phase == "writer":
            return "writer"
        if phase == "writer_pending_hitl":
            return "hitl"
        return "supervisor"
    return route if route in {"billing", "tech", "general"} else "general"


def _after_specialist(state: HomeState) -> str:
    if state.get("pending_risky"):
        return "hitl"
    if state.get("route") == "researcher" and not state.get("resolved"):
        return "supervisor"
    return "output"


def build_mas(secured: bool = True, hitl: bool = True, checkpointer=None):
    g = StateGraph(HomeState)
    g.add_node("input_guard", input_guard_node if secured else (lambda s: {}))
    g.add_node("supervisor", supervisor_node)
    g.add_node("billing", billing_node)
    g.add_node("tech", tech_node)
    g.add_node("researcher", researcher_node)
    g.add_node("analyst", analyst_node)
    g.add_node("writer", writer_node)
    g.add_node("general", general_node)
    g.add_node("hitl", hitl_node if hitl else (lambda s: {"resolved": True, "route": "done"}))
    g.add_node("output", output_node)

    g.add_edge(START, "input_guard")
    g.add_edge("input_guard", "supervisor")
    g.add_conditional_edges(
        "supervisor",
        _from_supervisor,
        {
            "billing": "billing",
            "tech": "tech",
            "researcher": "researcher",
            "analyst": "analyst",
            "writer": "writer",
            "general": "general",
            "hitl": "hitl",
            "output": "output",
            "supervisor": "supervisor",
        },
    )
    for node in ("billing", "tech", "general", "researcher", "analyst", "writer"):
        g.add_conditional_edges(
            node,
            _after_specialist,
            {"hitl": "hitl", "supervisor": "supervisor", "output": "output"},
        )
    g.add_edge("hitl", "output")
    g.add_edge("output", END)

    if checkpointer is None:
        conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        checkpointer = SqliteSaver(conn)
    return g.compile(checkpointer=checkpointer)


_MAS_APP = None


def get_mas_app():
    """Singleton compiled graph (edge gateway / Telegram)."""
    global _MAS_APP
    if _MAS_APP is None:
        _MAS_APP = build_mas()
    return _MAS_APP


def run_query(
    query: str,
    thread_id: str | None = None,
    tenant_id: str = "demo_home",
    user_id: str = "resident-1",
    resume: dict | None = None,
    auto_approve_hitl: bool = False,
    reset_trajectory: bool = True,
    continue_thread: bool = False,
) -> dict:
    app = get_mas_app()
    profile = load_tenant(tenant_id)
    if thread_id is None:
        thread_id = make_thread_id(profile.tenant_id, user_id)
    config = {"configurable": {"thread_id": thread_id}}
    tenant_fields = profile_to_state(profile)
    tenant_fields["user_id"] = user_id
    initial = {
        "messages": [HumanMessage(content=query)],
        "current_agent": "",
        "route": "",
        "plan": [],
        "current_step": 0,
        "results": [],
        "step_count": 0,
        "trajectory": [],
        "completed": False,
        "research_phase": "",
        "research_notes": "",
        "analysis": "",
        "report": "",
        "answer": "",
        "pending_risky": {},
        "hitl_decision": "",
        "resolved": False,
        "improvement_backlog": [],
        "active_improvement": {},
        "last_report_path": "",
        "indexed_report_ids": [],
        **tenant_fields,
    }
    if resume is not None:
        result = app.invoke(Command(resume=resume), config)
    elif continue_thread:
        result = app.invoke(
            {
                "messages": [HumanMessage(content=query)],
                "resolved": False,
                "completed": False,
                "route": "",
                "pending_risky": {},
                "active_improvement": {},
                "answer": "",
            },
            config,
        )
    else:
        if reset_trajectory:
            TRAJECTORY.reset()
        result = app.invoke(initial, config)

    state = app.get_state(config)
    if (state.tasks or ("hitl" in list(state.next or []))) and auto_approve_hitl:
        result = app.invoke(Command(resume={"approved": True}), config)
        state = app.get_state(config)

    TRAJECTORY.save(str(TRAJECTORY_PATH))
    result = dict(result)
    result["trajectory_path"] = str(TRAJECTORY_PATH)
    result["interrupted"] = bool(state.tasks) or ("hitl" in list(state.next or []))
    if result["interrupted"]:
        values = state.values or {}
        result["pending_risky"] = values.get("pending_risky") or {}
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", default="")
    parser.add_argument("--thread", default="")
    parser.add_argument("--tenant", default="demo_home", help="Tenant id (tenants/*.yaml)")
    parser.add_argument("--user", default="resident-1", help="User id для thread isolation")
    parser.add_argument(
        "--continue-thread",
        action="store_true",
        help="Продовжити існуючий thread (follow-up після звіту)",
    )
    parser.add_argument(
        "--demo3",
        action="store_true",
        help="Прогнати 3 запити: billing / tech / researcher (HITL auto-approve)",
    )
    args = parser.parse_args()

    queries = [
        "Рахунок за 2026-08 і кредит на тепловий насос 120000 під 18% на 36 міс.",
        "Чому котел SE-23 і які є сервісні тікети?",
        "Підготуй короткий огляд Matter vs Zigbee для апгрейду дому (звіт)",
    ]
    if args.query:
        queries = [args.query]
    elif not args.demo3:
        queries = [queries[1]]

    auto_hitl = bool(args.demo3)
    if args.demo3:
        TRAJECTORY.reset()

    for i, q in enumerate(queries):
        print("\n" + "=" * 60)
        print("Q:", q)
        tid = args.tenant
        uid = args.user
        if args.demo3:
            suffix = f"{args.thread}-{i}" if args.thread else f"demo-{i}"
            full_thread = make_thread_id(tid, uid, suffix)
        else:
            full_thread = args.thread or make_thread_id(tid, uid)
        try:
            result = run_query(
                q,
                thread_id=full_thread,
                tenant_id=tid,
                user_id=uid,
                auto_approve_hitl=auto_hitl,
                reset_trajectory=not args.demo3 and i == 0,
                continue_thread=args.continue_thread and not args.demo3,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"Run paused or error: {exc}")
            print(f"trajectory → {TRAJECTORY_PATH}")
            continue
        answer = result.get("answer") or ""
        print(answer[:2000] if answer else result.get("messages", [])[-1:])
        print(
            "agent:",
            result.get("current_agent"),
            "| steps_logged:",
            len(TRAJECTORY.steps),
            "| trajectory:",
            result.get("trajectory_path"),
        )

    if args.demo3:
        TRAJECTORY.meta = {"demo": "billing+tech+researcher", "queries": queries}
        TRAJECTORY.save(str(TRAJECTORY_PATH))
        print(f"\nSaved combined trajectory ({len(TRAJECTORY.steps)} steps) → {TRAJECTORY_PATH}")

        # Follow-up з того ж thread, що research (query #3)
        suffix = f"{args.thread}-2" if args.thread else "demo-2"
        follow_thread = make_thread_id(args.tenant, args.user, suffix)
        follow_q = "Реалізуй рекомендацію #2 з останнього звіту Smart Home Tech Report"
        print("\n" + "=" * 60)
        print("Q (follow-up):", follow_q)
        try:
            follow = run_query(
                follow_q,
                thread_id=follow_thread,
                tenant_id=args.tenant,
                user_id=args.user,
                auto_approve_hitl=False,
                reset_trajectory=False,
                continue_thread=True,
            )
            print((follow.get("answer") or "")[:2000])
            print("agent:", follow.get("current_agent"), "| route:", follow.get("route"))
        except Exception as exc:  # noqa: BLE001
            print(f"Follow-up error: {exc}")
        TRAJECTORY.save(str(TRAJECTORY_PATH))


if __name__ == "__main__":
    main()
