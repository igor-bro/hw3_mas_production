"""Інтеграція MCP → LangChain tools (MultiServerMCPClient).

Демо: підняти mcp_server як stdio і викликати безпечні tools.
Ризикові (set_device_state, save_report) у демо-фільтрі вимкнені.

Запуск:
    python langchain_mcp_agent.py
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

SAFE_FILTER = {
    "get_device_status",
    "get_energy_bill",
    "list_security_alerts",
    "search_service_tickets",
    "search_web",
    "fetch_url",
    "read_document",
    "check_facts",
}


async def demo() -> None:
    try:
        from langchain_mcp_adapters.client import MultiServerMCPClient
    except ImportError:
        print(
            "Потрібно: pip install langchain-mcp-adapters\n"
            "Fallback: викликаємо payload-функції без stdio."
        )
        from mcp_server import get_device_status_payload, get_energy_bill_payload

        print(json.dumps(get_device_status_payload("boiler"), ensure_ascii=False, indent=2))
        print(json.dumps(get_energy_bill_payload("2026-08"), ensure_ascii=False, indent=2))
        return

    server_script = str(ROOT / "mcp_server.py")
    client = MultiServerMCPClient(
        {
            "smart_home": {
                "command": sys.executable,
                "args": [server_script],
                "transport": "stdio",
            }
        }
    )
    tools = await client.get_tools()
    filtered = [t for t in tools if t.name in SAFE_FILTER]
    print(f"MCP tools total={len(tools)}, safe_filter={len(filtered)}")
    print("Names:", sorted(t.name for t in filtered))

    by_name = {t.name: t for t in filtered}
    if "get_device_status" in by_name:
        out = await by_name["get_device_status"].ainvoke({"device_id": "boiler"})
        print("boiler:", out)


if __name__ == "__main__":
    asyncio.run(demo())
