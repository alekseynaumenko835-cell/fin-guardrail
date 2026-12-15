import asyncio
from decimal import Decimal

import pytest
from langchain_core.tools import StructuredTool

from finguardrail import (
    AgentSecurityPolicy,
    FinGuardrail,
    SecurityViolation,
    get_current_idempotency_key,
)
from finguardrail.integrations.langchain import (
    protect_langchain_tool,
    protect_langchain_tools,
)


def make_guard():
    return FinGuardrail(
        AgentSecurityPolicy(
            max_single_tx_usd=Decimal("100"),
            max_daily_spend_usd=Decimal("150"),
            max_tx_per_minute=5,
            approved_recipients=("approved_vendor",),
        )
    )


def test_sync_structured_tool_is_guarded_and_accepts_idempotency_key():
    calls = []

    def pay(recipient: str, amount: Decimal) -> str:
        calls.append((recipient, amount, get_current_idempotency_key()))
        return "payment submitted"

    original = StructuredTool.from_function(
        func=pay,
        name="send_payment",
        description="Submit a payment.",
    )
    original = original.model_copy(update={
        "tags": ["billing"],
        "metadata": {"team": "payments"},
        "handle_tool_error": True,
        "handle_validation_error": True,
    })
    original_schema = original.args_schema
    protected = protect_langchain_tool(make_guard(), original)

    assert protected.invoke({
        "recipient": "approved_vendor",
        "amount": "25.00",
        "idempotency_key": "invoice-001",
    }) == "payment submitted"
    assert calls == [("approved_vendor", Decimal("25.00"), "invoice-001")]
    assert "idempotency_key" in protected.args_schema.model_fields
    assert "idempotency_key" not in original.args_schema.model_fields
    assert protected.args_schema is not original_schema
    assert protected.tags == ["billing"]
    assert protected.metadata == {"team": "payments"}
    assert protected.handle_tool_error is True
    assert protected.handle_validation_error is True
    assert original.func is pay

    with pytest.raises(SecurityViolation, match="Duplicate idempotency_key"):
        protected.invoke({
            "recipient": "approved_vendor",
            "amount": "25.00",
            "idempotency_key": "invoice-001",
        })
    assert len(calls) == 1


def test_sync_structured_tool_blocks_unapproved_recipient_before_call():
    calls = []

    def pay(recipient: str, amount: Decimal) -> str:
        calls.append(recipient)
        return "payment submitted"

    original = StructuredTool.from_function(
        func=pay,
        name="send_payment",
        description="Submit a payment.",
    )
    protected = protect_langchain_tool(make_guard(), original)

    with pytest.raises(SecurityViolation, match="unauthorized recipient"):
        protected.invoke({"recipient": "unlisted_vendor", "amount": "10"})
    assert calls == []


def test_original_tool_remains_unprotected_and_must_not_be_exposed():
    calls = []

    def pay(recipient: str, amount: Decimal) -> str:
        calls.append((recipient, amount))
        return "payment submitted"

    original = StructuredTool.from_function(
        func=pay,
        name="send_payment",
        description="Submit a payment.",
    )
    protected = protect_langchain_tool(make_guard(), original)

    # The adapter intentionally returns a protected copy; it cannot revoke
    # references to the original tool or its underlying function.
    with pytest.raises(SecurityViolation, match="unauthorized recipient"):
        protected.invoke({"recipient": "unlisted_vendor", "amount": "10"})
    assert calls == []

    # This demonstrates the boundary: exposing the original to an agent
    # would let it bypass the policy. Applications must expose only 'protected'.
    assert original.invoke({
        "recipient": "unlisted_vendor",
        "amount": "10",
    }) == "payment submitted"
    assert calls == [("unlisted_vendor", Decimal("10"))]


def test_async_structured_tool_is_guarded():
    calls = []

    async def pay(recipient: str, amount: Decimal) -> str:
        calls.append((recipient, amount))
        return "async payment submitted"

    original = StructuredTool.from_function(
        coroutine=pay,
        name="send_payment_async",
        description="Submit a payment asynchronously.",
    )
    protected = protect_langchain_tool(make_guard(), original)

    result = asyncio.run(protected.ainvoke({
        "recipient": "approved_vendor",
        "amount": "12.50",
        "idempotency_key": "async-invoice-001",
    }))

    assert result == "async payment submitted"
    assert calls == [("approved_vendor", Decimal("12.50"))]


