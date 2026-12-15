import asyncio
from decimal import Decimal

import pytest

from finguardrail import AgentSecurityPolicy, FinGuardrail
from finguardrail.integrations.mcp import protect_mcp_tool


def make_server():
    try:
        from mcp.server import MCPServer
    except ImportError:
        pytest.skip("MCP SDK is optional")
    return MCPServer("FinGuardrail callable-object test")


def make_guard():
    return FinGuardrail(
        AgentSecurityPolicy(
            max_single_tx_usd=Decimal("100"),
            max_daily_spend_usd=Decimal("150"),
            max_tx_per_minute=5,
            approved_recipients=("approved_vendor",),
        )
    )


def test_async_callable_object_is_supported_by_mcp_adapter():
    calls = []

    class AsyncPayment:
        async def __call__(self, recipient: str, amount: int) -> str:
            calls.append((recipient, amount))
            return "submitted"

    server = make_server()
    protect_mcp_tool(
        make_guard(), server, name="send_payment"
    )(AsyncPayment())

    result = asyncio.run(server.call_tool("send_payment", {
        "recipient": "approved_vendor",
        "amount": 25,
    }))

    assert result is not None
    assert calls == [("approved_vendor", 25)]


@pytest.mark.parametrize("async_generator", [False, True])
def test_mcp_adapter_rejects_generator_callable_objects(async_generator):
    server = make_server()

    if async_generator:
        class GeneratorPayment:
            async def __call__(self, recipient: str, amount: int):
                yield recipient, amount
    else:
        class GeneratorPayment:
            def __call__(self, recipient: str, amount: int):
                yield recipient, amount

    with pytest.raises(TypeError, match="generator functions"):
        protect_mcp_tool(
            make_guard(), server, name="send_payment"
        )(GeneratorPayment())
