import asyncio
import inspect
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from pydantic import ValidationError

from finguardrail import (
    AgentSecurityPolicy,
    FinGuardrail,
    MathAuditError,
    SecurityViolation,
    SQLiteStore,
    get_current_idempotency_key,
)


def test_public_exports_match_the_050_api_contract():
    import finguardrail

    assert finguardrail.__all__ == [
        "SecurityViolation",
        "MathAuditError",
        "AgentSecurityPolicy",
        "FinGuardrail",
        "SQLiteStore",
        "get_current_idempotency_key",
    ]
    assert all(hasattr(finguardrail, name) for name in finguardrail.__all__)


def make_guard(**overrides):
    values = dict(
        max_single_tx_usd=Decimal("100"),
        max_daily_spend_usd=Decimal("150"),
        max_tx_per_minute=100,
        approved_recipients=["vendor"],
    )
    values.update(overrides)
    return FinGuardrail(AgentSecurityPolicy(**values))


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


@pytest.mark.parametrize(
    "field,value",
    [
        ("max_single_tx_usd", True),
        ("max_daily_spend_usd", False),
        ("max_tx_per_minute", True),
    ],
)
def test_policy_rejects_boolean_limits(field, value):
    with pytest.raises(ValidationError, match="boolean values"):
        make_guard(**{field: value})


@pytest.mark.parametrize("value", [3.5, "3"])
def test_policy_rejects_non_integer_rate_limits(value):
    with pytest.raises(ValidationError, match="must be an integer"):
        make_guard(max_tx_per_minute=value)


def test_async_function_is_supported():
    guard = make_guard()

    @guard.protect
    async def pay(recipient, amount):
        return amount

    result = asyncio.run(pay("vendor", Decimal("12")))
    assert result == Decimal("12")
    assert guard.daily_spent == Decimal("12")


def test_async_callable_object_is_supported():
    guard = make_guard()

    class AsyncPayment:
        async def __call__(self, recipient, amount):
            return amount

    pay = guard.protect(AsyncPayment())

    result = asyncio.run(pay("vendor", Decimal("12")))
    assert result == Decimal("12")
    assert guard.daily_spent == Decimal("12")
    assert guard.list_reservations()[0]["status"] == "committed"



def test_protected_signature_exposes_keyword_only_idempotency_key():
    guard = make_guard()

    def pay(recipient, amount, *, memo="default", **provider_options):
        return recipient, amount, memo

    protected = guard.protect(pay)
    signature = inspect.signature(protected)
    key = signature.parameters["idempotency_key"]

    assert key.kind is inspect.Parameter.KEYWORD_ONLY
    assert key.default is None
    assert list(signature.parameters).index("idempotency_key") < list(
        signature.parameters
    ).index("provider_options")
    assert "idempotency_key" not in inspect.signature(pay).parameters
    assert protected(
        "vendor", "2.50", idempotency_key="signature-key"
    ) == ("vendor", Decimal("2.50"), "default")


def test_async_protected_signature_exposes_keyword_only_idempotency_key():
    guard = make_guard()

    async def pay(recipient, amount):
        return recipient, amount

    protected = guard.protect(pay)
    signature = inspect.signature(protected)

    assert signature.parameters["idempotency_key"].kind is (
        inspect.Parameter.KEYWORD_ONLY
    )
    assert signature.parameters["idempotency_key"].default is None
    assert asyncio.run(
        protected("vendor", "3.50", idempotency_key="async-signature-key")
    ) == ("vendor", Decimal("3.50"))


def test_protect_supports_keyword_arguments():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount, memo="default"):
        return recipient, amount, memo

    assert pay(recipient="vendor", amount="12.50", memo="invoice") == (
        "vendor", Decimal("12.50"), "invoice"
    )


def test_protect_applies_default_policy_arguments_before_execution():
    guard = make_guard()

    @guard.protect
    def pay(recipient="vendor", amount="12.50"):
        return recipient, amount

    assert pay() == ("vendor", Decimal("12.50"))
    assert guard.daily_spent == Decimal("12.50")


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


def test_protect_rejects_generator_functions():
    guard = make_guard()

    def pay(recipient, amount):
        yield recipient, amount

    async def async_pay(recipient, amount):
        yield recipient, amount

    with pytest.raises(TypeError, match="Generator functions"):
        guard.protect(pay)
    with pytest.raises(TypeError, match="Generator functions"):
        guard.protect(async_pay)


def test_protect_marks_lazy_results_uncertain_instead_of_committing():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        return (value for value in (amount,))

    with pytest.raises(TypeError, match="return eagerly"):
        pay("vendor", Decimal("10"))

    assert guard.list_reservations()[0]["status"] == "uncertain"
    assert guard.daily_spent == Decimal("10")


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



