from decimal import Decimal

import pytest

from finguardrail import AgentSecurityPolicy, FinGuardrail


def make_guard():
    return FinGuardrail(
        AgentSecurityPolicy(
            max_single_tx_usd=Decimal("100"),
            max_daily_spend_usd=Decimal("150"),
            max_tx_per_minute=100,
            approved_recipients=["vendor"],
        )
    )


def test_protect_rejects_generator_callable_object():
    guard = make_guard()

    class GeneratorPayment:
        def __call__(self, recipient, amount):
            yield recipient, amount

    with pytest.raises(TypeError, match="Generator functions"):
        guard.protect(GeneratorPayment())


def test_protect_rejects_async_generator_callable_object():
    guard = make_guard()

    class AsyncGeneratorPayment:
        async def __call__(self, recipient, amount):
            yield recipient, amount

    with pytest.raises(TypeError, match="Generator functions"):
        guard.protect(AsyncGeneratorPayment())
