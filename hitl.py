"""HITL-демо: approve / reject / edit для ризикових дій.

Приклади:
    python hitl.py unlock --decision approve
    python hitl.py unlock --decision reject
    python hitl.py unlock --decision edit --args "{\"action\":\"lock\"}"
    python hitl.py save
"""
from __future__ import annotations

import argparse
import json

from langchain_core.messages import HumanMessage
from langgraph.types import Command

from mas_langgraph import build_mas


def _initial(query: str) -> dict:
    return {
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
    }


def _waiting_hitl(state) -> bool:
    if state.tasks:
        return True
    nxt = list(state.next or [])
    return "hitl" in nxt


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("scenario", choices=["unlock", "deposit", "save"])
    p.add_argument("--decision", choices=["approve", "reject", "edit"], default="approve")
    p.add_argument("--args", default="")
    p.add_argument("--thread", default="hitl-demo")
    args = p.parse_args()

    queries = {
        "unlock": "Unlock вхідні двері lock_front",
        "deposit": "Відкрий депозит на ремонт кухні",
        "save": "Підготуй звіт про Matter і Zigbee тренди 2026 для розумного будинку",
    }
    query = queries[args.scenario]
    app = build_mas()
    config = {"configurable": {"thread_id": args.thread}}

    app.invoke(_initial(query), config)
    state = app.get_state(config)

    if not _waiting_hitl(state):
        print("WARN: граф не зупинився на HITL. state.next=", state.next)
        values = state.values or {}
        print("pending_risky:", values.get("pending_risky"))
        print("answer:", str(values.get("answer") or "")[:800])
        return

    if args.decision == "reject":
        resume: dict = {"approved": False}
    elif args.decision == "edit":
        extra = json.loads(args.args) if args.args else {}
        resume = {"approved": True, "args": extra}
    else:
        resume = {"approved": True}

    result = app.invoke(Command(resume=resume), config)
    print("hitl_decision:", result.get("hitl_decision"))
    print("answer:", str(result.get("answer") or "")[:800])


if __name__ == "__main__":
    main()