def test_successful_call_marks_reservation_committed():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        return "ok"

    assert pay("vendor", Decimal("10"), idempotency_key="success-1") == "ok"
    records = guard.list_reservations()
    assert records[0]["status"] == "committed"
    assert records[0]["amount"] == Decimal("10")


@pytest.mark.parametrize(
    "failure_timing,expected_status",
    [("before_commit", "pending"), ("after_commit", "committed")],
)
def test_provider_success_with_commit_storage_error_keeps_retry_blocked(
    tmp_path, monkeypatch, failure_timing, expected_status
):
    store = SQLiteStore(tmp_path / ("commit-error-%s.sqlite3" % failure_timing))
    policy = AgentSecurityPolicy(
        max_single_tx_usd=Decimal("100"),
        max_daily_spend_usd=Decimal("150"),
        max_tx_per_minute=100,
        approved_recipients=("vendor",),
    )
    guard = FinGuardrail(policy, store=store, namespace="commit-error")
    provider_calls = []

    @guard.protect
    def pay(recipient, amount):
        provider_calls.append("provider-accepted")
        return "provider-success"

    original_set_status = store.set_status

    def fail_commit(namespace, reservation_id, status):
        if status == "committed":
            if failure_timing == "after_commit":
                original_set_status(namespace, reservation_id, status)
            raise OSError("simulated local commit storage error")
        return original_set_status(namespace, reservation_id, status)

    monkeypatch.setattr(store, "set_status", fail_commit)

    with pytest.raises(SecurityViolation, match="could not be marked committed"):
        pay("vendor", Decimal("10"), idempotency_key="commit-error-key")

    record = guard.list_reservations()[0]
    assert record["status"] == expected_status
    assert provider_calls == ["provider-accepted"]
    assert guard.daily_spent == Decimal("10")

    # Whether the local commit failed before or after its durable write, the
    # original key must prevent a second provider call until reconciliation.
    with pytest.raises(SecurityViolation) as duplicate:
        pay("vendor", Decimal("10"), idempotency_key="commit-error-key")
    assert duplicate.value.code == "duplicate_idempotency_key"
    assert provider_calls == ["provider-accepted"]

    # Stop fault injection before exercising the operator recovery path.
    monkeypatch.setattr(store, "set_status", original_set_status)

    # A provider-confirmed success can safely resolve either observed state.
    resolved = guard.reconcile(record["id"], outcome="succeeded")
    assert resolved["status"] == "committed"
    assert guard.daily_spent == Decimal("10")


def test_successful_commit_does_not_depend_on_budget_refresh(tmp_path, monkeypatch):
    store = SQLiteStore(tmp_path / "commit-refresh.sqlite3")
    policy = AgentSecurityPolicy(
        max_single_tx_usd=Decimal("100"),
        max_daily_spend_usd=Decimal("150"),
        max_tx_per_minute=100,
        approved_recipients=("vendor",),
    )
    guard = FinGuardrail(policy, store=store, namespace="commit-refresh")

    @guard.protect
    def pay(recipient, amount):
        return "provider-success"

    def fail_budget_refresh(_namespace):
        raise OSError("temporary budget read failure")

    monkeypatch.setattr(store, "daily_spent", fail_budget_refresh)

    assert pay(
        "vendor", Decimal("10"), idempotency_key="commit-refresh-key"
    ) == "provider-success"
    assert guard.list_reservations()[0]["status"] == "committed"


def test_failed_call_is_uncertain_and_keeps_budget_reserved():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        raise TimeoutError("provider response timed out")

    with pytest.raises(TimeoutError):
        pay("vendor", Decimal("40"), idempotency_key="timeout-1")

    record = guard.list_reservations()[0]
    assert record["status"] == "uncertain"
    assert guard.daily_spent == Decimal("40")


def test_reconcile_not_executed_releases_budget_and_idempotency_key():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        raise RuntimeError("known pre-provider failure")

    with pytest.raises(RuntimeError):
        pay("vendor", Decimal("40"), idempotency_key="retry-1")

    record = guard.list_reservations()[0]
    resolved = guard.reconcile(record["id"], outcome="not_executed")
    assert resolved["status"] == "released"
    assert guard.daily_spent == Decimal("0")

    @guard.protect
    def retry(recipient, amount):
        return "sent"

    assert retry("vendor", Decimal("40"), idempotency_key="retry-1") == "sent"


