"""Telegram: чат з асистентом + HITL Approve/Reject."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import DATA  # noqa: E402
from mas_langgraph import run_query  # noqa: E402
from tenant_onboarding import make_thread_id  # noqa: E402

TENANT_ID = os.getenv("TENANT_ID", "kushneruk_home")
OWNER_CHAT = os.getenv("TELEGRAM_OWNER_CHAT_ID", "").strip()
SESSIONS_PATH = DATA / "telegram_sessions.json"
API = "https://api.telegram.org/bot{token}/{method}"


def _load_sessions() -> dict[str, str]:
    if not SESSIONS_PATH.exists():
        return {}
    try:
        return json.loads(SESSIONS_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _save_sessions(data: dict[str, str]) -> None:
    SESSIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SESSIONS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _user_id(chat_id: str) -> str:
    return f"tg-{chat_id}"


def _thread_id(chat_id: str) -> str:
    sessions = _load_sessions()
    if chat_id in sessions:
        return sessions[chat_id]
    tid = make_thread_id(TENANT_ID, _user_id(chat_id))
    sessions[chat_id] = tid
    _save_sessions(sessions)
    return tid


def _format_pending(pending: dict[str, Any] | None) -> str:
    if not pending:
        return "Потрібне підтвердження дії."
    action = pending.get("action") or pending.get("tool") or "risky_action"
    args = pending.get("args") or {}
    return f"⚠️ HITL: `{action}`\n```\n{json.dumps(args, ensure_ascii=False, indent=2)[:900]}\n```"


def _hitl_keyboard(thread_id: str) -> dict:
    cb_ok = f"hitl:approve:{thread_id}"[:64]
    cb_no = f"hitl:reject:{thread_id}"[:64]
    return {
        "inline_keyboard": [
            [
                {"text": "✅ Approve", "callback_data": cb_ok},
                {"text": "❌ Reject", "callback_data": cb_no},
            ]
        ]
    }


async def _tg_call(token: str, method: str, payload: dict) -> dict:
    url = API.format(token=token, method=method)
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(data)
    return data


async def send_message(token: str, chat_id: str, text: str, reply_markup: dict | None = None) -> None:
    payload: dict[str, Any] = {"chat_id": chat_id, "text": text[:4096], "parse_mode": "Markdown"}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    await _tg_call(token, "sendMessage", payload)


async def _handle_text(token: str, chat_id: str, text: str) -> None:
    if OWNER_CHAT and chat_id != OWNER_CHAT:
        await send_message(token, chat_id, "Доступ лише для власника цього дому.")
        return

    thread = _thread_id(chat_id)
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(
        None,
        lambda: run_query(
            text,
            thread_id=thread,
            tenant_id=TENANT_ID,
            user_id=_user_id(chat_id),
            reset_trajectory=False,
        ),
    )
    answer = str(result.get("answer") or "").strip() or "Готово."
    if result.get("interrupted"):
        pending = result.get("pending_risky")
        await send_message(
            token,
            chat_id,
            answer + "\n\n" + _format_pending(pending if isinstance(pending, dict) else None),
            reply_markup=_hitl_keyboard(thread),
        )
    else:
        await send_message(token, chat_id, answer[:4000])


async def _handle_callback(token: str, chat_id: str, data: str, callback_id: str) -> None:
    if not data.startswith("hitl:"):
        return
    parts = data.split(":", 2)
    if len(parts) != 3:
        return
    _, decision, thread = parts
    approved = decision == "approve"
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(
        None,
        lambda: run_query(
            "",
            thread_id=thread,
            tenant_id=TENANT_ID,
            user_id=_user_id(chat_id),
            resume={"approved": approved},
            reset_trajectory=False,
        ),
    )
    label = "схвалено" if approved else "відхилено"
    answer = str(result.get("answer") or "").strip()
    await _tg_call(token, "answerCallbackQuery", {"callback_query_id": callback_id})
    await send_message(token, chat_id, f"HITL {label}.\n\n{answer[:3500]}")


async def telegram_poll_loop() -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        return

    offset = 0
    if OWNER_CHAT:
        await send_message(token, OWNER_CHAT, f"Smart Home OS edge online · tenant `{TENANT_ID}`")

    while True:
        try:
            data = await _tg_call(
                token,
                "getUpdates",
                {"timeout": 30, "offset": offset, "allowed_updates": ["message", "callback_query"]},
            )
            for upd in data.get("result", []):
                offset = max(offset, int(upd["update_id"]) + 1)
                if "message" in upd:
                    msg = upd["message"]
                    chat_id = str(msg["chat"]["id"])
                    text = (msg.get("text") or "").strip()
                    if text.startswith("/start"):
                        await send_message(
                            token,
                            chat_id,
                            "Smart Home OS 🏠\nНапишіть запит (billing / tech / research).",
                        )
                    elif text:
                        await _handle_text(token, chat_id, text)
                elif "callback_query" in upd:
                    cb = upd["callback_query"]
                    chat_id = str(cb["message"]["chat"]["id"])
                    await _handle_callback(
                        token,
                        chat_id,
                        cb.get("data") or "",
                        cb["id"],
                    )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            print("telegram poll error:", exc)
            await asyncio.sleep(5)


def start_telegram_background() -> asyncio.Task:
    return asyncio.create_task(telegram_poll_loop())
