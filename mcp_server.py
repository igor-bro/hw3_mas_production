"""MCP Server — Smart Home OS + Research.

Home: пристрої, енергія, безпека, тікети.
Research: реальний веб-пошук, fetch URL, звіти.

Запуск:
    python mcp_server.py
    npx @modelcontextprotocol/inspector python mcp_server.py
"""
from __future__ import annotations

import json
import warnings
from datetime import datetime, timezone
from typing import Any

from mcp.server.fastmcp import FastMCP

from research_kb import (
    DOCUMENTS,
    REPORTS_DIR,
    check_facts_payload,
    fetch_url_payload,
    read_document_payload,
    save_report_payload,
    search_web_payload,
)

warnings.filterwarnings("ignore", module="pydantic_settings")

mcp = FastMCP(
    name="smart_home_server",
    instructions=(
        "MCP-сервер Smart Home OS: пристрої, білінг енергії, безпека, тікети; "
        "та research-шар (реальний search_web, fetch_url, звіти). "
        "Ризикові: set_device_state, save_report — HITL у MAS."
    ),
    log_level="WARNING",
)

# ── Дані будинку (розширені) ──────────────────────────────────────────────────

DEVICES: dict[str, dict[str, Any]] = {
    "hvac_living": {
        "room": "living",
        "kind": "climate",
        "on": True,
        "settings": {"target_c": 21.0, "mode": "heat"},
        "firmware": "2.4.1",
        "error_code": None,
    },
    "lock_front": {
        "room": "hallway",
        "kind": "lock",
        "on": True,  # True = locked
        "settings": {"auto_lock": True},
        "firmware": "1.8.0",
        "error_code": None,
    },
    "alarm_main": {
        "room": "hallway",
        "kind": "alarm",
        "on": False,  # armed when True
        "settings": {"mode": "home"},
        "firmware": "3.1.0",
        "error_code": None,
    },
    "cam_yard": {
        "room": "outside",
        "kind": "camera",
        "on": True,
        "settings": {"recording": True, "night_vision": True},
        "firmware": "5.0.2",
        "error_code": None,
    },
    "boiler": {
        "room": "utility",
        "kind": "boiler",
        "on": True,
        "settings": {"target_c": 55.0},
        "firmware": "1.2.0",
        "error_code": "SE-23",  # демо для tech-агента
    },
    "light_living": {
        "room": "living",
        "kind": "light",
        "on": False,
        "settings": {"brightness": 70},
        "firmware": "1.0.5",
        "error_code": None,
    },
}

ENERGY_BILLS: dict[str, dict[str, Any]] = {
    "2026-08": {
        "kwh": 312.4,
        "tariff": "day_night",
        "amount_uah": 1890.50,
        "status": "unpaid",
        "due_date": "2026-09-10",
        "resident_email": "oleh@example.com",  # PII — не віддаємо в get без потреби
    },
    "2026-07": {
        "kwh": 298.1,
        "tariff": "day_night",
        "amount_uah": 1760.00,
        "status": "paid",
        "due_date": "2026-08-10",
        "resident_email": "oleh@example.com",
    },
}

SECURITY_ALERTS: list[dict[str, Any]] = [
    {
        "id": "ALT-001",
        "severity": "medium",
        "message": "Рух біля cam_yard о 02:14",
        "device_id": "cam_yard",
        "acked": False,
    },
    {
        "id": "ALT-002",
        "severity": "high",
        "message": "boiler помилка SE-23 (немає запалювання)",
        "device_id": "boiler",
        "acked": False,
    },
]

SERVICE_TICKETS: dict[str, dict[str, Any]] = {
    "HTK-001": {
        "subject": "Котел не гріє після оновлення прошивки",
        "status": "open",
        "category": "tech",
        "device_id": "boiler",
        "resident_id": "R-100",
    },
    "HTK-002": {
        "subject": "Не списано платіж за енергію серпень 2026",
        "status": "open",
        "category": "billing",
        "device_id": None,
        "resident_id": "R-100",
    },
}