def test_reconcile_succeeded_keeps_budget_and_prevents_duplicate_key():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        raise TimeoutError("unknown provider outcome")

    with pytest.raises(TimeoutError):
        pay("vendor", Decimal("25"), idempotency_key="uncertain-2")

    record = guard.list_reservations()[0]
    resolved = guard.reconcile(record["id"], outcome="succeeded")
    assert resolved["status"] == "committed"
    assert guard.daily_spent == Decimal("25")

    with pytest.raises(SecurityViolation, match="Duplicate"):
        pay("vendor", Decimal("25"), idempotency_key="uncertain-2")


def test_only_pending_or_uncertain_reservations_can_be_reconciled():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        return True

    pay("vendor", Decimal("5"))
    record = guard.list_reservations()[0]
    with pytest.raises(SecurityViolation, match="reconcilable") as caught:
        guard.reconcile(record["id"], outcome="not_executed")
    assert caught.value.code == "reservation_state_conflict"


def test_async_failure_marks_reservation_uncertain():
    guard = make_guard()

    @guard.protect
    async def pay(*, recipient, amount):
        raise TimeoutError("async provider timeout")

    with pytest.raises(TimeoutError):
        asyncio.run(pay(recipient="vendor", amount=Decimal("8")))

    assert guard.list_reservations()[0]["status"] == "uncertain"


def test_in_memory_audit_failure_rolls_back_reservation(monkeypatch):
    guard = make_guard()
    original_record_event = guard._record_event

    def fail_creation_event(event_type, outcome, reason_code=None,
                            reservation_id=None):
        if event_type == "reservation.created":
            raise RuntimeError("audit storage unavailable")
        return original_record_event(
            event_type, outcome, reason_code, reservation_id
        )

    monkeypatch.setattr(guard, "_record_event", fail_creation_event)

    provider_calls = []

    @guard.protect
    def pay(recipient, amount):
        provider_calls.append(amount)
        return "ok"

    with pytest.raises(RuntimeError, match="audit storage unavailable"):
        pay("vendor", Decimal("5"), idempotency_key="retry-after-audit-failure")

    assert provider_calls == []
    assert guard.list_reservations() == []
    assert guard.daily_spent == Decimal("0")
    assert guard.tx_timestamps == []
    assert guard.list_events() == []

    monkeypatch.setattr(guard, "_record_event", original_record_event)
    assert pay("vendor", Decimal("5"),
               idempotency_key="retry-after-audit-failure") == "ok"
    assert guard.list_reservations()[0]["status"] == "committed"


def test_audit_events_record_allowed_blocked_and_status_transitions():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        return "ok"

    pay("vendor", Decimal("10"))
    with pytest.raises(SecurityViolation):
        pay("unapproved-recipient", Decimal("1"))

    events = guard.list_events()
    assert [event["event_type"] for event in events] == [
        "decision.blocked",
        "reservation.status_changed",
        "reservation.created",
    ]
    assert events[0]["outcome"] == "blocked"
    assert events[0]["reason_code"] == "recipient_not_allowed"
    assert events[1]["outcome"] == "committed"
    assert events[1]["reason_code"] == "wrapped_call_returned"
    assert events[2]["outcome"] == "allowed"
    # The journal must not contain raw recipient, amount, or idempotency values.
    assert all("recipient" not in event and "amount" not in event
               and "idempotency_key" not in event for event in events)


def test_audit_events_capture_uncertain_state_and_support_filters():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        raise TimeoutError("provider timeout")

    with pytest.raises(TimeoutError):
        pay("vendor", Decimal("8"), idempotency_key="private-key")

    events = guard.list_events(event_type="reservation.status_changed")
    assert len(events) == 1
    assert events[0]["outcome"] == "uncertain"
    assert events[0]["reason_code"] == "wrapped_call_raised"
    assert guard.list_events(outcome="allowed") == [
        guard.list_events(event_type="reservation.created")[0]
    ]


def test_audit_event_limit_is_validated():
    guard = make_guard()
    with pytest.raises(ValueError, match="limit"):
        guard.list_events(limit=0)



def test_audit_events_can_filter_by_reason_code():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        return "ok"

    pay("vendor", Decimal("10"))
    with pytest.raises(SecurityViolation):
        pay("unapproved-recipient", Decimal("1"))

    blocked = guard.list_events(reason_code="recipient_not_allowed")
    assert len(blocked) == 1
    assert blocked[0]["event_type"] == "decision.blocked"
    assert guard.list_events(reason_code="unknown_reason") == []



def test_audit_events_can_filter_by_reservation_id():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        return "ok"

    pay("vendor", Decimal("10"))
    pay("vendor", Decimal("5"))
    events = guard.list_events(event_type="reservation.status_changed")
    reservation_id = events[0]["reservation_id"]

    matching = guard.list_events(reservation_id=reservation_id)
    assert matching
    assert {event["reservation_id"] for event in matching} == {reservation_id}
    assert guard.list_events(reservation_id=99999) == []


