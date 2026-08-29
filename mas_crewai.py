"""CrewAI реалізація Smart Home OS (порівняння з LangGraph)."""
from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

DEMO_QUERY = (
    "Мешканець питає: рахунок за 2026-08, чому котел SE-23, "
    "і коротко що таке Matter для апгрейду дому."
)


def make_crew_llm():
    from crewai import LLM

    if os.getenv("MISTRAL_API_KEY"):
        return LLM(
            model=f"openai/{os.getenv('MISTRAL_MODEL', 'mistral-small-latest')}",
            base_url="https://api.mistral.ai/v1",
            api_key=os.environ["MISTRAL_API_KEY"],
            temperature=0.2,
        )
    raise RuntimeError("Потрібен MISTRAL_API_KEY для CrewAI демо")


def build_crew():
    from crewai import Agent, Crew, Process, Task
    from crewai.tools import tool

    from mcp_server import (
        get_device_status_payload,
        get_energy_bill_payload,
        list_security_alerts_payload,
    )
    from research_kb import read_document_payload, search_web_payload

    @tool("get_energy_bill")
    def energy_bill(period: str) -> str:
        """Рахунок за електроенергію YYYY-MM."""
        return json.dumps(get_energy_bill_payload(period), ensure_ascii=False)

    @tool("get_device_status")
    def device_status(device_id: str) -> str:
        """Статус пристрою smart home."""
        return json.dumps(get_device_status_payload(device_id), ensure_ascii=False)

    @tool("list_security_alerts")
    def alerts(only_unacked: bool = True) -> str:
        """Алерти безпеки."""
        return json.dumps(list_security_alerts_payload(only_unacked), ensure_ascii=False)

    @tool("search_web")
    def search_web(query: str) -> str:
        """Реальний веб-пошук по smart home tech."""
        return json.dumps(search_web_payload(query, max_results=3), ensure_ascii=False)

    @tool("read_document")
    def read_doc(doc_id: str) -> str:
        """Curated KB документ."""
        return json.dumps(read_document_payload(doc_id), ensure_ascii=False)

    llm = make_crew_llm()

    manager = Agent(
        role="Smart Home Supervisor",
        goal="Делегувати billing/tech/research без прямого виклику ризикових tools",
        backstory="Координатор Smart Home OS",
        allow_delegation=True,
        llm=llm,
        verbose=True,
    )
    billing = Agent(
        role="Billing Specialist",
        goal="Рахунки та фінанси домогосподарства",
        backstory="Фінансовий агент будинку",
        tools=[energy_bill],
        allow_delegation=False,
        llm=llm,
        verbose=True,
    )
    tech = Agent(
        role="Tech Specialist",
        goal="Діагностика пристроїв і алертів",
        backstory="Інженер IoT",
        tools=[device_status, alerts],
        allow_delegation=False,
        llm=llm,
        verbose=True,
    )
    research = Agent(
        role="Research Specialist",
        goal="Короткий огляд технологій smart home",
        backstory="Аналітик IoT-ринку",
        tools=[search_web, read_doc],
        allow_delegation=False,
        llm=llm,
        verbose=True,
    )

    task = Task(
        description=(
            f"Оброби запит мешканця і збери відповіді спеціалістів.\n{DEMO_QUERY}\n"
            "1) Billing: get_energy_bill 2026-08\n"
            "2) Tech: boiler status + alerts\n"
            "3) Research: Matter (DOC-MATTER або search_web)\n"
            "Підсумуй українською."
        ),
        expected_output="Структурований підсумок billing/tech/research українською",
        agent=manager,
    )

    return Crew(
        agents=[billing, tech, research],
        tasks=[task],
        process=Process.hierarchical,
        manager_agent=manager,
        verbose=True,
    )


def main() -> None:
    try:
        import crewai  # noqa: F401
    except ImportError:
        print("CrewAI не встановлено: pip install crewai")
        print("Порівняльна таблиця все одно в COMPARISON.md")
        return
    crew = build_crew()
    result = crew.kickoff()
    print(result)


if __name__ == "__main__":
    main()