VALID_DEVICE_ACTIONS = {
    "on",
    "off",
    "lock",
    "unlock",
    "arm",
    "disarm",
    "set_temp",
    "set_brightness",
}


# ── Бізнес-логіка (для тестів без transport) ──────────────────────────────────

def get_device_status_payload(device_id: str) -> dict[str, Any]:
    device = DEVICES.get(device_id)
    if not device:
        return {"error": f"Пристрій {device_id} не знайдено. Відомі: {sorted(DEVICES)}"}
    return {"device_id": device_id, **device}


def get_energy_bill_payload(period: str) -> dict[str, Any]:
    """period: YYYY-MM. PII email не повертаємо."""
    bill = ENERGY_BILLS.get(period)
    if not bill:
        return {
            "error": f"Рахунок за період {period} не знайдено. "
            f"Доступні: {sorted(ENERGY_BILLS)}"
        }
    safe = {k: v for k, v in bill.items() if k != "resident_email"}
    return {"period": period, **safe}


def list_security_alerts_payload(only_unacked: bool = True) -> list[dict[str, Any]]:
    alerts = SECURITY_ALERTS
    if only_unacked:
        alerts = [a for a in alerts if not a.get("acked")]
    return alerts or [{"id": None, "message": "Немає активних алертів"}]


def search_service_tickets_payload(query: str) -> list[dict[str, Any]]:
    q = query.lower().strip()
    if not q:
        return [{"error": "Порожній пошуковий запит."}]
    found = []
    for tid, ticket in SERVICE_TICKETS.items():
        hay = f"{tid} {ticket['subject']} {ticket['category']} {ticket['status']}".lower()
        if any(w in hay for w in q.split() if len(w) > 2) or q in hay:
            found.append({"ticket_id": tid, **ticket})
    return found or [{"ticket_id": None, "message": f'Нічого не знайдено для "{query}"'}]


def set_device_state_payload(
    device_id: str,
    action: str,
    value: str = "",
) -> dict[str, Any]:
    """Ризикова зміна стану пристрою (HITL у MAS)."""
    device = DEVICES.get(device_id)
    if not device:
        return {"error": f"Пристрій {device_id} не знайдено."}
    action = action.lower().strip()
    if action not in VALID_DEVICE_ACTIONS:
        return {
            "error": f"Невідома дія {action!r}. Дозволено: {sorted(VALID_DEVICE_ACTIONS)}"
        }

    kind = device["kind"]
    old = {"on": device["on"], "settings": dict(device["settings"])}

    try:
        if action in {"on", "off"}:
            device["on"] = action == "on"
        elif action == "lock":
            if kind != "lock":
                return {"error": "lock лише для kind=lock"}
            device["on"] = True
        elif action == "unlock":
            if kind != "lock":
                return {"error": "unlock лише для kind=lock"}
            device["on"] = False
        elif action == "arm":
            if kind != "alarm":
                return {"error": "arm лише для kind=alarm"}
            device["on"] = True
            if value:
                device["settings"]["mode"] = value
        elif action == "disarm":
            if kind != "alarm":
                return {"error": "disarm лише для kind=alarm"}
            device["on"] = False
        elif action == "set_temp":
            if kind not in {"climate", "boiler"}:
                return {"error": "set_temp лише для climate/boiler"}
            temp = float(value)
            if temp < 5 or temp > 35 and kind == "climate":
                return {"error": f"Небезпечна температура {temp}°C для climate"}
            if kind == "boiler" and (temp < 30 or temp > 75):
                return {"error": f"Небезпечна температура бойлера {temp}°C"}
            device["settings"]["target_c"] = temp
            device["on"] = True
        elif action == "set_brightness":
            if kind != "light":
                return {"error": "set_brightness лише для light"}
            bri = int(value)
            if bri < 0 or bri > 100:
                return {"error": "brightness має бути 0–100"}
            device["settings"]["brightness"] = bri
            device["on"] = bri > 0
    except ValueError:
        return {"error": f"Некоректне value={value!r} для action={action}"}

    return {
        "updated": device_id,
        "action": action,
        "value": value,
        "old": old,
        "new": {"on": device["on"], "settings": device["settings"]},
        "timestamp": datetime.now(tz=timezone.utc).isoformat(),
        "warning": "Ризикова дія — у production лише після HITL",
    }


