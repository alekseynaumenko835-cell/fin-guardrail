"""End-to-end FinGuardrail + MCP demo using a simulated payment tool.

Run with: python examples/mcp_simulated_payment.py
Requires: pip install "fin-guardrail[mcp]"
No real provider is contacted and no money is moved.
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path


def build_server():
    from decimal import Decimal

    from mcp.server import MCPServer

    from finguardrail import (
        AgentSecurityPolicy,
        FinGuardrail,
        get_current_idempotency_key,
    )
    from finguardrail.integrations.mcp import protect_mcp_tool

    server = MCPServer("FinGuardrail simulated payment demo", log_level="ERROR")
    guard = FinGuardrail(
        AgentSecurityPolicy(
            max_single_tx_usd=Decimal("100"),
            max_daily_spend_usd=Decimal("150"),
            max_tx_per_minute=3,
            approved_recipients=("approved_vendor",),
        )
    )

    @protect_mcp_tool(
        guard,
        server,
        name="send_simulated_payment",
        description="Simulate a payment to an allowlisted recipient. No money moves.",
    )
    def send_simulated_payment(recipient: str, amount: float) -> str:
        # This file append represents the simulated provider side effect.
        # Never print to stdout: it is used by the MCP stdio transport.
        marker = os.environ.get("FINGUARDRAIL_MCP_DEMO_MARKER")
        if marker:
            with Path(marker).open("a", encoding="utf-8") as stream:
                stream.write("called\\n")
        request_key = get_current_idempotency_key()
        return (
            f"SIMULATED payment accepted: {amount:.2f} USD to {recipient}; "
            f"idempotency key: {request_key}"
        )

    return server


async def run_client():
    from mcp import Client, StdioServerParameters

    script = str(Path(__file__).resolve())
    project_root = str(Path(__file__).resolve().parents[1])
    child_env = os.environ.copy()
    existing_pythonpath = child_env.get("PYTHONPATH")
    child_env["PYTHONPATH"] = (
        project_root + os.pathsep + existing_pythonpath
        if existing_pythonpath
        else project_root
    )

    with tempfile.TemporaryDirectory(prefix="finguardrail-mcp-demo-") as temp_dir:
        marker = Path(temp_dir) / "simulated_provider_calls.txt"
        child_env["FINGUARDRAIL_MCP_DEMO_MARKER"] = str(marker)
        parameters = StdioServerParameters(
            command=sys.executable,
            args=[script, "--server"],
            env=child_env,
        )

        async with Client(parameters) as client:
            tools = await client.list_tools()
            payment_tool = next(
                (
                    tool for tool in tools.tools
                    if tool.name == "send_simulated_payment"
                ),
                None,
            )
            if payment_tool is None:
                raise RuntimeError("The protected MCP tool was not registered")

            required_fields = {"recipient", "amount", "idempotency_key"}
            exposed_fields = set(payment_tool.input_schema["properties"])
            if not required_fields.issubset(exposed_fields):
                raise RuntimeError("The MCP tool schema is missing required fields")

            approved = await client.call_tool(
                "send_simulated_payment",
                {
                    "recipient": "approved_vendor",
                    "amount": 25,
                    "idempotency_key": "demo-invoice-001",
                },
            )
            blocked = await client.call_tool(
                "send_simulated_payment",
                {"recipient": "unlisted_vendor", "amount": 10},
            )
            duplicate = await client.call_tool(
                "send_simulated_payment",
                {
                    "recipient": "approved_vendor",
                    "amount": 25,
                    "idempotency_key": "demo-invoice-001",
                },
            )

        provider_calls = (
            marker.read_text(encoding="utf-8").splitlines()
            if marker.exists()
            else []
        )

    print("FinGuardrail + MCP — simulated calls only")
    print("Protected tool schema:", "PASS")
    print("Allowed request:", "PASS" if not approved.is_error else "FAIL")
    print(
        "Unapproved recipient rejected:",
        "PASS" if blocked.is_error else "FAIL",
    )
    print(
        "Duplicate idempotency key rejected:",
        "PASS" if duplicate.is_error else "FAIL",
    )
    print(
        "Simulated provider called only once:",
        "PASS" if provider_calls == ["called"] else "FAIL",
    )

    if (
        approved.is_error
        or not blocked.is_error
        or not duplicate.is_error
        or provider_calls != ["called"]
    ):
        raise RuntimeError("The MCP policy demonstration did not pass")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--server":
        build_server().run()
        return
    asyncio.run(run_client())


if __name__ == "__main__":
    main()