def test_audit_event_reservation_id_filter_validates_input():
    guard = make_guard()
    with pytest.raises(ValueError, match="reservation_id"):
        guard.list_events(reservation_id=True)
    with pytest.raises(ValueError, match="reservation_id"):
        guard.list_events(reservation_id=0)


def test_audit_event_filter_preserves_positional_limit_compatibility():
    guard = make_guard()
    assert guard.list_events(None, None, 1) == []


@pytest.mark.parametrize(
    "amount,expected_code",
    [("0", "invalid_amount"), ("NaN", "invalid_amount")],
)
def test_security_violations_expose_stable_error_codes(amount, expected_code):
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        raise AssertionError("blocked operation must not execute")

    with pytest.raises(SecurityViolation) as caught:
        pay("vendor", Decimal(amount))
    assert caught.value.code == expected_code


def test_policy_rejection_codes_are_stable_and_not_message_parsed():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        return "must not run"

    with pytest.raises(SecurityViolation) as caught:
        pay("unapproved-recipient", Decimal("1"))

    assert caught.value.code == "recipient_not_allowed"
    event = guard.list_events(event_type="decision.blocked")[0]
    assert event["reason_code"] == caught.value.code


def test_duplicate_and_budget_violations_have_stable_codes():
    guard = make_guard(max_daily_spend_usd=Decimal("10"))

    @guard.protect
    def pay(recipient, amount):
        return "ok"

    pay("vendor", Decimal("10"), idempotency_key="stable-key")
    with pytest.raises(SecurityViolation) as duplicate:
        pay("vendor", Decimal("1"), idempotency_key="stable-key")
    assert duplicate.value.code == "duplicate_idempotency_key"

    with pytest.raises(SecurityViolation) as budget:
        pay("vendor", Decimal("1"))
    assert budget.value.code == "daily_budget_exceeded"


def test_math_audit_error_has_stable_code():
    guard = make_guard()
    with pytest.raises(MathAuditError) as caught:
        guard.verify_math(Decimal("10"), Decimal("11"))
    assert caught.value.code == "math_audit_failed"



def test_protect_rejects_required_reserved_idempotency_key():
    guard = make_guard()

    def pay(recipient, amount, idempotency_key):
        return "ok"

    with pytest.raises(ValueError, match="reserved field 'idempotency_key'"):
        guard.protect(pay)


def test_protect_rejects_optional_reserved_idempotency_key():
    guard = make_guard()

    def pay(recipient, amount, idempotency_key=None):
        return "ok"

    with pytest.raises(ValueError, match="reserved field 'idempotency_key'"):
        guard.protect(pay)


def test_current_idempotency_key_is_available_only_during_protected_call():
    guard = make_guard()

    @guard.protect
    def pay(recipient, amount):
        return get_current_idempotency_key()

    assert pay(
        "vendor", Decimal("1"), idempotency_key="provider-key-001"
    ) == "provider-key-001"
    assert get_current_idempotency_key() is None
    assert pay("vendor", Decimal("1")) is None
    assert get_current_idempotency_key() is None


def test_current_idempotency_key_is_context_local_for_async_calls():
    guard = make_guard()

    @guard.protect
    async def pay(recipient, amount):
        await asyncio.sleep(0)
        return get_current_idempotency_key()

    result = asyncio.run(
        pay("vendor", Decimal("1"), idempotency_key="async-provider-key")
    )
    assert result == "async-provider-key"
    assert get_current_idempotency_key() is None


def test_current_idempotency_key_is_reset_when_protected_call_raises():
    guard = make_guard()

    @guard.protect
    def fail(recipient, amount):
        assert get_current_idempotency_key() == "failing-provider-key"
        raise RuntimeError("provider failed")

    with pytest.raises(RuntimeError, match="provider failed"):
        fail("vendor", Decimal("1"), idempotency_key="failing-provider-key")
    assert get_current_idempotency_key() is None


def test_nested_protected_calls_restore_outer_idempotency_key():
    guard = make_guard()

    @guard.protect
    def inner(recipient, amount):
        return get_current_idempotency_key()

    @guard.protect
    def outer(recipient, amount):
        before = get_current_idempotency_key()
        nested = inner(
            "vendor", Decimal("1"), idempotency_key="inner-provider-key"
        )
        after = get_current_idempotency_key()
        return before, nested, after

    result = outer(
        "vendor", Decimal("1"), idempotency_key="outer-provider-key"
    )
    assert result == (
        "outer-provider-key",
        "inner-provider-key",
        "outer-provider-key",
    )
    assert get_current_idempotency_key() is None


