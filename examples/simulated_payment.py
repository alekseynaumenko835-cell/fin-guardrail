"""Run a local FinGuardrail demo without connecting to a payment provider.

Usage:
    python examples/simulated_payment.py
"""

from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from finguardrail import (
    AgentSecurityPolicy,
    FinGuardrail,
    SecurityViolation,
    SQLiteStore,
    get_current_idempotency_key,
)


def main():
    print(
        "FinGuardrail local demo — simulated payments only; "
        "no real provider or money."
    )
    provider_calls = []

    def simulated_provider_payment(recipient, amount):
        provider_key = get_current_idempotency_key()
        provider_calls.append((recipient, amount, provider_key))
        return {
            "status": "accepted",
            "recipient": recipient,
            "amount_usd": str(amount),
        }

    policy = AgentSecurityPolicy(
        max_single_tx_usd=Decimal("75.00"),
        max_daily_spend_usd=Decimal("50.00"),
        max_tx_per_minute=5,
        approved_recipients=("approved_vendor",),
    )

    # Use a temporary file-backed database so the demo is repeatable.
    with TemporaryDirectory(prefix="fin-guardrail-demo-") as directory:
        store = SQLiteStore(Path(directory) / "demo.sqlite3")
        guard = FinGuardrail(policy, store=store, namespace="demo-agent")
        send_payment = guard.protect(simulated_provider_payment)

        print("1) Approved payment")
        result = send_payment(
            "approved_vendor",
            Decimal("25.00"),
            idempotency_key="invoice-demo-001",
        )
        print("   provider result:", result)
        print(
            "   provider idempotency key:",
            provider_calls[-1][2],
        )

        scenarios = [
            (
                "Unapproved recipient",
                ("unlisted_vendor", Decimal("10.00")),
                {},
            ),
            (
                "Duplicate idempotency key",
                ("approved_vendor", Decimal("25.00")),
                {"idempotency_key": "invoice-demo-001"},
            ),
            (
                "Daily budget exceeded",
                ("approved_vendor", Decimal("30.00")),
                {"idempotency_key": "invoice-demo-002"},
            ),
            (
                "Single transaction limit exceeded",
                ("approved_vendor", Decimal("100.00")),
                {"idempotency_key": "invoice-demo-003"},
            ),
        ]

        for scenario_number, (label, args, kwargs) in enumerate(scenarios, start=1):
            print("\n2.{} {}".format(scenario_number, label))
            try:
                send_payment(*args, **kwargs)
                print("   unexpected: operation was allowed")
            except SecurityViolation as exc:
                print("   blocked:", exc)

        print("\nProvider calls actually made:", len(provider_calls))
        print("Daily spend:", guard.daily_spent)
        print("Reservation states:")
        for reservation in guard.list_reservations():
            print(
                "  #{id}: {status}, amount={amount}".format(**reservation)
            )

        print("Recent audit events:")
        for event in guard.list_events(limit=20):
            print(
                "  {event_type}: {outcome} ({reason_code})".format(**event)
            )


if __name__ == "__main__":
    main()