# ── MCP Tools ─────────────────────────────────────────────────────────────────

@mcp.tool()
def get_device_status(device_id: str) -> str:
    """Отримати статус пристрою розумного будинку.

    Args:
        device_id: ID пристрою, напр. hvac_living, lock_front, boiler, alarm_main.
    """
    try:
        return json.dumps(
            get_device_status_payload(device_id), ensure_ascii=False, indent=2
        )
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)}, ensure_ascii=False)


@mcp.tool()
def get_energy_bill(period: str) -> str:
    """Отримати рахунок за електроенергію за період YYYY-MM (без PII email).

    Args:
        period: Період у форматі YYYY-MM, наприклад 2026-08.
    """
    try:
        return json.dumps(
            get_energy_bill_payload(period), ensure_ascii=False, indent=2
        )
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)}, ensure_ascii=False)


@mcp.tool()
def list_security_alerts(only_unacked: bool = True) -> str:
    """Список алертів безпеки (рух, помилки пристроїв).

    Args:
        only_unacked: Якщо true — лише непідтверджені алерти.
    """
    try:
        return json.dumps(
            list_security_alerts_payload(only_unacked), ensure_ascii=False, indent=2
        )
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)}, ensure_ascii=False)


@mcp.tool()
def search_service_tickets(query: str) -> str:
    """Пошук сервісних тікетів будинку за текстом.

    Args:
        query: Ключові слова, напр. котел, платіж, SE-23.
    """
    try:
        return json.dumps(
            search_service_tickets_payload(query), ensure_ascii=False, indent=2
        )
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)}, ensure_ascii=False)


@mcp.tool()
def set_device_state(device_id: str, action: str, value: str = "") -> str:
    """Змінити стан пристрою. РИЗИКОВА дія (замок, сигналізація, температура).

    У MAS має проходити через Human-in-the-Loop перед виконанням.

    Args:
        device_id: ID пристрою.
        action: on|off|lock|unlock|arm|disarm|set_temp|set_brightness.
        value: Додаткове значення (температура, brightness, режим alarm).
    """
    try:
        return json.dumps(
            set_device_state_payload(device_id, action, value),
            ensure_ascii=False,
            indent=2,
        )
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)}, ensure_ascii=False)


# ── Resources ─────────────────────────────────────────────────────────────────

@mcp.resource("faq://home")
def faq_home() -> str:
    """FAQ розумного будинку — readonly довідник для researcher."""
    faq = [
        {
            "q": "Що означає помилка SE-23 на котлі?",
            "a": "Немає запалювання. Перевірте газ, скиньте помилку, викличте сервіс якщо повторюється.",
        },
        {
            "q": "Як оплатити рахунок за енергію?",
            "a": "У застосунку Home → Енергія → період → Оплатити. Статус unpaid зміниться на paid за 1–2 доби.",
        },
        {
            "q": "Чи можна вимкнути сигналізацію віддалено?",
            "a": "Так, але дія disarm вважається ризиковою і вимагає підтвердження власника (HITL).",
        },
        {
            "q": "Які сцени підтримуються?",
            "a": "home, away, night. Away вмикає alarm і блокує замок; night приглушує світло.",
        },
    ]
    return json.dumps(faq, ensure_ascii=False, indent=2)


@mcp.resource("policy://security")
def policy_security() -> str:
    """Політика безпеки доступу до пристроїв."""
    return (
        "Smart Home Security Policy\n"
        "1. unlock / disarm — лише після HITL власника.\n"
        "2. set_temp поза 16–24°C для житлових кімнат — потребує підтвердження.\n"
        "3. PII мешканців не повертаються з MCP energy tools.\n"
        "4. Усі ризикові дії логуються з timestamp у audit trail.\n"
        f"Updated: {datetime.now(tz=timezone.utc).strftime('%Y-%m-%d')} UTC\n"
    )