def test_async_cancellation_marks_reservation_uncertain_and_keeps_key_blocked():
    guard = make_guard()

    async def exercise():
        started = asyncio.Event()
        calls = []

        @guard.protect
        async def pay(recipient, amount):
            calls.append("provider-started")
            assert get_current_idempotency_key() == "cancelled-provider-key"
            started.set()
            await asyncio.Event().wait()

        task = asyncio.create_task(
            pay(
                "vendor",
                Decimal("5"),
                idempotency_key="cancelled-provider-key",
            )
        )
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        assert get_current_idempotency_key() is None
        with pytest.raises(SecurityViolation) as duplicate:
            await pay(
                "vendor",
                Decimal("5"),
                idempotency_key="cancelled-provider-key",
            )
        assert duplicate.value.code == "duplicate_idempotency_key"
        assert calls == ["provider-started"]

    asyncio.run(exercise())
    record = guard.list_reservations()[0]
    assert record["status"] == "uncertain"
    assert guard.daily_spent == Decimal("5")


@pytest.mark.parametrize("persistent", [False, True])
def test_reconcile_same_terminal_outcome_is_idempotent(tmp_path, persistent):
    store = (
        SQLiteStore(tmp_path / "reconcile-idempotent.sqlite3")
        if persistent else None
    )
    guard = FinGuardrail(
        AgentSecurityPolicy(
            max_single_tx_usd=Decimal("100"),
            max_daily_spend_usd=Decimal("150"),
            max_tx_per_minute=100,
            approved_recipients=("vendor",),
        ),
        store=store,
        namespace="reconcile-idempotent",
    )

    @guard.protect
    def pay(recipient, amount):
        raise TimeoutError("provider outcome unknown")

    with pytest.raises(TimeoutError):
        pay("vendor", Decimal("12"), idempotency_key="reconcile-key")
    reservation = guard.list_reservations(status="uncertain")[0]

    first = guard.reconcile(reservation["id"], outcome="succeeded")
    events_after_first = guard.list_events()
    second = guard.reconcile(reservation["id"], outcome="succeeded")

    assert first["status"] == second["status"] == "committed"
    assert guard.daily_spent == Decimal("12")
    assert len(guard.list_events()) == len(events_after_first)

    with pytest.raises(SecurityViolation) as conflict:
        guard.reconcile(reservation["id"], outcome="not_executed")
    assert conflict.value.code == "reservation_state_conflict"
    assert guard.daily_spent == Decimal("12")


@pytest.mark.parametrize("persistent", [False, True])
def test_reconcile_release_is_idempotent_and_does_not_double_release(
    tmp_path, persistent
):
    store = (
        SQLiteStore(tmp_path / "reconcile-release.sqlite3")
        if persistent else None
    )
    guard = FinGuardrail(
        AgentSecurityPolicy(
            max_single_tx_usd=Decimal("100"),
            max_daily_spend_usd=Decimal("150"),
            max_tx_per_minute=100,
            approved_recipients=("vendor",),
        ),
        store=store,
        namespace="reconcile-release",
    )

    @guard.protect
    def pay(recipient, amount):
        raise TimeoutError("provider outcome unknown")

    with pytest.raises(TimeoutError):
        pay("vendor", Decimal("12"), idempotency_key="reconcile-release-key")
    reservation = guard.list_reservations(status="uncertain")[0]

    first = guard.reconcile(reservation["id"], outcome="not_executed")
    events_after_first = guard.list_events()
    second = guard.reconcile(reservation["id"], outcome="not_executed")

    assert first["status"] == second["status"] == "released"
    assert guard.daily_spent == Decimal("0")
    assert len(guard.list_events()) == len(events_after_first)

    # Release permits a fresh attempt with the same key.
    @guard.protect
    def retry(recipient, amount):
        return "ok"

    assert retry(
        "vendor", Decimal("12"), idempotency_key="reconcile-release-key"
    ) == "ok"
    assert guard.daily_spent == Decimal("12")



