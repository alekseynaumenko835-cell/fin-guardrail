from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from decimal import Decimal

import pytest

from finguard import AgentSecurityPolicy, FinGuard, SQLiteStore, SecurityViolation


def make_policy(daily="100", per_minute=100):
    return AgentSecurityPolicy(
        max_single_tx_usd=Decimal("100"),
        max_daily_spend_usd=Decimal(daily),
        max_tx_per_minute=per_minute,
        approved_recipients=("vendor",),
    )


def _process_reservation(args):
    path, number = args
    guard = FinGuard(make_policy(daily="50"), store=SQLiteStore(path))
    
    @guard.protect
    def pay(recipient, amount):
        return True

    try:
        return pay("vendor", Decimal("10"), idempotency_key="worker-%s" % number)
    except SecurityViolation:
        return False


def test_sqlite_state_survives_guard_recreation(tmp_path):
    path = str(tmp_path / "finguard.sqlite3")
    first = FinGuard(make_policy(), store=SQLiteStore(path))
    
    @first.protect
    def pay(recipient, amount):
        return amount

    assert pay("vendor", Decimal("12.50"), idempotency_key="invoice-1") == Decimal("12.50")

    second = FinGuard(make_policy(), store=SQLiteStore(path))
    
    @second.protect
    def pay_again(recipient, amount):
        return amount

    with pytest.raises(SecurityViolation, match="Duplicate"):
        pay_again("vendor", Decimal("1"), idempotency_key="invoice-1")
    assert pay_again("vendor", Decimal("2")) == Decimal("2")
    assert second.daily_spent == Decimal("14.50")


def test_sqlite_daily_budget_is_atomic_across_guard_instances(tmp_path):
    path = str(tmp_path / "shared.sqlite3")
    guards = [FinGuard(make_policy(daily="50"), store=SQLiteStore(path))
              for _ in range(8)]

    def attempt(index):
        @guards[index].protect
        def pay(recipient, amount):
            return True
        try:
            pay("vendor", Decimal("10"))
            return True
        except SecurityViolation:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(8)))
    assert sum(results) == 5


def test_sqlite_coordinates_separate_processes(tmp_path):
    path = str(tmp_path / "processes.sqlite3")
    with ProcessPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_process_reservation,
                                [(path, index) for index in range(12)]))
    assert sum(results) == 5


def test_sqlite_keeps_decimal_budget_precision(tmp_path):
    path = str(tmp_path / "decimal.sqlite3")
    guard = FinGuard(
        AgentSecurityPolicy(
            max_single_tx_usd=Decimal("1"),
            max_daily_spend_usd=Decimal("0.3"),
            max_tx_per_minute=100,
            approved_recipients=("vendor",),
        ),
        store=SQLiteStore(path),
    )

    @guard.protect
    def pay(recipient, amount):
        return True

    pay("vendor", Decimal("0.1"))
    pay("vendor", Decimal("0.1"))
    pay("vendor", Decimal("0.1"))
    with pytest.raises(SecurityViolation, match="Daily"):
        pay("vendor", Decimal("0.0001"))


def test_sqlite_namespaces_have_independent_budgets(tmp_path):
    path = str(tmp_path / "namespaces.sqlite3")
    store = SQLiteStore(path)
    first = FinGuard(make_policy(daily="10"), store=store, namespace="agent-a")
    second = FinGuard(make_policy(daily="10"), store=store, namespace="agent-b")

    @first.protect
    def pay_a(recipient, amount):
        return True

    @second.protect
    def pay_b(recipient, amount):
        return True

    pay_a("vendor", Decimal("10"))
    pay_b("vendor", Decimal("10"))

def test_sqlite_rejects_policy_mismatch_in_shared_namespace(tmp_path):
    path = str(tmp_path / "policy.sqlite3")
    store = SQLiteStore(path)
    first = FinGuard(make_policy(daily="50"), store=store, namespace="shared")
    second = FinGuard(make_policy(daily="100"), store=store, namespace="shared")

    @first.protect
    def pay_first(recipient, amount):
        return True

    @second.protect
    def pay_second(recipient, amount):
        return True

    pay_first("vendor", Decimal("10"))
    with pytest.raises(SecurityViolation, match="Policy mismatch"):
        pay_second("vendor", Decimal("10"))
