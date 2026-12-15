"""Create a SQLite ledger using the published FinGuard 0.4.0 package.

This script is run with an isolated PYTHONPATH pointing at fin-guardrail==0.4.0.
"""
import sys
from decimal import Decimal
from pathlib import Path

from finguard import AgentSecurityPolicy, FinGuard, SQLiteStore

database = Path(sys.argv[1])
policy = AgentSecurityPolicy(
    max_single_tx_usd=Decimal("100"),
    max_daily_spend_usd=Decimal("100"),
    max_tx_per_minute=100,
    approved_recipients=("vendor",),
)
guard = FinGuard(policy, store=SQLiteStore(database), namespace="default")


@guard.protect
def simulated_payment(recipient, amount):
    return {"recipient": recipient, "amount": str(amount)}


result = simulated_payment(
    "vendor",
    Decimal("12.50"),
    idempotency_key="invoice-created-by-040",
)
assert result["amount"] == "12.50"
assert guard.daily_spent == Decimal("12.50")
assert guard.list_reservations()[0]["status"] == "committed"
assert guard.list_events()
print("Created a real 0.4.0 SQLite ledger:", database)