def test_sqlite_restart_preserves_uncertain_provider_outcome_and_key(tmp_path):
    database = tmp_path / "provider-restart.sqlite3"
    policy = AgentSecurityPolicy(
        max_single_tx_usd=Decimal("100"),
        max_daily_spend_usd=Decimal("150"),
        max_tx_per_minute=100,
        approved_recipients=("vendor",),
    )
    first_guard = FinGuardrail(
        policy,
        store=SQLiteStore(database),
        namespace="provider-restart",
    )
    provider_seen_keys = []

    @first_guard.protect
    def pay(recipient, amount):
        # Simulate the provider accepting the operation, followed by a lost
        # response. FinGuardrail must conservatively retain the reservation.
        provider_seen_keys.append(get_current_idempotency_key())
        raise TimeoutError("provider accepted request but response was lost")

    with pytest.raises(TimeoutError, match="response was lost"):
        pay("vendor", Decimal("20"), idempotency_key="restart-safe-key")

    assert provider_seen_keys == ["restart-safe-key"]

    # A new application/FinGuardrail instance must recover the same durable hold.
    restarted_guard = FinGuardrail(
        policy,
        store=SQLiteStore(database),
        namespace="provider-restart",
    )
    recovered = restarted_guard.list_reservations(status="uncertain")
    assert len(recovered) == 1
    assert recovered[0]["idempotency_key"] == "restart-safe-key"
    assert restarted_guard.daily_spent == Decimal("20")

    provider_calls_after_restart = []

    @restarted_guard.protect
    def retry(recipient, amount):
        provider_calls_after_restart.append(get_current_idempotency_key())
        return "unexpected"

    # FinGuardrail blocks a blind retry before it can reach the provider.
    with pytest.raises(SecurityViolation) as duplicate:
        retry("vendor", Decimal("20"), idempotency_key="restart-safe-key")
    assert duplicate.value.code == "duplicate_idempotency_key"
    assert provider_calls_after_restart == []

    # After an authoritative provider lookup confirms execution, reconciliation
    # commits the hold and the key remains permanently unavailable.
    restarted_guard.reconcile(recovered[0]["id"], outcome="succeeded")
    with pytest.raises(SecurityViolation) as still_duplicate:
        retry("vendor", Decimal("20"), idempotency_key="restart-safe-key")
    assert still_duplicate.value.code == "duplicate_idempotency_key"
    assert restarted_guard.daily_spent == Decimal("20")



def test_finguardrail_rejects_non_policy_constructor_input():
    with pytest.raises(TypeError, match="AgentSecurityPolicy"):
        FinGuardrail({"approved_recipients": ["vendor"]})


def test_provider_idempotency_key_recovery_after_verified_non_execution(tmp_path):
    """A retry is allowed only after an operator confirms no provider execution."""
    database = tmp_path / "provider-not-executed.sqlite3"
    policy = AgentSecurityPolicy(
        max_single_tx_usd=Decimal("100"),
        max_daily_spend_usd=Decimal("150"),
        max_tx_per_minute=100,
        approved_recipients=("vendor",),
    )
    provider_operations = {}
    provider_attempts = []

    def provider_charge(recipient, amount, idempotency_key):
        provider_attempts.append(idempotency_key)
        if idempotency_key in provider_operations:
            return provider_operations[idempotency_key]
        result = {
            "provider_reference": "provider-op-001",
            "recipient": recipient,
            "amount": str(amount),
        }
        provider_operations[idempotency_key] = result
        return result

    first_guard = FinGuardrail(
        policy,
        store=SQLiteStore(database),
        namespace="provider-retry",
    )

    @first_guard.protect
    def first_attempt(recipient, amount):
        # The provider has not executed this request; the client still sees
        # an unknown outcome and must not infer that from the timeout.
        raise TimeoutError("connection ended before provider execution")

    with pytest.raises(TimeoutError):
        first_attempt(
            "vendor", Decimal("20"), idempotency_key="provider-retry-key"
        )

    reservation = first_guard.list_reservations(status="uncertain")[0]
    restarted_guard = FinGuardrail(
        policy,
        store=SQLiteStore(database),
        namespace="provider-retry",
    )

    @restarted_guard.protect
    def retry(recipient, amount):
        return provider_charge(
            recipient, amount, get_current_idempotency_key()
        )

    # A blind retry is rejected before the provider can be contacted.
    with pytest.raises(SecurityViolation) as blocked:
        retry("vendor", Decimal("20"), idempotency_key="provider-retry-key")
    assert blocked.value.code == "duplicate_idempotency_key"
    assert provider_attempts == []

    # Only an authoritative provider lookup/operator check may release the hold.
    restarted_guard.reconcile(
        reservation["id"], outcome="not_executed"
    )
    result = retry(
        "vendor", Decimal("20"), idempotency_key="provider-retry-key"
    )

    assert result["provider_reference"] == "provider-op-001"
    assert provider_attempts == ["provider-retry-key"]
    assert restarted_guard.list_reservations()[0]["status"] == "committed"
    assert restarted_guard.daily_spent == Decimal("20")