def test_batch_adapter_returns_protected_copies_for_agent_tool_list():
    calls = []

    def pay(recipient: str, amount: Decimal) -> str:
        calls.append(recipient)
        return "submitted"

    def lookup(recipient: str, amount: Decimal) -> str:
        return "looked up"

    original_payment = StructuredTool.from_function(
        func=pay, name="send_payment", description="Submit a payment."
    )
    original_lookup = StructuredTool.from_function(
        func=lookup, name="lookup_payment", description="Look up a payment."
    )

    protected_tools = protect_langchain_tools(
        make_guard(), [original_payment, original_lookup]
    )

    assert len(protected_tools) == 2
    assert protected_tools[0] is not original_payment
    assert protected_tools[1] is not original_lookup
    with pytest.raises(SecurityViolation, match="unauthorized recipient"):
        protected_tools[0].invoke({
            "recipient": "unlisted_vendor",
            "amount": "10",
        })
    assert calls == []


def test_batch_adapter_rejects_duplicate_tool_names():
    def pay(recipient: str, amount: Decimal) -> str:
        return "submitted"

    first = StructuredTool.from_function(
        func=pay, name="send_payment", description="First tool."
    )
    second = StructuredTool.from_function(
        func=pay, name="send_payment", description="Second tool."
    )

    with pytest.raises(ValueError, match="unique"):
        protect_langchain_tools(make_guard(), [first, second])


def test_adapter_rejects_non_structured_tool():
    with pytest.raises(TypeError, match="StructuredTool"):
        protect_langchain_tool(make_guard(), object())


def test_adapter_rejects_schema_without_required_guard_fields():
    def lookup(query: str) -> str:
        return query

    original = StructuredTool.from_function(
        func=lookup,
        name="lookup",
        description="Look up a record.",
    )

    with pytest.raises(TypeError, match="recipient and amount"):
        protect_langchain_tool(make_guard(), original)


def test_adapter_rejects_reserved_idempotency_key_schema():
    from pydantic import BaseModel

    class PaymentArgs(BaseModel):
        recipient: str
        amount: Decimal
        idempotency_key: str

    def pay(recipient: str, amount: Decimal, idempotency_key: str) -> str:
        return "payment submitted"

    original = StructuredTool.from_function(
        func=pay,
        name="send_payment",
        description="Submit a payment.",
        args_schema=PaymentArgs,
    )

    with pytest.raises(ValueError, match="reserved field"):
        protect_langchain_tool(make_guard(), original)


def test_adapter_rejects_invalid_guard_and_non_model_schema():
    def pay(recipient: str, amount: Decimal) -> str:
        return "submitted"

    tool = StructuredTool.from_function(
        func=pay, name="send_payment", description="Submit a payment."
    )
    with pytest.raises(TypeError, match="guard must be a FinGuardrail"):
        protect_langchain_tool(object(), tool)

    invalid_schema_tool = tool.model_copy(update={"args_schema": dict})
    with pytest.raises(TypeError, match="Pydantic BaseModel"):
        protect_langchain_tool(make_guard(), invalid_schema_tool)


def test_adapter_rejects_tool_without_callable_implementation():
    def pay(recipient: str, amount: Decimal) -> str:
        return "submitted"

    tool = StructuredTool.from_function(
        func=pay, name="send_payment", description="Submit a payment."
    )
    tool_without_callable = tool.model_copy(
        update={"func": None, "coroutine": None}
    )

    with pytest.raises(TypeError, match="must define a synchronous func"):
        protect_langchain_tool(make_guard(), tool_without_callable)


def test_batch_adapter_validates_guard_even_for_empty_tool_list():
    with pytest.raises(TypeError, match="guard must be a FinGuardrail"):
        protect_langchain_tools(object(), [])


def test_batch_adapter_rejects_invalid_iterables_and_empty_names():
    def pay(recipient: str, amount: Decimal) -> str:
        return "submitted"

    tool = StructuredTool.from_function(
        func=pay, name="send_payment", description="Submit a payment."
    )

    with pytest.raises(TypeError, match="iterable"):
        protect_langchain_tools(make_guard(), 42)

    class BrokenIterable:
        def __iter__(self):
            raise TypeError("cannot create iterator")

    with pytest.raises(TypeError, match="iterable"):
        protect_langchain_tools(make_guard(), BrokenIterable())

    unnamed_tool = tool.model_copy(update={"name": ""})
    with pytest.raises(TypeError, match="non-empty name"):
        protect_langchain_tools(make_guard(), [unnamed_tool])


def test_adapter_reports_missing_optional_langchain_dependency(monkeypatch):
    import builtins

    original_import = builtins.__import__

    def import_without_langchain(name, *args, **kwargs):
        if name == "langchain_core.tools":
            raise ImportError("simulated missing optional dependency")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_without_langchain)

    with pytest.raises(ImportError, match="fin-guardrail\\[langchain\\]"):
        protect_langchain_tool(make_guard(), object())
