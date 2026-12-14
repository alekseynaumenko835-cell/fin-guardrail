# 🛡️ fin-guardrail

Zero-trust security and deterministic math guardrails for financial AI-agent tools.

FinGuard is a Python guard layer placed immediately before a tool that can move money. It applies deterministic recipient, amount, budget, velocity, idempotency, and arithmetic checks independently of an LLM's instructions.

## What's new in 0.2.0

- Rejects zero, negative, NaN, and infinite transaction amounts.
- Validates and freezes policy configuration.
- Reserves daily budget and velocity slots atomically before tool execution.
- Resets the in-memory daily budget at the UTC calendar-day boundary.
- Supports optional per-call idempotency keys.
- Supports both synchronous and asynchronous decorated functions.
- Adds automated tests for security boundaries and concurrency.

## Install

```bash
pip install --upgrade fin-guardrail
```

## Quickstart

```python
from decimal import Decimal
from finguard import AgentSecurityPolicy, FinGuard, SecurityViolation

policy = AgentSecurityPolicy(
    max_single_tx_usd=Decimal("1000.00"),
    max_daily_spend_usd=Decimal("5000.00"),
    max_tx_per_minute=3,
    approved_recipients=["aws_billing", "stripe_payout"],
)

guard = FinGuard(policy)

@guard.protect
def send_payment(recipient: str, amount: Decimal):
    # Call your payment provider here.
    return {"recipient": recipient, "amount": str(amount)}

result = send_payment(
    "aws_billing",
    Decimal("250.00"),
    idempotency_key="invoice-2026-001",
)
```

A repeated idempotency key is rejected. The reserved keyword `idempotency_key` is consumed by FinGuard and is not passed to the wrapped function.

## Math audit

```python
guard.verify_math(
    expected_result=Decimal("1000") * Decimal("0.20"),
    llm_claimed_amount=Decimal("200.00"),
)
```

The tolerance defaults to `Decimal("0.01")`. Non-finite values and negative tolerances are rejected.

## Important operational limits

FinGuard 0.2.0 keeps budget, rate-limit, and idempotency state in process memory. State is not shared between workers and is lost when the process restarts. The daily budget rolls over at UTC midnight while the process is running.

For production or multi-process payment systems, use a durable shared store, database-level atomic reservations, and the payment provider's own idempotency facility. FinGuard is an additional guard layer, not a replacement for provider-side controls, authorization, reconciliation, or human approval.

Budget is reserved before the wrapped function is called. If that function raises or times out, the reservation is intentionally retained because the external payment outcome may be unknown. Reconcile the operation before taking corrective action.

## Development

```bash
python -m pip install -e ".[test]"
python -m pytest
```

## Roadmap

- [x] Deterministic Decimal math audit.
- [x] Recipient allowlisting and spend limits.
- [x] Atomic in-process budget and velocity reservations.
- [x] Idempotency-key checks and async decorator support.
- [ ] Durable shared state and distributed atomic reservations.
- [ ] Native tool-calling integrations.
- [ ] Human-in-the-loop approval hooks.

## License

MIT