def test_provider_success_lost_response_reconciles_without_second_execution(tmp_path):
    """Provider lookup by the persisted key resolves success without retrying."""
    database = tmp_path / "provider-success-lost-response.sqlite3"
    policy = AgentSecurityPolicy(
        max_single_tx_usd=Decimal("100"),
        max_daily_spend_usd=Decimal("150"),
        max_tx_per_minute=100,
        approved_recipients=("vendor",),
    )
    provider_operations = {}
    provider_execution_count = []

    def provider_charge(recipient, amount, idempotency_key):
        if idempotency_key in provider_operations:
            return provider_operations[idempotency_key]
        provider_execution_count.append(idempotency_key)
        result = {
            "provider_reference": "provider-op-success-001",
            "recipient": recipient,
            "amount": str(amount),
        }
        provider_operations[idempotency_key] = result
        # The provider committed the operation, but its response was lost.
        raise TimeoutError("provider response lost after execution")

    first_guard = FinGuardrail(
        policy,
        store=SQLiteStore(database),
        namespace="provider-success",
    )

    @first_guard.protect
    def charge(recipient, amount):
        return provider_charge(
            recipient, amount, get_current_idempotency_key()
        )

    with pytest.raises(TimeoutError, match="response lost"):
        charge("vendor", Decimal("20"), idempotency_key="provider-success-key")

    restarted_guard = FinGuardrail(
        policy,
        store=SQLiteStore(database),
        namespace="provider-success",
    )
    uncertain = restarted_guard.list_reservations(status="uncertain")
    assert len(uncertain) == 1
    assert uncertain[0]["idempotency_key"] == "provider-success-key"

    # The operator queries the provider's idempotency ledger; no second charge
    # is sent while FinGuardrail still considers the outcome uncertain.
    provider_result = provider_operations.get(uncertain[0]["idempotency_key"])
    assert provider_result["provider_reference"] == "provider-op-success-001"
    restarted_guard.reconcile(uncertain[0]["id"], outcome="succeeded")

    @restarted_guard.protect
    def accidental_retry(recipient, amount):
        return provider_charge(
            recipient, amount, get_current_idempotency_key()
        )

    with pytest.raises(SecurityViolation) as blocked:
        accidental_retry(
            "vendor", Decimal("20"), idempotency_key="provider-success-key"
        )
    assert blocked.value.code == "duplicate_idempotency_key"
    assert provider_execution_count == ["provider-success-key"]
    assert restarted_guard.daily_spent == Decimal("20")


def test_protect_rejects_non_callable_with_clear_type_error():
    guard = make_guard()
    with pytest.raises(TypeError, match="func must be callable"):
        guard.protect(None)


def test_protect_rejects_callable_without_inspectable_signature():
    guard = make_guard()

    class OpaqueCallable:
        __signature__ = "not-a-signature"

        def __call__(self, recipient, amount):
            return "must not run"

    with pytest.raises(TypeError, match="inspectable signature"):
        guard.protect(OpaqueCallable())


def test_in_memory_reservation_uses_one_timestamp_for_utc_day(monkeypatch):
    from datetime import datetime, timezone

    import finguardrail

    timestamp = datetime(
        2026, 12, 31, 23, 59, 59, 900000, tzinfo=timezone.utc
    ).timestamp()
    monkeypatch.setattr(finguardrail.time, "time", lambda: timestamp)
    guard = FinGuardrail(AgentSecurityPolicy(approved_recipients=("vendor",)))

    @guard.protect
    def pay(recipient, amount):
        return "ok"

    pay("vendor", "1")
    record = guard.list_reservations()[0]
    assert record["created_at"] == timestamp
    assert record["utc_day"] == "2026-12-31"


def test_in_memory_daily_spent_refreshes_after_utc_midnight(monkeypatch):
    from datetime import datetime, timezone

    import finguardrail

    guard = FinGuardrail(AgentSecurityPolicy(approved_recipients=("vendor",)))

    @guard.protect
    def pay(recipient, amount):
        return "ok"

    pay("vendor", "7")
    assert guard.daily_spent == Decimal("7")

    class NextDayDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2027, 1, 1, 0, 0, 1, tzinfo=timezone.utc)

    monkeypatch.setattr(finguardrail, "datetime", NextDayDateTime)
    assert guard.daily_spent == Decimal("0")



