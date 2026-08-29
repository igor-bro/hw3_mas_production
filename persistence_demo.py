"""Демо SqliteSaver persistence: start → interrupt → resume."""
from __future__ import annotations

import argparse
import json

from langchain_core.messages import HumanMessage
from langgraph.types import Command

from mas_langgraph import build_mas, DB_PATH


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


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["start", "state", "resume-approve", "resume-reject"])
    p.add_argument("--thread", default="persist-1")
    args = p.parse_args()

    app = build_mas()
    config = {"configurable": {"thread_id": args.thread}}
    print("DB:", DB_PATH)

    if args.cmd == "start":
        # Ризикова дія → interrupt
        app.invoke(_initial("Unlock вхідні двері lock_front"), config)
        st = app.get_state(config)
        print("interrupted tasks:", bool(st.tasks))
        print("next:", st.next)
        return

    if args.cmd == "state":
        st = app.get_state(config)
        values = st.values or {}
        print(json.dumps({
            "next": list(st.next or []),
            "current_agent": values.get("current_agent"),
            "pending_risky": values.get("pending_risky"),
            "resolved": values.get("resolved"),
        }, ensure_ascii=False, indent=2))
        return

    resume = {"approved": args.cmd == "resume-approve"}
    result = app.invoke(Command(resume=resume), config)
    print("hitl_decision:", result.get("hitl_decision"))
    print("answer:", str(result.get("answer") or "")[:500])


if __name__ == "__main__":
    main()
