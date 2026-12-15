"""Verify that FinGuardrail 0.5.0 preserves a ledger created by 0.4.0."""
import sys
from decimal import Decimal
from pathlib import Path

from finguardrail import (
    AgentSecurityPolicy,
    FinGuardrail,
    SecurityViolation,
    SQLiteStore,
)

database = Path(sys.argv[1])
policy = AgentSecurityPolicy(
    max_single_tx_usd=Decimal("100"),
    max_daily_spend_usd=Decimal("100"),
    max_tx_per_minute=100,
    approved_recipients=("vendor",),
)
guard = FinGuardrail(policy, store=SQLiteStore(database), namespace="default")

assert guard.daily_spent == Decimal("12.50")
reservations = guard.list_reservations()
assert len(reservations) == 1
assert reservations[0]["amount"] == Decimal("12.50")
assert reservations[0]["status"] == "committed"
assert reservations[0]["idempotency_key"] == "invoice-created-by-040"
assert guard.list_events(), "0.4.0 audit history must remain readable"


@guard.protect
def simulated_payment(recipient, amount):
    return amount


try:
    simulated_payment(
        "vendor",
        Decimal("1.00"),
        idempotency_key="invoice-created-by-040",
    )
except SecurityViolation as exc:
    assert "Duplicate" in str(exc)
else:
    raise AssertionError("0.4.0 idempotency key was reusable after upgrade")

assert simulated_payment("vendor", Decimal("2.00")) == Decimal("2.00")
assert guard.daily_spent == Decimal("14.50")
print("0.4.0 -> 0.5.0 SQLite upgrade compatibility verified")