def test_sqlite_uncertain_audit_failure_keeps_pending_hold_and_key(tmp_path):
    """If uncertainty logging fails, preserve the conservative pending hold."""
    import sqlite3

    database = tmp_path / "uncertain-audit-failure.sqlite3"
    policy = AgentSecurityPolicy(
        max_single_tx_usd=Decimal("100"),
        max_daily_spend_usd=Decimal("150"),
        max_tx_per_minute=100,
        approved_recipients=("vendor",),
    )
    store = SQLiteStore(database)
    guard = FinGuardrail(policy, store=store, namespace="audit-failure")
    provider_calls = []

    connection = sqlite3.connect(database)
    connection.execute(
        """
        CREATE TRIGGER fail_status_audit
        BEFORE INSERT ON audit_events
        WHEN NEW.event_type = 'reservation.status_changed'
        BEGIN
            SELECT RAISE(ABORT, 'simulated audit write failure');
        END
        """
    )
    connection.commit()
    connection.close()

    @guard.protect
    def charge(recipient, amount):
        provider_calls.append(get_current_idempotency_key())
        raise TimeoutError("provider outcome unknown")

    with pytest.raises(TimeoutError, match="provider outcome unknown"):
        charge("vendor", Decimal("20"), idempotency_key="uncertain-audit-key")

    # The status update and its audit event share one SQLite transaction.
    # If audit insertion fails, the transaction rolls back to pending.
    record = guard.list_reservations()[0]
    assert record["status"] == "pending"
    assert record["idempotency_key"] == "uncertain-audit-key"
    assert guard.daily_spent == Decimal("20")
    assert provider_calls == ["uncertain-audit-key"]

    @guard.protect
    def blind_retry(recipient, amount):
        provider_calls.append(get_current_idempotency_key())
        return "executed after verified release"

    with pytest.raises(SecurityViolation) as blocked:
        blind_retry(
            "vendor", Decimal("20"), idempotency_key="uncertain-audit-key"
        )
    assert blocked.value.code == "duplicate_idempotency_key"
    assert provider_calls == ["uncertain-audit-key"]

    connection = sqlite3.connect(database)
    connection.execute("DROP TRIGGER fail_status_audit")
    connection.commit()
    connection.close()

    # An operator can still resolve the pending record after provider review.
    resolved = guard.reconcile(record["id"], outcome="succeeded")
    assert resolved["status"] == "committed"
    assert guard.daily_spent == Decimal("20")



def test_sqlite_reconciliation_audit_failure_preserves_pending_hold_and_key(
    tmp_path,
):
    """A failed release audit must not free a key or budget hold."""
    import sqlite3

    database = tmp_path / "reconcile-audit-failure.sqlite3"
    policy = AgentSecurityPolicy(
        max_single_tx_usd=Decimal("100"),
        max_daily_spend_usd=Decimal("150"),
        max_tx_per_minute=100,
        approved_recipients=("vendor",),
    )
    store = SQLiteStore(database)
    guard = FinGuardrail(policy, store=store, namespace="reconcile-audit-failure")

    connection = sqlite3.connect(database)
    connection.execute(
        """
        CREATE TRIGGER fail_status_audit
        BEFORE INSERT ON audit_events
        WHEN NEW.event_type = 'reservation.status_changed'
        BEGIN
            SELECT RAISE(ABORT, 'simulated audit write failure');
        END
        """
    )
    connection.commit()
    connection.close()

    provider_calls = []

    @guard.protect
    def charge(recipient, amount):
        provider_calls.append(get_current_idempotency_key())
        raise TimeoutError("provider outcome unknown")

    with pytest.raises(TimeoutError, match="provider outcome unknown"):
        charge(
            "vendor", Decimal("20"), idempotency_key="reconcile-audit-key"
        )

    record = guard.list_reservations()[0]
    assert record["status"] == "pending"
    assert guard.daily_spent == Decimal("20")
    assert provider_calls == ["reconcile-audit-key"]

    # A verified non-execution decision must not release the reservation
    # unless its state transition and audit event commit atomically.
    with pytest.raises(sqlite3.IntegrityError, match="simulated audit write failure"):
        guard.reconcile(record["id"], outcome="not_executed")

    unchanged = guard.list_reservations()[0]
    assert unchanged["status"] == "pending"
    assert unchanged["idempotency_key"] == "reconcile-audit-key"
    assert guard.daily_spent == Decimal("20")

    @guard.protect
    def blind_retry(recipient, amount):
        provider_calls.append(get_current_idempotency_key())
        return "executed after verified release"

    with pytest.raises(SecurityViolation) as blocked:
        blind_retry(
            "vendor", Decimal("20"), idempotency_key="reconcile-audit-key"
        )
    assert blocked.value.code == "duplicate_idempotency_key"
    assert provider_calls == ["reconcile-audit-key"]

    connection = sqlite3.connect(database)
    connection.execute("DROP TRIGGER fail_status_audit")
    connection.commit()
    connection.close()

    released = guard.reconcile(record["id"], outcome="not_executed")
    assert released["status"] == "released"
    assert guard.daily_spent == Decimal("0")

    assert blind_retry(
        "vendor", Decimal("20"), idempotency_key="reconcile-audit-key"
     ) == "executed after verified release"
    assert provider_calls == ["reconcile-audit-key", "reconcile-audit-key"]
