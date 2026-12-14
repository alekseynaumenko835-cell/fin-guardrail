from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import asyncio

import pytest
from pydantic import ValidationError

from finguard import AgentSecurityPolicy, FinGuard, MathAuditError, SecurityViolation


def make_guard(**overrides):
    values = dict(
        max_single_tx_usd=Decimal("100"),
        max_daily_spend_usd=Decimal("150"),
        max_tx_per_minute=100,
        approved_recipients=["vendor"],
    )
    values.update(overrides)
    return FinGuard(AgentSecurityPolicy(**values))


def test_valid_payment_and_budget_reservation():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        return recipient, amount

    assert pay("vendor", Decimal("25")) == ("vendor", Decimal("25"))
    assert guard.daily_spent == Decimal("25")


@pytest.mark.parametrize("amount", ["0", "-1", "NaN", "Infinity", "-Infinity"])
def test_rejects_non_positive_or_non_finite_amounts(amount):
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        return True

    with pytest.raises(SecurityViolation):
        pay("vendor", Decimal(amount))


def test_rejects_unapproved_recipient():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        return True

    with pytest.raises(SecurityViolation):
        pay("attacker", Decimal("1"))


def test_daily_budget_is_reserved_before_execution():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        return True

    pay("vendor", Decimal("100"))
    with pytest.raises(SecurityViolation, match="Daily"):
        pay("vendor", Decimal("51"))


def test_duplicate_idempotency_key_is_rejected():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        return True

    pay("vendor", Decimal("10"), idempotency_key="invoice-123")
    with pytest.raises(SecurityViolation, match="Duplicate"):
        pay("vendor", Decimal("10"), idempotency_key="invoice-123")


def test_concurrent_calls_cannot_exceed_daily_budget():
    guard = make_guard(max_daily_spend_usd=Decimal("100"), max_tx_per_minute=100)

    @guard.protect
    def pay(recipient, amount):
        return True

    def attempt(_):
        try:
            pay("vendor", Decimal("10"))
            return True
        except SecurityViolation:
            return False

    with ThreadPoolExecutor(max_workers=20) as pool:
        outcomes = list(pool.map(attempt, range(20)))
    assert sum(outcomes) == 10
    assert guard.daily_spent == Decimal("100")


def test_math_audit_rejects_divergence_and_bad_tolerance():
    guard = make_guard()
    with pytest.raises(MathAuditError):
        guard.verify_math(Decimal("20"), Decimal("21"))
    with pytest.raises(SecurityViolation):
        guard.verify_math(Decimal("20"), Decimal("20"), Decimal("-1"))


def test_policy_rejects_invalid_limits():
    with pytest.raises(ValidationError):
        AgentSecurityPolicy(
            max_single_tx_usd=Decimal("-1"),
            approved_recipients=["vendor"],
        )


def test_async_function_is_supported():
    guard = make_guard()

    @guard.protect
    async def pay(recipient, amount):
        return amount

    result = asyncio.run(pay("vendor", Decimal("12")))
    assert result == Decimal("12")
    assert guard.daily_spent == Decimal("12")



def test_protect_supports_keyword_arguments():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount, memo="default"):
        return recipient, amount, memo

    assert pay(recipient="vendor", amount="12.50", memo="invoice") == (
        "vendor", Decimal("12.50"), "invoice"
    )


def test_protect_supports_keyword_only_parameters():
    guard = make_guard()

    @guard.protect
    def pay(*, recipient, amount, memo="default"):
        return recipient, amount, memo

    assert pay(recipient="vendor", amount="12.50", memo="invoice") == (
        "vendor", Decimal("12.50"), "invoice"
    )


def test_protect_supports_mixed_positional_and_keyword_only_parameters():
    guard = make_guard()

    @guard.protect
    def pay(reference, *, recipient, amount):
        return reference, recipient, amount

    assert pay("ref-1", recipient="vendor", amount="12.50") == (
        "ref-1", "vendor", Decimal("12.50")
    )


def test_protect_rejects_functions_without_required_policy_parameters():
    guard = make_guard()

    with pytest.raises(TypeError, match="recipient.*amount"):
        guard.protect(lambda value: value)


def test_async_protect_supports_keyword_only_parameters():
    guard = make_guard()

    @guard.protect
    async def pay(*, recipient, amount, memo="default"):
        return recipient, amount, memo

    result = asyncio.run(
        pay(recipient="vendor", amount="12.50", memo="async invoice")
    )
    assert result == ("vendor", Decimal("12.50"), "async invoice")
    assert guard.daily_spent == Decimal("12.50")
