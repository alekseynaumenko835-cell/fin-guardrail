"""End-to-end FinGuardrail + MCP demo using a simulated payment tool.

Run with: python examples/mcp_simulated_payment.py
Requires: pip install "fin-guardrail[mcp]"
No real provider is contacted and no money is moved.
"""

import asyncio
import os
import sys
from pathlib import Path


def build_server():
    from decimal import Decimal

    from mcp.server import MCPServer

    from finguardrail import AgentSecurityPolicy, FinGuardrail
    from finguardrail import get_current_idempotency_key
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
        # This is the simulated provider boundary. Never print to stdout here:
        # stdout is used by the MCP stdio transport.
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

    parameters = StdioServerParameters(
        command=sys.executable,
        args=[script, "--server"],
        env=child_env,
    )

    async with Client(parameters) as client:
        tools = await client.list_tools()
        names = {tool.name for tool in tools.tools}
        if "send_simulated_payment" not in names:
            raise RuntimeError("The protected MCP tool was not registered")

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

        print("FinGuardrail + MCP — simulated calls only")
        print("Allowed request:", "PASS" if not approved.is_error else "FAIL")
        print(
            "Unapproved recipient rejected:",
            "PASS" if blocked.is_error else "FAIL",
        )
        print(
            "Duplicate idempotency key rejected:",
            "PASS" if duplicate.is_error else "FAIL",
        )

        if approved.is_error or not blocked.is_error or not duplicate.is_error:
            raise RuntimeError("The MCP policy demonstration did not pass")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--server":
        build_server().run()
        return
    asyncio.run(run_client())


if __name__ == "__main__":
    main()
