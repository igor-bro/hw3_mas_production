"""Structured recommendations зі звіту → backlog → follow-up billing/tech."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from config import DATA

BACKLOG_PATH = DATA / "improvement_backlog.json"


def backlog_path_for_tenant(tenant_id: str | None) -> Path:
    if tenant_id:
        from tenant_onboarding import tenant_backlog_path

        return tenant_backlog_path(tenant_id)
    return BACKLOG_PATH

ImprovementArea = Literal["billing", "tech", "energy", "protocol", "security"]
ImprovementPriority = Literal["high", "medium", "low"]
RouteTarget = Literal["billing", "tech"]


class ImprovementItem(BaseModel):
    """Один пункт покращення зі звіту Smart Home Tech Report."""

    id: int = Field(ge=1, le=5, description="Номер рекомендації 1–5 для follow-up")
    area: ImprovementArea = Field(
        description="billing/energy=фінанси; tech/protocol=пристрої; security=безпека"
    )
    action: str = Field(min_length=10, description="Конкретна дія для мешканця")
    priority: ImprovementPriority = "medium"
    est_cost_uah: float | None = Field(default=None, description="Орієнтовна вартість UAH")


class ImprovementPlan(BaseModel):
    items: list[ImprovementItem] = Field(min_length=1, max_length=5)
    source_report: str = ""
    report_title: str = "Smart Home Tech Report"


_FOLLOW_UP_RE = re.compile(
    r"(?:рекомендац|пункт|п\.?\s*|#)\s*(\d+)|"
    r"реалізуй\s*(?:рекомендацію\s*)?(?:#?\s*)?(\d+)|"
    r"з\s*(?:останнього\s*)?звіту.*?(?:#|№|пункт)\s*(\d+)",
    re.IGNORECASE,
)


def parse_follow_up_index(text: str) -> int | None:
    """Повертає 1-based номер рекомендації або None."""
    for m in _FOLLOW_UP_RE.finditer(text):
        for g in m.groups():
            if g:
                idx = int(g)
                if 1 <= idx <= 5:
                    return idx
    return None


def is_follow_up_query(text: str) -> bool:
    t = text.casefold()
    if parse_follow_up_index(text) is not None:
        return True
    return any(
        k in t
        for k in (
            "рекомендац",
            "з останнього звіту",
            "звіту smart home",
            "пункт зі звіту",
            "реалізуй з звіту",
            "backlog",
        )
    )


def area_to_route(area: str) -> RouteTarget:
    """Мапить area на billing або tech."""
    a = area.casefold()
    if a in {"billing", "energy"}:
        return "billing"
    if a in {"tech", "protocol", "security"}:
        return "tech"
    return "tech"


def heuristic_extract(report: str, report_path: str = "", title: str = "") -> ImprovementPlan:
    """Офлайн-витяг рекомендацій за ключовими словами звіту."""
    t = report.casefold()
    items: list[ImprovementItem] = []
    n = 0

    def add(area: ImprovementArea, action: str, priority: ImprovementPriority, cost: float | None):
        nonlocal n
        n += 1
        items.append(
            ImprovementItem(id=n, area=area, action=action, priority=priority, est_cost_uah=cost)
        )

    if any(k in t for k in ("matter", "thread", "zigbee", "протокол", "міграц")):
        add(
            "protocol",
            "Скласти поетапний план міграції Zigbee→Matter: border router, bridge для legacy, "
            "нові покупки лише Matter/Thread.",
            "high",
            12000.0,
        )
    if any(k in t for k in ("hems", "енерг", "тариф", "теплов", "насос", "kwh")):
        add(
            "energy",
            "Оцінити ROI HEMS/теплового насоса: порівняти get_energy_bill day/night з кредитом "
            "на обладнання та депозитом на апгрейд.",
            "high",
            85000.0,
        )
    if any(k in t for k in ("депозит", "кредит", "фінанс", "бюджет")):
        add(
            "billing",
            "Підібрати депозит «на ремонт/апгрейд» або кредит на модернізацію через search_knowledge + offers.",
            "medium",
            25000.0,
        )
    if any(k in t for k in ("камер", "vlan", "безпек", "hitl", "замок", "alarm")):
        add(
            "security",
            "Посилити IoT-безпеку: VLAN для камер, HITL на unlock/disarm, перевірка алертів.",
            "high",
            None,
        )
    if any(k in t for k in ("home assistant", "хаб", "локальн", "автоматиз")):
        add(
            "tech",
            "Перевірити статус хаба/котла та відкрити сервісний тікет на налаштування локального контролера.",
            "medium",
            5000.0,
        )

    if not items:
        add(
            "tech",
            "Провести аудит поточних IoT-пристроїв і пріоритизувати апгрейд за звітом.",
            "medium",
            None,
        )

    return ImprovementPlan(
        items=items[:5],
        source_report=report_path,
        report_title=title or "Smart Home Tech Report",
    )


def extract_improvements(
    report: str,
    report_path: str = "",
    title: str = "Smart Home Tech Report",
) -> ImprovementPlan:
    """LLM structured output або heuristic fallback."""
    from provider import make_llm

    try:
        llm = make_llm().with_structured_output(ImprovementPlan)
        plan = llm.invoke(
            "З затвердженого звіту про технології розумного будинку витягни 3–5 "
            "конкретних рекомендацій для мешканця.\n"
            "area: billing|tech|energy|protocol|security\n"
            "Matter/HEMS/кредит → energy або billing; міграція Zigbee → protocol/tech.\n"
            f"Заголовок: {title}\n\nЗвіт:\n{report[:10000]}"
        )
        if isinstance(plan, ImprovementPlan) and plan.items:
            # Нормалізуємо id 1..n
            normed = []
            for i, it in enumerate(plan.items[:5], start=1):
                normed.append(it.model_copy(update={"id": i}))
            return ImprovementPlan(
                items=normed,
                source_report=report_path or plan.source_report,
                report_title=title,
            )
    except Exception:
        pass
    return heuristic_extract(report, report_path, title)


def save_backlog(plan: ImprovementPlan, path: Path | None = None) -> Path:
    p = path or BACKLOG_PATH
    payload = plan.model_dump()
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def load_backlog(path: Path | None = None) -> ImprovementPlan | None:
    p = path or BACKLOG_PATH
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return ImprovementPlan.model_validate(data)
    except Exception:
        return None


def get_item(plan: ImprovementPlan | None, index: int) -> ImprovementItem | None:
    if not plan or index < 1:
        return None
    for it in plan.items:
        if it.id == index:
            return it
    if index <= len(plan.items):
        return plan.items[index - 1]
    return None


def index_report_to_rag(
    report_id: str,
    title: str,
    content: str,
    items: list[ImprovementItem],
    tenant_id: str = "",
) -> dict[str, list[str]]:
    """Індексує звіт у billing та home Chroma (за area пунктів)."""
    from knowledge import index_dynamic_doc as index_billing
    from knowledge_home import index_dynamic_doc as index_home

    prefix = f"{tenant_id}-" if tenant_id else ""

    areas = {it.area for it in items}
    summary_lines = [f"- [{it.id}] ({it.area}) {it.action}" for it in items]
    enriched = (
        f"{content[:8000]}\n\n## Structured recommendations\n"
        + "\n".join(summary_lines)
    )
    indexed: dict[str, list[str]] = {"billing": [], "home": []}

    billing_topics = areas & {"billing", "energy"}
    home_topics = areas & {"tech", "protocol", "security"}

    if billing_topics:
        doc_id = f"{prefix}report-{report_id}-billing"
        index_billing(
            doc_id,
            enriched,
            topic="report_recommendations",
            source="approved_report",
            title=title,
        )
        indexed["billing"].append(doc_id)

    if home_topics or not billing_topics:
        doc_id = f"{prefix}report-{report_id}-home"
        index_home(
            doc_id,
            enriched,
            topic="report_recommendations",
            source="approved_report",
            title=title,
        )
        indexed["home"].append(doc_id)

    return indexed
