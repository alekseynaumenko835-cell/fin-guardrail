import asyncio
import inspect
from decimal import Decimal

import pytest

from finguard import AgentSecurityPolicy, FinGuard, SecurityViolation
from finguard.integrations.mcp import protect_mcp_tool


def make_server(name):
    try:
        from mcp.server import MCPServer
    except ImportError:
        pytest.skip("MCP SDK is optional")
    return MCPServer(name)


def make_guard():
    return FinGuard(
        AgentSecurityPolicy(
            max_single_tx_usd=Decimal("100"),
            max_daily_spend_usd=Decimal("150"),
            max_tx_per_minute=5,
            approved_recipients=("approved_vendor",),
        )
    )


def test_registered_mcp_dispatch_is_guarded_and_exposes_idempotency_key():
    calls = []
    guard = make_guard()
    server = make_server("FinGuard test server")

    @protect_mcp_tool(guard, server, name="send_payment")
    def send_payment(recipient: str, amount: int) -> str:
        calls.append((recipient, amount))
        return "submitted"

    assert "idempotency_key" in inspect.signature(send_payment).parameters

    result = asyncio.run(server.call_tool("send_payment", {
        "recipient": "approved_vendor",
        "amount": 25,
        "idempotency_key": "invoice-001",
    }))

    assert calls == [("approved_vendor", 25)]
    assert result is not None
    with pytest.raises(SecurityViolation, match="Duplicate idempotency_key"):
        send_payment(
            recipient="approved_vendor",
            amount=25,
            idempotency_key="invoice-001",
        )
    assert calls == [("approved_vendor", 25)]


def test_mcp_dispatch_blocks_unapproved_recipient_before_side_effect():
    calls = []
    guard = make_guard()
    server = make_server("FinGuard test server")

    @protect_mcp_tool(guard, server, name="send_payment")
    def send_payment(recipient: str, amount: int) -> str:
        calls.append((recipient, amount))
        return "submitted"

    with pytest.raises(Exception):
        asyncio.run(server.call_tool("send_payment", {
            "recipient": "unlisted_vendor",
            "amount": 10,
        }))

    assert calls == []
    events = guard.list_events(reason_code="recipient_not_allowed")
    assert len(events) == 1
    assert events[0]["outcome"] == "blocked"


def test_async_mcp_tool_is_guarded_at_server_dispatch():
    calls = []
    guard = make_guard()
    server = make_server("FinGuard async test server")

    @protect_mcp_tool(guard, server, name="send_payment")
    async def send_payment(recipient: str, amount: int) -> str:
        calls.append((recipient, amount))
        return "submitted asynchronously"

    result = asyncio.run(server.call_tool("send_payment", {
        "recipient": "approved_vendor",
        "amount": 15,
    }))

    assert result is not None
    assert calls == [("approved_vendor", 15)]


def test_adapter_rejects_missing_guard_fields_and_reserved_key():
    guard = make_guard()
    server = make_server("FinGuard validation server")

    with pytest.raises(TypeError, match="recipient and amount"):
        @protect_mcp_tool(guard, server)
        def lookup(query: str) -> str:
            return query

    with pytest.raises(ValueError, match="reserved field"):
        @protect_mcp_tool(guard, server)
        def send_payment(
            recipient: str, amount: int, idempotency_key: str
        ) -> str:
            return "submitted"


def test_adapter_rejects_wrong_server_and_guard():
    server = make_server("FinGuard validation server")
    with pytest.raises(TypeError, match="FinGuard"):
        protect_mcp_tool(object(), server)

    with pytest.raises(TypeError, match="MCPServer"):
        protect_mcp_tool(make_guard(), object())