# Research tools (smart home tech, реальний веб)

@mcp.tool()
def search_web(query: str, max_results: int = 5) -> str:
    """Реальний веб-пошук (Tavily або DuckDuckGo) по технологіях розумного дому.

    Args:
        query: Запит, напр. "Matter Thread smart home trends 2026".
        max_results: Кількість результатів 1–10.
    """
    try:
        return json.dumps(
            search_web_payload(query, max_results=max_results),
            ensure_ascii=False,
            indent=2,
        )
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)}, ensure_ascii=False)


@mcp.tool()
def fetch_url(url: str) -> str:
    """Завантажити текст веб-сторінки за URL з результатів search_web.

    Args:
        url: Повний http(s) URL.
    """
    try:
        return json.dumps(fetch_url_payload(url), ensure_ascii=False, indent=2)
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)}, ensure_ascii=False)


@mcp.tool()
def read_document(doc_id: str) -> str:
    """Прочитати curated локальний документ KB (Matter, HEMS, HA тощо).

    Args:
        doc_id: Наприклад DOC-MATTER, DOC-HEMS, DOC-TRENDS-SMARTHOME-2026.
    """
    try:
        return json.dumps(read_document_payload(doc_id), ensure_ascii=False, indent=2)
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)}, ensure_ascii=False)


@mcp.tool()
def check_facts(statement: str, use_web: bool = True) -> str:
    """Перевірити твердження: локальна KB, за потреби короткий веб-пошук.

    Args:
        statement: Твердження для перевірки.
        use_web: Якщо true і локально немає збігу — додатковий search_web.
    """
    try:
        return json.dumps(
            check_facts_payload(statement, use_web=use_web),
            ensure_ascii=False,
            indent=2,
        )
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)}, ensure_ascii=False)


@mcp.tool()
def save_report(title: str, content: str) -> str:
    """Зберегти аналітичний звіт (smart home tech). РИЗИКОВА дія → HITL.

    Args:
        title: Заголовок звіту.
        content: Текст звіту (мінімум 100 символів).
    """
    try:
        return json.dumps(
            save_report_payload(title, content), ensure_ascii=False, indent=2
        )
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc)}, ensure_ascii=False)


@mcp.resource("research://info")
def research_info() -> str:
    """Метаінформація research-шару: документи, reports dir, search backend."""
    topics = sorted({d["topic"] for d in DOCUMENTS.values()})
    backend = (
        "tavily" if __import__("os").getenv("TAVILY_API_KEY", "").strip() else "duckduckgo"
    )
    return (
        "Smart Home Research MCP\n"
        f"Search backend: {backend} (real web)\n"
        f"Local documents: {len(DOCUMENTS)}\n"
        f"Topics: {', '.join(topics)}\n"
        f"Reports dir: {REPORTS_DIR}\n"
        f"Last updated: {datetime.now(tz=timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"
    )


# ── Prompts ───────────────────────────────────────────────────────────────────

@mcp.prompt()
def home_support_reply(
    resident_name: str,
    issue_summary: str,
    tone: str = "professional",
) -> str:
    """Шаблон відповіді мешканцю щодо проблеми з будинком.

    Args:
        resident_name: Ім'я мешканця.
        issue_summary: Короткий опис проблеми.
        tone: professional | empathetic | concise.
    """
    tones = {
        "professional": "Сформулюй формальну чітку відповідь",
        "empathetic": "Сформулюй теплу відповідь з визнанням незручностей",
        "concise": "Сформулюй коротку відповідь без зайвих фраз",
    }
    guide = tones.get(tone, tones["professional"])
    return (
        f"{guide} мешканцю {resident_name}. "
        f"Тема: {issue_summary}. "
        "Запропонуй наступний крок, орієнтовні строки та чи потрібен виїзд сервісу."
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
