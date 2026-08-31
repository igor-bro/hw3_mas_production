"""Async-тести MCP tools (payload + @mcp.tool handlers)."""

from __future__ import annotations

import asyncio
import json

import pytest

from mcp_server import (
    check_facts,
    faq_home,
    fetch_url,
    get_device_status,
    get_device_status_payload,
    get_energy_bill,
    get_energy_bill_payload,
    list_security_alerts,
    list_security_alerts_payload,
    policy_security,
    read_document,
    search_service_tickets,
    search_service_tickets_payload,
    search_web,
    set_device_state,
)
from research_kb import check_facts_payload, read_document_payload, search_web_payload


@pytest.mark.asyncio
async def test_get_device_status_payload_async():
    data = await asyncio.to_thread(get_device_status_payload, "boiler")
    assert data["device_id"] == "boiler"
    assert "error_code" in data


@pytest.mark.asyncio
async def test_get_energy_bill_payload_async():
    data = await asyncio.to_thread(get_energy_bill_payload, "2026-08")
    assert data["period"] == "2026-08"
    assert "amount_uah" in data or "kwh" in data


@pytest.mark.asyncio
async def test_list_security_alerts_payload_async():
    data = await asyncio.to_thread(list_security_alerts_payload, True)
    assert isinstance(data, list)


@pytest.mark.asyncio
async def test_search_service_tickets_payload_async():
    data = await asyncio.to_thread(search_service_tickets_payload, "котел")
    assert isinstance(data, list)


@pytest.mark.asyncio
async def test_read_document_payload_async():
    doc = await asyncio.to_thread(read_document_payload, "DOC-MATTER")
    assert doc["doc_id"] == "DOC-MATTER"
    assert doc.get("title") or doc.get("body") or doc.get("summary")


@pytest.mark.asyncio
async def test_search_web_payload_async():
    hits = await asyncio.to_thread(search_web_payload, "Matter smart home", max_results=2)
    assert isinstance(hits, list)


@pytest.mark.asyncio
async def test_mcp_tool_get_device_status_wrapper():
    raw = await asyncio.to_thread(get_device_status, "lock_front")
    parsed = json.loads(raw)
    assert parsed["device_id"] == "lock_front"


@pytest.mark.asyncio
async def test_mcp_tool_get_energy_bill_wrapper():
    raw = await asyncio.to_thread(get_energy_bill, "2026-08")
    parsed = json.loads(raw)
    assert parsed["period"] == "2026-08"


@pytest.mark.asyncio
async def test_mcp_tool_list_security_alerts_wrapper():
    raw = await asyncio.to_thread(list_security_alerts, True)
    parsed = json.loads(raw)
    assert isinstance(parsed, list)


@pytest.mark.asyncio
async def test_mcp_tool_search_service_tickets_wrapper():
    raw = await asyncio.to_thread(search_service_tickets, "SE-23")
    parsed = json.loads(raw)
    assert isinstance(parsed, list)


@pytest.mark.asyncio
async def test_mcp_tool_read_document_wrapper():
    raw = await asyncio.to_thread(read_document, "DOC-HEMS")
    parsed = json.loads(raw)
    assert parsed["doc_id"] == "DOC-HEMS"


@pytest.mark.asyncio
async def test_mcp_resources_faq_and_policy():
    faq = await asyncio.to_thread(faq_home)
    policy = await asyncio.to_thread(policy_security)
    assert "SE-23" in faq or "котл" in faq.casefold()
    assert "HITL" in policy


@pytest.mark.asyncio
async def test_mcp_check_facts_wrapper():
    raw = await asyncio.to_thread(check_facts, "Matter Thread HEMS", False)
    parsed = json.loads(raw)
    assert isinstance(parsed, dict)
