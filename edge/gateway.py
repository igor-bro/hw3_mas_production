"""HTTP API для edge Smart Home OS (mini PC / Docker).

Ендпоінти:
  GET  /health
  GET  /status
  POST /chat  {"query": "...", "user_id": "owner-1", "continue_thread": false}
  POST /hitl  {"approved": true, "user_id": "owner-1"}
"""

from __future__ import annotations

import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import DATA  # noqa: E402
from mas_langgraph import get_mas_app, run_query  # noqa: E402
from tenant_onboarding import load_tenant, make_thread_id  # noqa: E402

DEFAULT_TENANT = os.getenv("TENANT_ID", "kushneruk_home")
DEFAULT_USER = os.getenv("EDGE_USER_ID", "owner-1")


class ChatRequest(BaseModel):
    query: str = Field(min_length=1, max_length=8000)
    user_id: str = Field(default=DEFAULT_USER, min_length=1, max_length=64)
    continue_thread: bool = False
    thread_id: str | None = None


class HitlRequest(BaseModel):
    approved: bool
    user_id: str = Field(default=DEFAULT_USER, min_length=1, max_length=64)
    thread_id: str | None = None
    args: dict[str, Any] | None = None


def _thread_for(user_id: str, thread_id: str | None) -> str:
    if thread_id:
        return thread_id
    return make_thread_id(DEFAULT_TENANT, user_id)


def _format_answer(result: dict) -> str:
    answer = str(result.get("answer") or "").strip()
    if answer:
        return answer
    messages = result.get("messages") or []
    if messages:
        last = messages[-1]
        content = getattr(last, "content", last)
        return str(content)[:4000]
    return ""


def _pending_hitl(thread_id: str) -> dict | None:
    app = get_mas_app()
    state = app.get_state({"configurable": {"thread_id": thread_id}})
    if state.tasks or ("hitl" in list(state.next or [])):
        values = state.values or {}
        return values.get("pending_risky") or {}
    return None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    DATA.mkdir(parents=True, exist_ok=True)
    get_mas_app()
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    tg_task = None
    if token:
        from edge.hitl_telegram import start_telegram_background

        tg_task = start_telegram_background()
    yield
    if tg_task is not None:
        tg_task.cancel()


app = FastAPI(title="Smart Home OS Edge", version="0.1.0", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "tenant": DEFAULT_TENANT}


@app.get("/status")
def status() -> dict[str, Any]:
    profile = load_tenant(DEFAULT_TENANT)
    return {
        "tenant_id": profile.tenant_id,
        "display_name": profile.display_name,
        "data_dir": str(DATA),
        "devices": profile.devices,
        "telegram": bool(os.getenv("TELEGRAM_BOT_TOKEN")),
    }


@app.post("/chat")
def chat(body: ChatRequest) -> dict[str, Any]:
    thread_id = _thread_for(body.user_id, body.thread_id)
    try:
        result = run_query(
            body.query,
            thread_id=thread_id,
            tenant_id=DEFAULT_TENANT,
            user_id=body.user_id,
            reset_trajectory=False,
            continue_thread=body.continue_thread,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    pending = _pending_hitl(thread_id)
    return {
        "thread_id": thread_id,
        "answer": _format_answer(result),
        "agent": result.get("current_agent"),
        "route": result.get("route"),
        "interrupted": result.get("interrupted") or pending is not None,
        "pending_risky": pending,
    }


@app.post("/hitl")
def hitl(body: HitlRequest) -> dict[str, Any]:
    thread_id = _thread_for(body.user_id, body.thread_id)
    pending = _pending_hitl(thread_id)
    if not pending:
        raise HTTPException(status_code=409, detail="Немає очікуваного HITL для цього thread")

    resume: dict[str, Any] = {"approved": body.approved}
    if body.args:
        resume["args"] = body.args

    try:
        result = run_query(
            "",
            thread_id=thread_id,
            tenant_id=DEFAULT_TENANT,
            user_id=body.user_id,
            resume=resume,
            reset_trajectory=False,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return {
        "thread_id": thread_id,
        "hitl_decision": result.get("hitl_decision"),
        "answer": _format_answer(result),
        "interrupted": result.get("interrupted"),
    }
