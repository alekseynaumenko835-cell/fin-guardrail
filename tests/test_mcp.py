import asyncio
import inspect
from decimal import Decimal

import pytest

from finguardrail import (
    AgentSecurityPolicy,
    FinGuardrail,
    SecurityViolation,
    get_current_idempotency_key,
)
from finguardrail.integrations.mcp import protect_mcp_tool


def make_server(name):
    try:
        from mcp.server import MCPServer
    except ImportError:
        pytest.skip("MCP SDK is optional")
    return MCPServer(name)


def make_guard():
    return FinGuardrail(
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
    server = make_server("FinGuardrail test server")

    @protect_mcp_tool(guard, server, name="send_payment")
    def send_payment(recipient: str, amount: int) -> str:
        calls.append((recipient, amount, get_current_idempotency_key()))
        return "submitted"

    assert "idempotency_key" in inspect.signature(send_payment).parameters

    result = asyncio.run(server.call_tool("send_payment", {
        "recipient": "approved_vendor",
        "amount": 25,
        "idempotency_key": "invoice-001",
    }))

    assert calls == [("approved_vendor", 25, "invoice-001")]
    assert result is not None
    with pytest.raises(SecurityViolation, match="Duplicate idempotency_key"):
        send_payment(
            recipient="approved_vendor",
            amount=25,
            idempotency_key="invoice-001",
        )
    assert calls == [("approved_vendor", 25, "invoice-001")]


def test_mcp_dispatch_blocks_unapproved_recipient_before_side_effect():
    calls = []
    guard = make_guard()
    server = make_server("FinGuardrail test server")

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
    server = make_server("FinGuardrail async test server")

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
    server = make_server("FinGuardrail validation server")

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
    server = make_server("FinGuardrail validation server")
    with pytest.raises(TypeError, match="FinGuardrail"):
        protect_mcp_tool(object(), server)

    with pytest.raises(TypeError, match="MCPServer"):
        protect_mcp_tool(make_guard(), object())


def test_stdio_client_round_trip_enforces_policy_and_idempotency(tmp_path):
    """Exercise the real MCP stdio transport, not only server.call_tool()."""
    import sys
    from pathlib import Path

    try:
        from mcp import Client, StdioServerParameters
    except ImportError:
        pytest.skip("MCP SDK v2 is optional")

    project_root = Path(__file__).resolve().parents[1]
    marker = tmp_path / "provider_calls.txt"
    server_script = tmp_path / "stdio_server.py"
    server_script.write_text(
        f'''
from pathlib import Path
from decimal import Decimal
from mcp.server import MCPServer
from finguardrail import AgentSecurityPolicy, FinGuardrail
from finguardrail.integrations.mcp import protect_mcp_tool

server = MCPServer("FinGuardrail stdio integration test", log_level="ERROR")
guard = FinGuardrail(AgentSecurityPolicy(
    max_single_tx_usd=Decimal("100"),
    max_daily_spend_usd=Decimal("150"),
    max_tx_per_minute=5,
    approved_recipients=("approved_vendor",),
))

@protect_mcp_tool(guard, server, name="send_payment")
def send_payment(recipient: str, amount: int) -> str:
    with Path({str(marker)!r}).open("a", encoding="utf-8") as stream:
        stream.write("called\\n")
    return "submitted"

if __name__ == "__main__":
    server.run()
''',
        encoding="utf-8",
    )
    parameters = StdioServerParameters(
        command=sys.executable,
        args=[str(server_script)],
        env={"PYTHONPATH": str(project_root)},
    )

    async def exercise_client():
        async with Client(parameters) as client:
            tools = await client.list_tools()
            payment_tool = next(
                tool for tool in tools.tools if tool.name == "send_payment"
            )
            assert "idempotency_key" in payment_tool.input_schema["properties"]

            approved = await client.call_tool(
                "send_payment",
                {
                    "recipient": "approved_vendor",
                    "amount": 25,
                    "idempotency_key": "stdio-invoice-001",
                },
            )
            assert not approved.is_error

            duplicate = await client.call_tool(
                "send_payment",
                {
                    "recipient": "approved_vendor",
                    "amount": 25,
                    "idempotency_key": "stdio-invoice-001",
                },
            )
            assert duplicate.is_error

            blocked = await client.call_tool(
                "send_payment",
                {"recipient": "unlisted_vendor", "amount": 10},
            )
            assert blocked.is_error

    asyncio.run(exercise_client())
    assert marker.read_text(encoding="utf-8").splitlines() == ["called"]


def test_streamable_http_client_round_trip_and_server_disconnect(tmp_path):
    """Exercise MCP over HTTP and verify a dead server fails closed."""
    import socket
    import subprocess
    import sys
    from pathlib import Path

    try:
        from mcp import Client
    except ImportError:
        pytest.skip("MCP SDK v2 is optional")

    project_root = Path(__file__).resolve().parents[1]
    marker = tmp_path / "http_provider_calls.txt"
    server_script = tmp_path / "http_server.py"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    server_script.write_text(
        f'''
import asyncio
from pathlib import Path
from decimal import Decimal
from mcp.server import MCPServer
from finguardrail import AgentSecurityPolicy, FinGuardrail
from finguardrail.integrations.mcp import protect_mcp_tool

server = MCPServer("FinGuardrail HTTP integration test", log_level="ERROR")
guard = FinGuardrail(AgentSecurityPolicy(
    max_single_tx_usd=Decimal("100"),
    max_daily_spend_usd=Decimal("150"),
    max_tx_per_minute=5,
    approved_recipients=("approved_vendor",),
))

@protect_mcp_tool(guard, server, name="send_payment")
def send_payment(recipient: str, amount: int) -> str:
    with Path({str(marker)!r}).open("a", encoding="utf-8") as stream:
        stream.write("called\\n")
    return "submitted"

@protect_mcp_tool(guard, server, name="slow_payment")
async def slow_payment(recipient: str, amount: int) -> str:
    with Path({str(marker)!r}).open("a", encoding="utf-8") as stream:
        stream.write("slow-started\\n")
    await asyncio.sleep(2)
    with Path({str(marker)!r}).open("a", encoding="utf-8") as stream:
        stream.write("slow-finished\\n")
    return "submitted"

if __name__ == "__main__":
    server.run(
        transport="streamable-http",
        host="127.0.0.1",
        port={port},
        json_response=True,
    )
''',
        encoding="utf-8",
    )
    process = subprocess.Popen(
        [sys.executable, str(server_script)],
        cwd=str(project_root),
        env={**__import__("os").environ, "PYTHONPATH": str(project_root)},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}/mcp"

    async def exercise_http():
        try:
            deadline = asyncio.get_running_loop().time() + 15
            while asyncio.get_running_loop().time() < deadline:
                if process.poll() is not None:
                    raise RuntimeError("MCP HTTP server exited during startup")
                try:
                    with socket.create_connection(
                        ("127.0.0.1", port), timeout=0.2
                    ):
                        break
                except OSError:
                    await asyncio.sleep(0.1)
            else:
                raise AssertionError("MCP HTTP server did not become ready")

            async with Client(url) as client:
                tools = await client.list_tools()
                payment_tool = next(
                    tool for tool in tools.tools
                    if tool.name == "send_payment"
                )
                assert "idempotency_key" in payment_tool.input_schema["properties"]

                approved = await client.call_tool(
                    "send_payment",
                    {
                        "recipient": "approved_vendor",
                        "amount": 25,
                        "idempotency_key": "http-invoice-001",
                    },
                )
                assert not approved.is_error

                duplicate = await client.call_tool(
                    "send_payment",
                    {
                        "recipient": "approved_vendor",
                        "amount": 25,
                        "idempotency_key": "http-invoice-001",
                    },
                )
                assert duplicate.is_error

                blocked = await client.call_tool(
                    "send_payment",
                    {"recipient": "unlisted_vendor", "amount": 10},
                )
                assert blocked.is_error

            async with Client(url) as interrupted_client:
                with pytest.raises(TimeoutError):
                    await asyncio.wait_for(
                        interrupted_client.call_tool(
                            "slow_payment",
                            {
                                "recipient": "approved_vendor",
                                "amount": 5,
                                "idempotency_key": "http-interrupted-001",
                            },
                        ),
                        timeout=0.25,
                    )

            assert process.poll() is None
            assert "slow-started" in marker.read_text(encoding="utf-8")

            async with Client(url) as retry_client:
                retry = await retry_client.call_tool(
                    "slow_payment",
                    {
                        "recipient": "approved_vendor",
                        "amount": 5,
                        "idempotency_key": "http-interrupted-001",
                    },
                )
                assert retry.is_error

            process.terminate()
            process.wait(timeout=5)

            with pytest.raises(Exception):
                async with Client(url) as disconnected_client:
                    await asyncio.wait_for(
                        disconnected_client.list_tools(), timeout=5
                    )
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)

    asyncio.run(exercise_http())
    assert marker.read_text(encoding="utf-8").splitlines() == [
        "called", "slow-started", "slow-finished"
    ]
