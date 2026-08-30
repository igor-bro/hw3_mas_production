"""Research & Report для технологій розумного будинку.

search_web — Tavily або DuckDuckGo (ddgs).
fetch_url, read_document, check_facts, save_report (HITL у MAS).
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from config import DATA

REPORTS_DIR = DATA / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

# Обмеження безпеки для fetch_url
_BLOCKED_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})
_MAX_FETCH_CHARS = 12_000
_FETCH_TIMEOUT = 20.0

# Контент орієнтований на демо: тренди smart home 2026, протоколи, енергія, безпека.

DOCUMENTS: dict[str, dict[str, Any]] = {
    "DOC-MATTER": {
        "title": "Matter 1.3+: interoperabilність пристроїв розумного дому",
        "topic": "protocol",
        "year": 2026,
        "author_email": "standards@csa.example",
        "summary": (
            "Matter (Connectivity Standards Alliance) — відкритий IP-протокол "
            "для сумісності ламп, замків, клімату та сенсорів між Apple, Google, "
            "Amazon і локальними хабами. У 2025–2026 зросла підтримка камер, "
            "роботів-пилососів і energy reporting. Рекомендація для нових "
            "інсталяцій: Matter over Thread + локальний контролер (Home Assistant / hub)."
        ),
        "keywords": ["matter", "thread", "interoperability", "csa", "protocol"],
    },
    "DOC-ZIGBEE-THREAD": {
        "title": "Zigbee vs Thread у сучасних домівках",
        "topic": "protocol",
        "year": 2026,
        "author_email": "rf@iot.example",
        "summary": (
            "Zigbee лишається масовим для legacy-пристроїв і недорогих сенсорів. "
            "Thread дає IPv6 mesh і краще масштабується з Matter. Практична схема: "
            "не мігрувати все одразу — bridge для Zigbee, нові покупки — Matter/Thread. "
            "Критично: один якісний border router і резервне живлення хаба."
        ),
        "keywords": ["zigbee", "thread", "mesh", "border router", "bridge"],
    },
    "DOC-HOME-ASSISTANT": {
        "title": "Home Assistant як локальний мозок будинку",
        "topic": "platform",
        "year": 2026,
        "author_email": "docs@hass.example",
        "summary": (
            "Home Assistant (HA) — open-source хаб з локальним виконанням автоматизацій, "
            "інтеграціями Matter/Zigbee/Z-Wave і зростаючою підтримкою локальних LLM "
            "для голосових сцен. Сильні сторони: приватність, offline-сценарії, "
            "енергетичні дашборди. Слабкість: потребує обслуговування і backup."
        ),
        "keywords": ["home assistant", "ha", "local", "automation", "privacy"],
    },
    "DOC-HEMS": {
        "title": "HEMS: Home Energy Management Systems 2026",
        "topic": "energy",
        "year": 2026,
        "author_email": "energy@grid.example",
        "summary": (
            "Системи керування енергією дому (HEMS) об'єднують тарифи day/night, "
            "теплові насоси, EV-зарядки, PV і батареї. Тренд 2026: AI-оптимізація "
            "навантаження під динамічний тариф і peak shaving. ROI залежить від "
            "тарифу та теплового насоса; кредит на обладнання часто окупається "
            "за 5–8 років у регіонах з високою ціною kWh."
        ),
        "keywords": ["hems", "energy", "heat pump", "tariff", "battery", "pv"],
    },
    "DOC-EDGE-AI-SECURITY": {
        "title": "Edge AI на камерах і приватність",
        "topic": "security",
        "year": 2026,
        "author_email": "sec@vision.example",
        "summary": (
            "Камери з on-device detection зменшують відправку відео в хмару. "
            "Ризики: слабкі паролі NVR, відкриті RTSP, ін'єкції в voice-агентів. "
            "Best practice: VLAN для IoT, HITL на unlock/disarm, шифрування "
            "локального сховища, мінімальні cloud-permissions."
        ),
        "keywords": ["edge ai", "camera", "privacy", "vlan", "nvr", "security"],
    },
    "DOC-TRENDS-SMARTHOME-2026": {
        "title": "Smart home technology trends 2026",
        "topic": "market",
        "year": 2026,
        "author_email": "research@analyst.example",
        "summary": (
            "Ключові тренди 2026: (1) Matter як default для нових пристроїв; "
            "(2) локальні агенти / LLM у хабі замість лише хмари; "
            "(3) HEMS + динамічні тарифи; (4) security hardening IoT "
            "(OWASP IoT / agentic risks); (5) голосові сцени з підтвердженням "
            "ризикових дій (HITL); (6) інтеграція білінгу енергії в один UX."
        ),
        "keywords": ["trends", "matter", "hems", "llm", "hitl", "2026", "iot"],
    },
    "DOC-AGENTIC-HOME": {
        "title": "Agentic assistants у розумному будинку",
        "topic": "agents",
        "year": 2026,
        "author_email": "agents@home.example",
        "summary": (
            "Мультиагентні асистенти (billing / tech / research) стають UX-шаром "
            "над IoT: пояснюють рахунки, діагностують котел, готують звіти про "
            "апгрейд до Matter. Критично: allowlist tools per agent, MCP для "
            "зовнішніх інтеграцій, HITL для lock/alarm/save_report."
        ),
        "keywords": ["agents", "mas", "mcp", "hitl", "billing", "tech"],
    },
}

KNOWN_FACTS: dict[str, dict[str, Any]] = {
    "matter": {
        "verdict": "supported",
        "confidence": 0.95,
        "note": "Matter — відкритий стандарт сумісності пристроїв CSA.",
    },
    "thread": {
        "verdict": "supported",
        "confidence": 0.9,
        "note": "Thread — IPv6 mesh, часто використовується разом із Matter.",
    },
    "zigbee": {
        "verdict": "supported",
        "confidence": 0.92,
        "note": "Zigbee поширений у legacy smart home; часто лишається через bridge.",
    },
    "home assistant": {
        "verdict": "supported",
        "confidence": 0.9,
        "note": "Home Assistant — популярний локальний open-source хаб автоматизацій.",
    },
    "hems": {
        "verdict": "supported",
        "confidence": 0.88,
        "note": "HEMS оптимізує споживання під тарифи, PV, батареї та теплові насоси.",
    },
    "hitl": {
        "verdict": "supported",
        "confidence": 0.93,
        "note": "Human-in-the-loop рекомендується для unlock, disarm і збереження звітів.",
    },
}


class _TextExtractor(HTMLParser):
    """Простий витяг видимого тексту з HTML (без зовнішніх залежностей)."""

    def __init__(self) -> None:
        super().__init__()
        self._chunks: list[str] = []
        self._skip = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self._skip = True

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self._skip = False

    def handle_data(self, data: str) -> None:
        if not self._skip:
            text = data.strip()
            if text:
                self._chunks.append(text)

    def text(self) -> str:
        return "\n".join(self._chunks)


def _search_tavily(query: str, max_results: int) -> list[dict[str, Any]]:
    api_key = os.getenv("TAVILY_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("TAVILY_API_KEY не задано")

    with httpx.Client(timeout=30.0) as client:
        resp = client.post(
            "https://api.tavily.com/search",
            json={
                "api_key": api_key,
                "query": query,
                "max_results": max_results,
                "include_answer": False,
                "search_depth": "basic",
            },
        )
        resp.raise_for_status()
        payload = resp.json()

    out: list[dict[str, Any]] = []
    for item in payload.get("results", [])[:max_results]:
        out.append({
            "title": item.get("title") or "(без назви)",
            "snippet": (item.get("content") or "")[:400],
            "url": item.get("url"),
            "source": "tavily",
        })
    return out


def _search_ddgs(query: str, max_results: int) -> list[dict[str, Any]]:
    try:
        from ddgs import DDGS
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "Пакет ddgs не встановлено. pip install ddgs"
        ) from exc

    raw = list(DDGS().text(query, max_results=max_results))
    out: list[dict[str, Any]] = []
    for item in raw:
        out.append({
            "title": item.get("title") or "(без назви)",
            "snippet": (item.get("body") or "")[:400],
            "url": item.get("href") or item.get("url"),
            "source": "duckduckgo",
        })
    return out


def search_web_payload(query: str, max_results: int = 5) -> list[dict[str, Any]]:
    """Реальний веб-пошук по технологіях / новинах smart home.

    Пріоритет провайдерів:
      1) Tavily — якщо є TAVILY_API_KEY
      2) DuckDuckGo через пакет ddgs (без ключа)
    """
    q = query.strip()
    if not q:
        return [{"error": "Порожній пошуковий запит."}]

    max_results = max(1, min(int(max_results), 10))
    errors: list[str] = []

    if os.getenv("TAVILY_API_KEY", "").strip():
        try:
            hits = _search_tavily(q, max_results)
            if hits:
                return hits
            errors.append("Tavily повернув порожній список")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"Tavily: {exc}")

    try:
        hits = _search_ddgs(q, max_results)
        if hits:
            return hits
        errors.append("DuckDuckGo повернув порожній список")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"DuckDuckGo: {exc}")

    return [{
        "error": "Веб-пошук не вдався",
        "query": q,
        "details": errors,
        "hint": "Перевірте мережу або задайте TAVILY_API_KEY у .env",
    }]


def fetch_url_payload(url: str) -> dict[str, Any]:
    """Завантажити й витягти текст сторінки за URL (після search_web)."""
    raw = (url or "").strip()
    if not raw:
        return {"error": "URL обов'язковий."}

    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"}:
        return {"error": "Дозволені лише http/https URL."}
    host = (parsed.hostname or "").lower()
    if host in _BLOCKED_HOSTS or host.endswith(".local"):
        return {"error": f"Заборонений хост: {host}"}

    try:
        with httpx.Client(
            timeout=_FETCH_TIMEOUT,
            follow_redirects=True,
            headers={"User-Agent": "hw3-mas-smarthome-research/1.0"},
        ) as client:
            resp = client.get(raw)
            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "")
            body = resp.text
    except Exception as exc:  # noqa: BLE001
        return {"error": f"Не вдалося завантажити URL: {exc}", "url": raw}

    if "html" in content_type or body.lstrip().startswith("<"):
        extractor = _TextExtractor()
        try:
            extractor.feed(body)
            text = extractor.text()
        except Exception:  # noqa: BLE001
            text = re.sub(r"<[^>]+>", " ", body)
    else:
        text = body

    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    truncated = len(text) > _MAX_FETCH_CHARS
    if truncated:
        text = text[:_MAX_FETCH_CHARS] + "\n…[truncated]"

    return {
        "url": raw,
        "content_type": content_type,
        "chars": len(text),
        "truncated": truncated,
        "text": text,
    }


def read_document_payload(doc_id: str) -> dict[str, Any]:
    """Читає curated локальний документ (офлайн-шар). PII email не повертається."""
    doc = DOCUMENTS.get(doc_id)
    if not doc:
        known = ", ".join(sorted(DOCUMENTS))
        return {
            "error": f"Документ {doc_id} не знайдено.",
            "hint": f"Відомі id: {known}. Для веб-сторінок використайте fetch_url.",
        }
    safe = {k: v for k, v in doc.items() if k != "author_email"}
    return {"doc_id": doc_id, **safe}


def check_facts_payload(statement: str, use_web: bool = True) -> dict[str, Any]:
    """Перевірка фактів: спочатку локальна KB, за потреби — короткий веб-пошук."""
    text = statement.lower().strip()
    if not text or len(text) < 5:
        return {"error": "Твердження має містити щонайменше 5 символів."}

    matches: list[dict[str, Any]] = []
    for key, fact in KNOWN_FACTS.items():
        if key in text:
            matches.append({"keyword": key, **fact})

    if matches:
        best = max(matches, key=lambda m: m["confidence"])
        return {
            "statement": statement.strip(),
            "verdict": best["verdict"],
            "confidence": best["confidence"],
            "matches": matches,
            "note": best["note"],
            "source": "local_kb",
        }

    if not use_web:
        return {
            "statement": statement.strip(),
            "verdict": "insufficient_evidence",
            "confidence": 0.3,
            "matches": [],
            "note": "Локальна KB не підтверджує. Увімкніть use_web або зробіть search_web.",
            "source": "local_kb",
        }

    web_hits = search_web_payload(statement.strip(), max_results=3)
    if web_hits and "error" not in web_hits[0]:
        return {
            "statement": statement.strip(),
            "verdict": "needs_human_review",
            "confidence": 0.55,
            "matches": [],
            "note": "Локально не знайдено; нижче — релевантні веб-результати для перевірки.",
            "source": "web",
            "web_results": web_hits,
        }

    return {
        "statement": statement.strip(),
        "verdict": "insufficient_evidence",
        "confidence": 0.25,
        "matches": [],
        "note": "Ні локальна KB, ні веб-пошук не дали надійного підтвердження.",
        "source": "web",
        "web_results": web_hits,
    }


def save_report_payload(
    title: str,
    content: str,
    reports_dir: Path | None = None,
) -> dict[str, Any]:
    """Зберігає аналітичний звіт. Ризикова операція → HITL у MAS."""
    if not title or not title.strip():
        return {"error": "Заголовок звіту обов'язковий."}
    if not content or len(content.strip()) < 100:
        return {
            "error": (
                "Текст звіту занадто короткий "
                f"({len(content.strip()) if content else 0} символів). Мінімум 100."
            )
        }

    out_dir = reports_dir or REPORTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^\w\-]+", "_", title.strip(), flags=re.UNICODE)[:80]
    if not safe_name:
        safe_name = "report"
    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"{safe_name}_{stamp}.md"
    path = out_dir / filename

    body = (
        f"# {title.strip()}\n\n"
        f"_Saved: {datetime.now(tz=timezone.utc).isoformat()}_\n\n"
        f"{content.strip()}\n"
    )
    path.write_text(body, encoding="utf-8")

    return {
        "saved": True,
        "title": title.strip(),
        "chars": len(content.strip()),
        "path": str(path),
        "filename": filename,
    }
