import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from decimal import Decimal

import pytest

from finguardrail import (
    AgentSecurityPolicy,
    FinGuardrail,
    SecurityViolation,
    SQLiteStore,
)


def make_policy(daily="100", per_minute=100):
    return AgentSecurityPolicy(
        max_single_tx_usd=Decimal("100"),
        max_daily_spend_usd=Decimal(daily),
        max_tx_per_minute=per_minute,
        approved_recipients=("vendor",),
    )


def _process_reservation(args):
    path, number = args
    guard = FinGuardrail(make_policy(daily="50"), store=SQLiteStore(path))
    
    @guard.protect
    def pay(recipient, amount):
        return True

    try:
        return pay("vendor", Decimal("10"), idempotency_key="worker-%s" % number)
    except SecurityViolation:
        return False



def _process_duplicate_key(args):
    path, _number = args
    guard = FinGuardrail(make_policy(daily="100"), store=SQLiteStore(path))

    @guard.protect
    def pay(recipient, amount):
        return True

    try:
        return pay("vendor", Decimal("10"), idempotency_key="same-cross-process-key")
    except SecurityViolation:
        return False


def _process_rate_limited_reservation(args):
    path, number = args
    guard = FinGuardrail(
        make_policy(daily="1000", per_minute=3),
        store=SQLiteStore(path),
        namespace="rate-limited",
    )

    @guard.protect
    def pay(recipient, amount):
        return True

    try:
        return pay("vendor", Decimal("1"), idempotency_key="rate-worker-%s" % number)
    except SecurityViolation:
        return False


def _process_open_legacy_store(path):
    store = SQLiteStore(path)
    records = store.list_reservations("legacy-startup")
    return [record["status"] for record in records]


def test_sqlite_state_survives_guard_recreation(tmp_path):
    path = str(tmp_path / "finguardrail.sqlite3")
    first = FinGuardrail(make_policy(), store=SQLiteStore(path))
    
    @first.protect
    def pay(recipient, amount):
        return amount

    assert pay(
        "vendor", Decimal("12.50"), idempotency_key="invoice-1"
    ) == Decimal("12.50")

    second = FinGuardrail(make_policy(), store=SQLiteStore(path))
    
    @second.protect
    def pay_again(recipient, amount):
        return amount

    with pytest.raises(SecurityViolation, match="Duplicate"):
        pay_again("vendor", Decimal("1"), idempotency_key="invoice-1")
    assert pay_again("vendor", Decimal("2")) == Decimal("2")
    assert second.daily_spent == Decimal("14.50")


def test_sqlite_daily_budget_is_atomic_across_guard_instances(tmp_path):
    path = str(tmp_path / "shared.sqlite3")
    guards = [FinGuardrail(make_policy(daily="50"), store=SQLiteStore(path))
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


def test_sqlite_daily_spent_refreshes_across_guard_instances(tmp_path):
    path = str(tmp_path / "live-spend.sqlite3")
    first = FinGuardrail(make_policy(daily="50"), store=SQLiteStore(path))
    second = FinGuardrail(make_policy(daily="50"), store=SQLiteStore(path))

    @first.protect
    def pay_first(recipient, amount):
        return True

    @second.protect
    def pay_second(recipient, amount):
        return True

    pay_first("vendor", Decimal("10"))
    pay_second("vendor", Decimal("15"))

    assert first.daily_spent == Decimal("25")
    assert second.daily_spent == Decimal("25")


def test_sqlite_rate_limit_is_atomic_across_processes(tmp_path):
    path = str(tmp_path / "rate-processes.sqlite3")
    with ProcessPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(
            _process_rate_limited_reservation,
            [(path, index) for index in range(10)],
        ))

    assert sum(results) == 3
    guard = FinGuardrail(
        make_policy(daily="1000", per_minute=3),
        store=SQLiteStore(path),
        namespace="rate-limited",
    )
    assert len(guard.list_reservations()) == 3


def test_sqlite_coordinates_separate_processes(tmp_path):
    path = str(tmp_path / "processes.sqlite3")
    with ProcessPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_process_reservation,
                                [(path, index) for index in range(12)]))
    assert sum(results) == 5


def test_sqlite_keeps_decimal_budget_precision(tmp_path):
    path = str(tmp_path / "decimal.sqlite3")
    guard = FinGuardrail(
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
    first = FinGuardrail(make_policy(daily="10"), store=store, namespace="agent-a")
    second = FinGuardrail(make_policy(daily="10"), store=store, namespace="agent-b")

    @first.protect
    def pay_a(recipient, amount):
        return True

    @second.protect
    def pay_b(recipient, amount):
        return True

    pay_a("vendor", Decimal("10"))
    pay_b("vendor", Decimal("10"))

    # Budget totals and reservation history must be scoped to each namespace.
    assert first.daily_spent == Decimal("10")
    assert second.daily_spent == Decimal("10")
    assert len(first.list_reservations()) == 1
    assert len(second.list_reservations()) == 1


def test_sqlite_idempotency_keys_are_isolated_by_namespace(tmp_path):
    path = str(tmp_path / "namespace-keys.sqlite3")
    store = SQLiteStore(path)
    first = FinGuardrail(make_policy(daily="20"), store=store, namespace="agent-a")
    second = FinGuardrail(make_policy(daily="20"), store=store, namespace="agent-b")

    @first.protect
    def pay_a(recipient, amount):
        return "a"

    @second.protect
    def pay_b(recipient, amount):
        return "b"

    # The same external reference can be used independently by isolated agents.
    assert pay_a("vendor", Decimal("5"), idempotency_key="invoice-42") == "a"
    assert pay_b("vendor", Decimal("5"), idempotency_key="invoice-42") == "b"

    with pytest.raises(SecurityViolation, match="Duplicate"):
        pay_a("vendor", Decimal("5"), idempotency_key="invoice-42")
    with pytest.raises(SecurityViolation, match="Duplicate"):
        pay_b("vendor", Decimal("5"), idempotency_key="invoice-42")

    assert first.daily_spent == Decimal("5")
    assert second.daily_spent == Decimal("5")


def test_sqlite_rejects_policy_mismatch_in_shared_namespace(tmp_path):
    path = str(tmp_path / "policy.sqlite3")
    store = SQLiteStore(path)
    first = FinGuardrail(make_policy(daily="50"), store=store, namespace="shared")
    second = FinGuardrail(make_policy(daily="100"), store=store, namespace="shared")

    @first.protect
    def pay_first(recipient, amount):
        return True

    @second.protect
    def pay_second(recipient, amount):
        return True

    pay_first("vendor", Decimal("10"))
    with pytest.raises(SecurityViolation, match="Policy mismatch"):
        pay_second("vendor", Decimal("10"))



def test_sqlite_tracks_success_and_unknown_outcomes(tmp_path):
    path = str(tmp_path / "lifecycle.sqlite3")
    guard = FinGuardrail(make_policy(daily="50"), store=SQLiteStore(path))

    @guard.protect
    def successful(recipient, amount):
        return "ok"

    @guard.protect
    def uncertain(recipient, amount):
        raise TimeoutError("provider timed out")

    assert successful("vendor", Decimal("10"), idempotency_key="ok-1") == "ok"
    with pytest.raises(TimeoutError):
        uncertain("vendor", Decimal("15"), idempotency_key="unknown-1")

    statuses = {item["idempotency_key"]: item["status"]
                for item in guard.list_reservations()}
    assert statuses == {"unknown-1": "uncertain", "ok-1": "committed"}
    assert guard.daily_spent == Decimal("25")


def test_sqlite_reconciliation_persists_and_releases_budget(tmp_path):
    path = str(tmp_path / "reconcile.sqlite3")
    store = SQLiteStore(path)
    guard = FinGuardrail(make_policy(daily="20"), store=store, namespace="payments")

    @guard.protect
    def pay(recipient, amount):
        raise TimeoutError("unknown provider outcome")

    with pytest.raises(TimeoutError):
        pay("vendor", Decimal("15"), idempotency_key="payment-1")

    record = guard.list_reservations(status="uncertain")[0]
    guard.reconcile(record["id"], outcome="not_executed")
    assert guard.daily_spent == Decimal("0")

    recreated = FinGuardrail(make_policy(daily="20"), store=SQLiteStore(path),
                         namespace="payments")
    assert recreated.list_reservations()[0]["status"] == "released"
    assert recreated.daily_spent == Decimal("0")

    @recreated.protect
    def retry(recipient, amount):
        return "ok"

    assert retry("vendor", Decimal("15"), idempotency_key="payment-1") == "ok"


def test_sqlite_pending_reservation_survives_process_loss(tmp_path):
    path = str(tmp_path / "pending.sqlite3")
    store = SQLiteStore(path)
    reservation_id, spent = store.reserve_with_id(
        "payments", Decimal("12"), "crash-1", Decimal("50"), 10, "policy-v1"
    )
    assert spent == Decimal("12")

    recreated = FinGuardrail(make_policy(daily="50"), store=SQLiteStore(path),
                         namespace="payments")
    record = recreated.list_reservations(status="pending")[0]
    assert record["id"] == reservation_id
    assert record["amount"] == Decimal("12")
    assert recreated.daily_spent == Decimal("12")


def test_sqlite_migrates_legacy_reservations_as_committed(tmp_path):
    import sqlite3
    import time
    from datetime import datetime, timezone

    path = str(tmp_path / "legacy.sqlite3")
    connection = sqlite3.connect(path)
    connection.execute(
        """
        CREATE TABLE reservations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            namespace TEXT NOT NULL,
            amount TEXT NOT NULL,
            created_at REAL NOT NULL,
            utc_day TEXT NOT NULL,
            idempotency_key TEXT
        )
        """
    )
    connection.execute(
        """
        CREATE UNIQUE INDEX idx_reservations_namespace_key
        ON reservations(namespace, idempotency_key)
        WHERE idempotency_key IS NOT NULL
        """
    )
    connection.execute(
        """
        INSERT INTO reservations
            (namespace, amount, created_at, utc_day, idempotency_key)
        VALUES (?, ?, ?, ?, ?)
        """,
        ("legacy", "7.50", time.time(),
         datetime.now(timezone.utc).date().isoformat(), "old-key"),
    )
    connection.commit()
    connection.close()

    guard = FinGuardrail(make_policy(daily="50"), store=SQLiteStore(path),
                     namespace="legacy")
    record = guard.list_reservations()[0]
    assert record["status"] == "committed"
    assert guard.daily_spent == Decimal("7.50")



def test_prune_history_dry_run_and_delete_preserves_idempotency_tombstone(tmp_path):
    import sqlite3
    from datetime import datetime, timedelta, timezone

    path = str(tmp_path / "prune.sqlite3")
    store = SQLiteStore(path)
    guard = FinGuardrail(make_policy(daily="50"), store=store, namespace="archive")

    @guard.protect
    def pay(recipient, amount):
        return True

    pay("vendor", Decimal("5"), idempotency_key="permanent-key")
    connection = sqlite3.connect(path)
    old_time = (datetime.now(timezone.utc) - timedelta(days=120)).timestamp()
    old_day = (datetime.now(timezone.utc) - timedelta(days=120)).date().isoformat()
    connection.execute(
        "UPDATE reservations SET created_at = ?, utc_day = ? WHERE namespace = ?",
        (old_time, old_day, "archive"),
    )
    connection.commit()
    connection.close()

    preview = guard.prune_history(older_than_days=90)
    assert preview == {"eligible": 1, "deleted": 0, "dry_run": True}
    assert len(guard.list_reservations()) == 1

    result = guard.prune_history(older_than_days=90, dry_run=False)
    assert result == {"eligible": 1, "deleted": 1, "dry_run": False}
    assert guard.list_reservations() == []

    # The large history row is gone, but the key tombstone still blocks reuse.
    with pytest.raises(SecurityViolation, match="Duplicate"):
        pay("vendor", Decimal("5"), idempotency_key="permanent-key")


def test_prune_history_never_deletes_pending_or_uncertain(tmp_path):
    import sqlite3
    from datetime import datetime, timedelta, timezone

    path = str(tmp_path / "active.sqlite3")
    store = SQLiteStore(path)
    guard = FinGuardrail(make_policy(daily="50"), store=store, namespace="active")

    @guard.protect
    def fails(recipient, amount):
        raise TimeoutError("unknown outcome")

    with pytest.raises(TimeoutError):
        fails("vendor", Decimal("5"), idempotency_key="uncertain-key")

    connection = sqlite3.connect(path)
    old_time = (datetime.now(timezone.utc) - timedelta(days=120)).timestamp()
    old_day = (datetime.now(timezone.utc) - timedelta(days=120)).date().isoformat()
    connection.execute(
        "UPDATE reservations SET created_at = ?, utc_day = ? WHERE namespace = ?",
        (old_time, old_day, "active"),
    )
    connection.commit()
    connection.close()

    result = guard.prune_history(older_than_days=90, dry_run=False)
    assert result == {"eligible": 0, "deleted": 0, "dry_run": False}
    assert len(guard.list_reservations(status="uncertain")) == 1


def test_prune_history_requires_sqlite_and_validates_arguments(tmp_path):
    guard = FinGuardrail(make_policy(daily="50"))

    with pytest.raises(SecurityViolation, match="SQLiteStore"):
        guard.prune_history()

    persistent = FinGuardrail(
        make_policy(daily="50"),
        store=SQLiteStore(str(tmp_path / "validation.sqlite3")),
    )
    with pytest.raises(ValueError, match="positive integer"):
        persistent.prune_history(older_than_days=0)
    with pytest.raises(ValueError, match="bool"):
        persistent.prune_history(dry_run="false")


def test_sqlite_compaction_reclaims_pruned_history_and_keeps_live_state(tmp_path):
    import sqlite3
    from datetime import datetime, timedelta, timezone

    path = str(tmp_path / "compact.sqlite3")
    store = SQLiteStore(path)
    guard = FinGuardrail(make_policy(daily="100"), store=store,
                     namespace="maintenance")

    @guard.protect
    def pay(recipient, amount):
        return True

    pay("vendor", Decimal("5"), idempotency_key="keep-this-key")
    pending_id, _ = store.reserve_with_id(
        "maintenance", Decimal("7"), None, Decimal("100"), 100, 
        '{"approved_recipients":["vendor"],"max_daily_spend_usd":"100","max_single_tx_usd":"100","max_tx_per_minute":100}',
    )

    old_time = (datetime.now(timezone.utc) - timedelta(days=120)).timestamp()
    old_day = (datetime.now(timezone.utc) - timedelta(days=120)).date().isoformat()
    connection = sqlite3.connect(path)
    connection.execute(
        "UPDATE reservations SET created_at = ?, utc_day = ? "
        "WHERE namespace = ? AND idempotency_key = ?",
        (old_time, old_day, "maintenance", "keep-this-key"),
    )
    connection.executemany(
        """
        INSERT INTO reservations
            (namespace, amount, created_at, utc_day, idempotency_key, status)
        VALUES (?, ?, ?, ?, NULL, 'pending')
        """,
        [
            ("maintenance", "1", old_time, old_day)
            for _ in range(5000)
        ],
    )
    connection.execute(
        "UPDATE reservations SET status = 'committed' "
        "WHERE namespace = 'maintenance' AND status = 'pending' "
        "AND created_at = ? AND utc_day = ?",
        (old_time, old_day),
    )
    connection.commit()
    connection.close()

    # Prune only old terminal history. The pending reservation is protected.
    result = guard.prune_history(older_than_days=90, dry_run=False)
    assert result["deleted"] == 5001
    assert len(guard.list_reservations(status="pending")) == 1

    preview = guard.compact_storage()
    assert preview["dry_run"] is True
    assert preview["free_pages_before"] > 0
    assert preview["estimated_reclaimable_bytes"] > 0

    compacted = guard.compact_storage(dry_run=False)
    assert compacted["dry_run"] is False
    assert compacted["file_bytes_after"] < compacted["file_bytes_before"]
    assert compacted["free_pages_after"] == 0

    # VACUUM must not alter live reservations or the permanent key ledger.
    pending = guard.list_reservations(status="pending")
    assert [item["id"] for item in pending] == [pending_id]
    with pytest.raises(SecurityViolation, match="Duplicate"):
        pay("vendor", Decimal("5"), idempotency_key="keep-this-key")


def test_sqlite_compaction_requires_persistent_store_and_validates_flag(tmp_path):
    guard = FinGuardrail(make_policy())
    with pytest.raises(SecurityViolation, match="SQLiteStore"):
        guard.compact_storage()

    persistent = FinGuardrail(
        make_policy(),
        store=SQLiteStore(str(tmp_path / "compact-validation.sqlite3")),
    )
    with pytest.raises(ValueError, match="bool"):
        persistent.compact_storage(dry_run=1)


def test_sqlite_audit_events_persist_and_filter_by_type_and_outcome(tmp_path):
    path = str(tmp_path / "audit.sqlite3")
    store = SQLiteStore(path)
    guard = FinGuardrail(make_policy(daily="50"), store=store, namespace="audit")

    @guard.protect
    def pay(recipient, amount):
        return True

    pay("vendor", Decimal("5"))
    with pytest.raises(SecurityViolation):
        pay("not-approved", Decimal("2"))

    recreated = FinGuardrail(
        make_policy(daily="50"), store=SQLiteStore(path), namespace="audit"
    )
    events = recreated.list_events()
    assert [event["event_type"] for event in events] == [
        "decision.blocked",
        "reservation.status_changed",
        "reservation.created",
    ]
    assert events[0]["reason_code"] == "recipient_not_allowed"
    assert events[1]["reason_code"] == "wrapped_call_returned"
    assert recreated.list_events(outcome="blocked") == [events[0]]
    assert recreated.list_events(event_type="reservation.created") == [events[2]]
    assert all(event["reservation_id"] is None
               for event in events if event["event_type"] == "decision.blocked")


def test_sqlite_audit_events_are_isolated_by_namespace_and_bounded(tmp_path):
    path = str(tmp_path / "audit-namespaces.sqlite3")
    store = SQLiteStore(path)
    first = FinGuardrail(make_policy(), store=store, namespace="first")
    second = FinGuardrail(make_policy(), store=store, namespace="second")

    store.record_event("first", "decision.blocked", "blocked", "test_reason")
    store.record_event("first", "decision.blocked", "blocked", "test_reason")
    store.record_event("second", "decision.blocked", "blocked", "other_reason")

    assert len(first.list_events(limit=1)) == 1
    assert first.list_events()[0]["reason_code"] == "test_reason"
    assert len(second.list_events()) == 1
    with pytest.raises(ValueError, match="limit"):
        first.list_events(limit=1001)


def test_sqlite_audit_event_pruning_is_explicit_and_validated(tmp_path):
    from datetime import datetime, timedelta, timezone

    path = str(tmp_path / "audit-prune.sqlite3")
    store = SQLiteStore(path)
    guard = FinGuardrail(make_policy(), store=store, namespace="audit-prune")
    store.record_event("audit-prune", "decision.blocked", "blocked", "old_reason")
    store.record_event("audit-prune", "decision.blocked", "blocked", "keep_reason")

    import sqlite3
    connection = sqlite3.connect(path)
    old_time = (datetime.now(timezone.utc) - timedelta(days=400)).timestamp()
    connection.execute(
        "UPDATE audit_events SET created_at = ? WHERE reason_code = ?",
        (old_time, "old_reason"),
    )
    connection.commit()
    connection.close()

    preview = guard.prune_events(older_than_days=365)
    assert preview == {"eligible": 1, "deleted": 0, "dry_run": True}
    result = guard.prune_events(older_than_days=365, dry_run=False)
    assert result == {"eligible": 1, "deleted": 1, "dry_run": False}
    assert [event["reason_code"] for event in guard.list_events()] == ["keep_reason"]

    with pytest.raises(ValueError, match="positive integer"):
        guard.prune_events(older_than_days=0)



def test_sqlite_audit_events_can_filter_by_reason_code(tmp_path):
    path = str(tmp_path / "audit-reason-filter.sqlite3")
    guard = FinGuardrail(
        make_policy(), store=SQLiteStore(path), namespace="reason-filter"
    )

    guard.store.record_event(
        "reason-filter", "decision.blocked", "blocked", "daily_budget_exceeded"
    )
    guard.store.record_event(
        "reason-filter", "decision.blocked", "blocked", "recipient_not_allowed"
    )
    guard.store.record_event(
        "reason-filter", "reservation.created", "allowed", None
    )

    events = guard.list_events(reason_code="daily_budget_exceeded")
    assert len(events) == 1
    assert events[0]["reason_code"] == "daily_budget_exceeded"
    assert events[0]["event_type"] == "decision.blocked"



def test_sqlite_audit_events_can_filter_by_reservation_id(tmp_path):
    path = str(tmp_path / "audit-reservation-filter.sqlite3")
    guard = FinGuardrail(
        make_policy(), store=SQLiteStore(path), namespace="reservation-filter"
    )

    @guard.protect
    def pay(recipient, amount):
        return True

    pay("vendor", Decimal("5"))
    pay("vendor", Decimal("7"))
    events = guard.list_events(event_type="reservation.status_changed")
    reservation_id = events[0]["reservation_id"]

    matching = guard.list_events(reservation_id=reservation_id)
    assert matching
    assert {event["reservation_id"] for event in matching} == {reservation_id}
    assert guard.list_events(reservation_id=99999) == []


def test_sqlite_reservation_rolls_back_when_audit_insert_fails(tmp_path):
    import sqlite3

    path = str(tmp_path / "audit-failure.sqlite3")
    store = SQLiteStore(path)
    guard = FinGuardrail(make_policy(daily="50"), store=store, namespace="rollback")

    connection = sqlite3.connect(path)
    connection.execute(
        """
        CREATE TRIGGER reject_reservation_audit
        BEFORE INSERT ON audit_events
        WHEN NEW.event_type = 'reservation.created'
        BEGIN
            SELECT RAISE(ABORT, 'audit sink unavailable');
        END
        """
    )
    connection.commit()
    connection.close()

    @guard.protect
    def pay(recipient, amount):
        return True

    with pytest.raises(sqlite3.IntegrityError, match="audit sink unavailable"):
        pay("vendor", Decimal("10"), idempotency_key="rollback-key")

    connection = sqlite3.connect(path)
    reservations = connection.execute(
        "SELECT COUNT(*) FROM reservations WHERE namespace = ?",
        ("rollback",),
    ).fetchone()[0]
    keys = connection.execute(
        "SELECT COUNT(*) FROM idempotency_keys WHERE namespace = ?",
        ("rollback",),
    ).fetchone()[0]
    connection.close()

    assert reservations == 0
    assert keys == 0
    assert guard.daily_spent == Decimal("0")



def test_sqlite_idempotency_is_atomic_across_processes(tmp_path):
    path = str(tmp_path / "duplicate-processes.sqlite3")
    with ProcessPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(
            _process_duplicate_key,
            [(path, index) for index in range(8)],
        ))

    assert sum(results) == 1
    guard = FinGuardrail(make_policy(daily="100"), store=SQLiteStore(path))
    records = guard.list_reservations()
    assert len(records) == 1
    assert records[0]["status"] == "committed"
    assert guard.daily_spent == Decimal("10")




def test_sqlite_keeps_hold_if_process_crashes_after_external_success(tmp_path):
    import subprocess
    import sys

    path = str(tmp_path / "external-success-crash.sqlite3")
    marker_path = str(tmp_path / "provider-success.txt")
    script = """
import os
import sys
from decimal import Decimal
from finguardrail import AgentSecurityPolicy, FinGuardrail, SQLiteStore

database_path, marker_path = sys.argv[1], sys.argv[2]
policy = AgentSecurityPolicy(
    max_single_tx_usd=Decimal("100"),
    max_daily_spend_usd=Decimal("50"),
    max_tx_per_minute=100,
    approved_recipients=("vendor",),
)
guard = FinGuardrail(
    policy,
    store=SQLiteStore(database_path),
    namespace="crash-after-provider-success",
)

# Simulate a durable success response from an external provider, then crash
# at the exact boundary before FinGuardrail can persist the committed status.
def crash_before_commit(reservation_id):
    os._exit(24)

guard._mark_committed = crash_before_commit

@guard.protect
def pay(recipient, amount):
    with open(marker_path, "w", encoding="utf-8") as marker:
        marker.write("provider-confirmed-success")
        marker.flush()
        os.fsync(marker.fileno())
    return "provider-success"

pay("vendor", Decimal("17.25"), idempotency_key="external-payment-1")
"""
    result = subprocess.run(
        [sys.executable, "-c", script, path, marker_path],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 24
    with open(marker_path, encoding="utf-8") as marker:
        assert marker.read() == "provider-confirmed-success"

    recovered = FinGuardrail(
        make_policy(daily="50"),
        store=SQLiteStore(path),
        namespace="crash-after-provider-success",
    )
    records = recovered.list_reservations(status="pending")
    assert len(records) == 1
    assert records[0]["amount"] == Decimal("17.25")
    assert records[0]["idempotency_key"] == "external-payment-1"
    assert recovered.daily_spent == Decimal("17.25")

    # A local retry is blocked until an operator reconciles the provider result.
    @recovered.protect
    def retry(recipient, amount):
        return "must-not-run"

    with pytest.raises(SecurityViolation, match="Duplicate"):
        retry("vendor", Decimal("17.25"), idempotency_key="external-payment-1")

    recovered.reconcile(records[0]["id"], outcome="succeeded")
    assert recovered.list_reservations(status="committed")[0]["id"] == records[0]["id"]
    assert recovered.daily_spent == Decimal("17.25")


def test_sqlite_commit_write_failure_keeps_reservation_and_blocks_retry(tmp_path):
    import sqlite3

    path = str(tmp_path / "commit-write-failure.sqlite3")
    store = SQLiteStore(path)
    guard = FinGuardrail(
        make_policy(daily="50"), store=store, namespace="commit-failure"
    )
    original_set_status = store.set_status

    def fail_committed_status(namespace, reservation_id, status):
        if status == "committed":
            raise sqlite3.OperationalError("simulated database write failure")
        return original_set_status(namespace, reservation_id, status)

    store.set_status = fail_committed_status
    calls = []

    @guard.protect
    def pay(recipient, amount):
        calls.append("provider-success")
        return "provider-success"

    with pytest.raises(
        SecurityViolation, match="Treat the external outcome as successful"
    ) as caught:
        pay("vendor", Decimal("12.50"), idempotency_key="commit-failure-key")
    assert caught.value.code == "reservation_state_conflict"

    assert calls == ["provider-success"]
    pending = guard.list_reservations(status="pending")
    assert len(pending) == 1
    assert pending[0]["amount"] == Decimal("12.50")
    assert guard.daily_spent == Decimal("12.50")

    store.set_status = original_set_status

    @guard.protect
    def retry(recipient, amount):
        calls.append("unexpected-retry")
        return "unexpected"

    with pytest.raises(SecurityViolation, match="Duplicate"):
        retry("vendor", Decimal("12.50"), idempotency_key="commit-failure-key")
    assert calls == ["provider-success"]

    guard.reconcile(pending[0]["id"], outcome="succeeded")
    assert guard.list_reservations(status="committed")[0]["id"] == pending[0]["id"]
    assert guard.daily_spent == Decimal("12.50")

def test_sqlite_recovers_pending_hold_after_real_process_crash(tmp_path):
    import subprocess
    import sys

    path = str(tmp_path / "hard-crash.sqlite3")
    script = """
import os
import sys
from decimal import Decimal
from finguardrail import SQLiteStore

store = SQLiteStore(sys.argv[1])
store.reserve_with_id(
    "crash-recovery", Decimal("17.25"), "crashed-payment",
    Decimal("50"), 10, "policy-v1"
)
os._exit(23)
"""
    result = subprocess.run(
        [sys.executable, "-c", script, path],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 23

    recovered = FinGuardrail(
        make_policy(daily="50"),
        store=SQLiteStore(path),
        namespace="crash-recovery",
    )
    records = recovered.list_reservations(status="pending")
    assert len(records) == 1
    assert records[0]["amount"] == Decimal("17.25")
    assert records[0]["idempotency_key"] == "crashed-payment"
    assert recovered.daily_spent == Decimal("17.25")



def test_legacy_sqlite_migration_is_repeatable_and_preserves_key_tombstones(tmp_path):
    import sqlite3
    import time
    from datetime import datetime, timezone

    path = str(tmp_path / "repeat-migration.sqlite3")
    connection = sqlite3.connect(path)
    connection.execute(
        """
        CREATE TABLE reservations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            namespace TEXT NOT NULL,
            amount TEXT NOT NULL,
            created_at REAL NOT NULL,
            utc_day TEXT NOT NULL,
            idempotency_key TEXT
        )
        """
    )
    connection.execute(
        """
        CREATE UNIQUE INDEX idx_reservations_namespace_key
        ON reservations(namespace, idempotency_key)
        WHERE idempotency_key IS NOT NULL
        """
    )
    connection.execute(
        """
        INSERT INTO reservations
            (namespace, amount, created_at, utc_day, idempotency_key)
        VALUES (?, ?, ?, ?, ?)
        """,
        ("legacy-repeat", "9.25", time.time(),
         datetime.now(timezone.utc).date().isoformat(), "legacy-repeat-key"),
    )
    connection.commit()
    connection.close()

    # First open performs the legacy schema migration.
    SQLiteStore(path)
    # Reopening must be safe and must not duplicate or lose the migrated key.
    SQLiteStore(path)

    connection = sqlite3.connect(path)
    columns = {
        row[1] for row in connection.execute("PRAGMA table_info(reservations)")
    }
    tombstones = connection.execute(
        "SELECT COUNT(*) FROM idempotency_keys WHERE namespace = ?",
        ("legacy-repeat",),
    ).fetchone()[0]
    migrated = connection.execute(
        "SELECT status FROM reservations WHERE namespace = ?",
        ("legacy-repeat",),
    ).fetchall()
    index_sql = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'index' "
        "AND name = 'idx_reservations_namespace_key'"
    ).fetchone()[0]
    connection.close()

    assert "status" in columns
    assert tombstones == 1
    assert migrated == [("committed",)]
    # The legacy index is replaced under the same stable name, but its
    # predicate must now allow key reuse only after an explicit release.
    assert "status != 'released'" in index_sql



def test_sqlite_rejects_partial_schema_without_recreating_missing_tables(tmp_path):
    import sqlite3

    path = str(tmp_path / "partial-schema.sqlite3")
    connection = sqlite3.connect(path)
    connection.execute(
        """
        CREATE TABLE namespace_policies (
            namespace TEXT PRIMARY KEY,
            policy_signature TEXT NOT NULL
        )
        """
    )
    connection.execute(
        "INSERT INTO namespace_policies(namespace, policy_signature) VALUES (?, ?)",
        ("preserve-me", "existing-policy"),
    )
    connection.commit()
    connection.close()

    with pytest.raises(ValueError, match="missing required FinGuardrail tables"):
        SQLiteStore(path)

    connection = sqlite3.connect(path)
    tables = {
        row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%'"
        )
    }
    preserved = connection.execute(
        "SELECT policy_signature FROM namespace_policies WHERE namespace = ?",
        ("preserve-me",),
    ).fetchone()
    connection.close()

    # Fail closed without filling in missing tables or changing existing data.
    assert tables == {"namespace_policies"}
    assert preserved == ("existing-policy",)


def test_sqlite_legacy_migration_is_serialized_across_process_startup(tmp_path):
    import sqlite3
    from datetime import datetime, timezone

    path = str(tmp_path / "concurrent-legacy.sqlite3")
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE namespace_policies (
            namespace TEXT PRIMARY KEY,
            policy_signature TEXT NOT NULL
        );
        CREATE TABLE reservations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            namespace TEXT NOT NULL,
            amount TEXT NOT NULL,
            created_at REAL NOT NULL,
            utc_day TEXT NOT NULL,
            idempotency_key TEXT
        );
        CREATE TABLE idempotency_keys (
            namespace TEXT NOT NULL,
            key_hash TEXT NOT NULL,
            reservation_id INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY(namespace, key_hash)
        );
        CREATE TABLE audit_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            namespace TEXT NOT NULL,
            created_at REAL NOT NULL,
            event_type TEXT NOT NULL,
            outcome TEXT NOT NULL,
            reason_code TEXT,
            reservation_id INTEGER
        );
        CREATE UNIQUE INDEX idx_reservations_namespace_key
        ON reservations(namespace, idempotency_key)
        WHERE idempotency_key IS NOT NULL;
        """
    )
    connection.execute(
        """
        INSERT INTO reservations
            (namespace, amount, created_at, utc_day, idempotency_key)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            "legacy-startup",
            "12.50",
            time.time(),
            datetime.now(timezone.utc).date().isoformat(),
            "concurrent-legacy-key",
        ),
    )
    connection.commit()
    connection.close()

    # Every process races to initialize the same legacy file. BEGIN IMMEDIATE
    # must serialize the schema migration and preserve the original reservation.
    with ProcessPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_process_open_legacy_store, [path] * 8))

    assert results == [["committed"]] * 8

    connection = sqlite3.connect(path)
    columns = {
        row[1] for row in connection.execute("PRAGMA table_info(reservations)")
    }
    tombstones = connection.execute(
        "SELECT COUNT(*) FROM idempotency_keys WHERE namespace = ?",
        ("legacy-startup",),
    ).fetchone()[0]
    connection.close()
    assert "status" in columns
    assert tombstones == 1

def test_sqlite_rejections_expose_stable_security_codes(tmp_path):
    guard = FinGuardrail(
        make_policy(daily="10"),
        store=SQLiteStore(str(tmp_path / "stable-codes.sqlite3")),
        namespace="stable-codes",
    )

    @guard.protect
    def pay(recipient, amount):
        return "ok"

    pay("vendor", Decimal("10"), idempotency_key="sqlite-stable-key")
    with pytest.raises(SecurityViolation) as duplicate:
        pay("vendor", Decimal("1"), idempotency_key="sqlite-stable-key")
    assert duplicate.value.code == "duplicate_idempotency_key"

    with pytest.raises(SecurityViolation) as budget:
        pay("vendor", Decimal("1"))
    assert budget.value.code == "daily_budget_exceeded"


def test_sqlite_namespace_policy_mismatch_has_stable_code(tmp_path):
    path = str(tmp_path / "policy-mismatch-code.sqlite3")
    first = FinGuardrail(
        make_policy(daily="100"),
        store=SQLiteStore(path),
        namespace="shared-policy",
    )

    @first.protect
    def first_payment(recipient, amount):
        return "ok"

    first_payment("vendor", Decimal("1"))

    second = FinGuardrail(
        make_policy(daily="200"),
        store=SQLiteStore(path),
        namespace="shared-policy",
    )

    @second.protect
    def second_payment(recipient, amount):
        return "must not run"

    with pytest.raises(SecurityViolation) as mismatch:
        second_payment("vendor", Decimal("1"))
    assert mismatch.value.code == "policy_mismatch"


def test_sqlite_store_rejects_terminal_state_rewrite_and_preserves_key(tmp_path):
    path = str(tmp_path / "terminal-transition.sqlite3")
    store = SQLiteStore(path)
    guard = FinGuardrail(make_policy(daily="50"), store=store, namespace="payments")

    @guard.protect
    def pay(recipient, amount):
        return "ok"

    pay("vendor", Decimal("10"), idempotency_key="terminal-key")
    record = guard.list_reservations()[0]

    with pytest.raises(SecurityViolation, match="reconcilable"):
        store.set_status("payments", record["id"], "released")

    assert guard.list_reservations()[0]["status"] == "committed"
    with pytest.raises(SecurityViolation, match="Duplicate"):
        pay("vendor", Decimal("1"), idempotency_key="terminal-key")
    assert guard.daily_spent == Decimal("10")


def test_sqlite_store_allows_only_documented_reconciliation_transitions(tmp_path):
    store = SQLiteStore(tmp_path / "transitions.sqlite3")
    reservation_id, _ = store.reserve_with_id(
        "payments", Decimal("5"), "transition-key", Decimal("50"), 10, "policy-v1"
    )

    uncertain = store.set_status("payments", reservation_id, "uncertain")
    assert uncertain["status"] == "uncertain"
    released = store.set_status("payments", reservation_id, "released")
    assert released["status"] == "released"

    with pytest.raises(SecurityViolation, match="reconcilable"):
        store.set_status("payments", reservation_id, "committed")



def test_sqlite_triggers_reject_direct_sql_reservation_state_bypasses(tmp_path):
    import sqlite3

    path = str(tmp_path / "sql-transition-triggers.sqlite3")
    store = SQLiteStore(path)
    guard = FinGuardrail(make_policy(daily="50"), store=store, namespace="payments")

    @guard.protect
    def pay(recipient, amount):
        return "ok"

    pay("vendor", Decimal("10"), idempotency_key="trigger-terminal-key")
    record = guard.list_reservations()[0]

    connection = sqlite3.connect(path)
    try:
        with pytest.raises(
            sqlite3.IntegrityError,
            match="invalid reservation status transition",
        ):
            connection.execute(
                "UPDATE reservations SET status = 'released' "
                "WHERE namespace = ? AND id = ?",
                ("payments", record["id"]),
            )
        with pytest.raises(
            sqlite3.IntegrityError,
            match="invalid reservation status transition",
        ):
            connection.execute(
                "UPDATE reservations SET status = 'pending' "
                "WHERE namespace = ? AND id = ?",
                ("payments", record["id"]),
            )
        with pytest.raises(
            sqlite3.IntegrityError,
            match="new reservations must start pending",
        ):
            connection.execute(
                """
                INSERT INTO reservations
                    (namespace, amount, created_at, utc_day, status)
                VALUES ('payments', '1', 1.0, '2026-01-01', 'committed')
                """
            )
        connection.execute(
            """
            INSERT INTO reservations
                (namespace, amount, created_at, utc_day)
            VALUES ('payments', '1', 1.0, '2026-01-01')
            """
        )
        inserted_status = connection.execute(
            """
            SELECT status FROM reservations
            WHERE namespace = 'payments' AND amount = '1'
            ORDER BY id DESC LIMIT 1
            """
        ).fetchone()[0]
        assert inserted_status == "pending"
        with pytest.raises(sqlite3.IntegrityError, match="invalid reservation status"):
            connection.execute(
                "UPDATE reservations SET status = 'approved' "
                "WHERE namespace = ? AND id = ?",
                ("payments", record["id"]),
            )
        connection.rollback()
    finally:
        connection.close()

    assert guard.list_reservations()[0]["status"] == "committed"
    with pytest.raises(SecurityViolation, match="Duplicate"):
        pay("vendor", Decimal("1"), idempotency_key="trigger-terminal-key")
    assert guard.daily_spent == Decimal("10")


    @guard.protect
    def uncertain_payment(recipient, amount):
        raise TimeoutError("provider outcome unknown")

    with pytest.raises(TimeoutError):
        uncertain_payment(
            "vendor", Decimal("3"), idempotency_key="trigger-uncertain-key"
        )
    uncertain = guard.list_reservations()[0]
    assert uncertain["status"] == "uncertain"

    connection = sqlite3.connect(path)
    try:
        with pytest.raises(
            sqlite3.IntegrityError,
            match="invalid reservation status transition",
        ):
            connection.execute(
                "UPDATE reservations SET status = 'pending' "
                "WHERE namespace = ? AND id = ?",
                ("payments", uncertain["id"]),
            )
        connection.rollback()
    finally:
        connection.close()
    assert guard.list_reservations()[0]["status"] == "uncertain"


def test_sqlite_status_triggers_are_created_on_legacy_migration_and_reopen(tmp_path):
    import sqlite3

    path = str(tmp_path / "trigger-migration.sqlite3")
    connection = sqlite3.connect(path)
    connection.execute(
        """
        CREATE TABLE reservations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            namespace TEXT NOT NULL,
            amount TEXT NOT NULL,
            created_at REAL NOT NULL,
            utc_day TEXT NOT NULL,
            idempotency_key TEXT
        )
        """
    )
    connection.execute(
        """
        INSERT INTO reservations
            (namespace, amount, created_at, utc_day, idempotency_key)
        VALUES ('legacy', '4.00', 1.0, '2026-01-01', 'legacy-key')
        """
    )
    connection.commit()
    connection.close()

    SQLiteStore(path)

    # Simulate an older, permissive trigger definition left by an earlier
    # library version. Reopening must replace it with the current rule.
    connection = sqlite3.connect(path)
    connection.execute("DROP TRIGGER trg_reservations_valid_status_update")
    connection.execute(
        """
        CREATE TRIGGER trg_reservations_valid_status_update
        BEFORE UPDATE OF status ON reservations
        BEGIN
            SELECT 1;
        END
        """
    )
    connection.commit()
    connection.close()

    SQLiteStore(path)

    connection = sqlite3.connect(path)
    try:
        triggers = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'trigger'"
            )
        }
        assert "trg_reservations_valid_status_insert" in triggers
        assert "trg_reservations_valid_status_update" in triggers
        with pytest.raises(
            sqlite3.IntegrityError,
            match="invalid reservation status transition",
        ):
            connection.execute(
                "UPDATE reservations SET status = 'released' "
                "WHERE namespace = 'legacy'"
            )
    finally:
        connection.close()


def test_sqlite_triggers_allow_only_the_documented_transition_graph(tmp_path):
    import sqlite3

    path = str(tmp_path / "sql-transition-graph.sqlite3")
    store = SQLiteStore(path)
    reservation_ids = []
    for _ in range(5):
        reservation_id, _ = store.reserve_with_id(
            "payments",
            Decimal("1"),
            None,
            Decimal("20"),
            20,
            "test-policy",
        )
        reservation_ids.append(reservation_id)

    connection = sqlite3.connect(path)
    try:
        connection.execute(
            "UPDATE reservations SET status = 'committed' WHERE id = ?",
            (reservation_ids[0],),
        )
        connection.execute(
            "UPDATE reservations SET status = 'uncertain' WHERE id = ?",
            (reservation_ids[1],),
        )
        connection.execute(
            "UPDATE reservations SET status = 'released' WHERE id = ?",
            (reservation_ids[2],),
        )
        connection.execute(
            "UPDATE reservations SET status = 'uncertain' WHERE id = ?",
            (reservation_ids[3],),
        )
        connection.execute(
            "UPDATE reservations SET status = 'committed' WHERE id = ?",
            (reservation_ids[3],),
        )
        connection.execute(
            "UPDATE reservations SET status = 'uncertain' WHERE id = ?",
            (reservation_ids[4],),
        )
        connection.execute(
            "UPDATE reservations SET status = 'released' WHERE id = ?",
            (reservation_ids[4],),
        )
        connection.commit()
    finally:
        connection.close()

    statuses = {
        record["id"]: record["status"]
        for record in store.list_reservations("payments", limit=10)
    }
    assert [statuses[item] for item in reservation_ids] == [
        "committed",
        "uncertain",
        "released",
        "committed",
        "released",
    ]



@pytest.mark.parametrize(
    "timeout",
    [
        True,
        False,
        0,
        -1,
        float("inf"),
        float("-inf"),
        float("nan"),
        10**1000,
        2_147_483.648,
    ],
)
def test_sqlite_store_rejects_invalid_timeout_values(tmp_path, timeout):
    with pytest.raises(ValueError, match="finite positive"):
        SQLiteStore(tmp_path / "invalid-timeout.sqlite3", timeout=timeout)


def test_sqlite_store_rejects_unknown_persisted_reservation_status(tmp_path):
    import sqlite3

    path = tmp_path / "invalid-status.sqlite3"
    store = SQLiteStore(path)
    reservation_id, _ = store.reserve_with_id(
        "invalid-status", Decimal("5"), None, Decimal("50"), 10, "policy-v1"
    )

    connection = sqlite3.connect(path)
    connection.execute(
        "DROP TRIGGER trg_reservations_valid_status_update"
    )
    connection.execute(
        "UPDATE reservations SET status = 'mystery' WHERE id = ?",
        (reservation_id,),
    )
    connection.commit()
    connection.close()

    with pytest.raises(ValueError, match="invalid status"):
        SQLiteStore(path)

    # Startup rejection is transactional and leaves the bad row untouched
    # for explicit operator repair rather than silently rewriting history.
    connection = sqlite3.connect(path)
    status = connection.execute(
        "SELECT status FROM reservations WHERE id = ?",
        (reservation_id,),
    ).fetchone()[0]
    connection.close()
    assert status == "mystery"


def test_sqlite_store_rejects_null_persisted_reservation_status(tmp_path):
    import sqlite3

    path = tmp_path / "null-status.sqlite3"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE namespace_policies (
            namespace TEXT PRIMARY KEY, policy_signature TEXT NOT NULL
        );
        CREATE TABLE reservations (
            id INTEGER PRIMARY KEY, namespace TEXT, amount TEXT,
            created_at REAL, utc_day TEXT, idempotency_key TEXT, status TEXT
        );
        CREATE TABLE idempotency_keys (
            namespace TEXT, key_hash TEXT, reservation_id INTEGER, created_at REAL
        );
        CREATE TABLE audit_events (
            id INTEGER PRIMARY KEY, namespace TEXT, created_at REAL,
            event_type TEXT, outcome TEXT, reason_code TEXT, reservation_id INTEGER
        );
        INSERT INTO reservations
            (id, namespace, amount, created_at, utc_day, status)
        VALUES (1, 'null-status', '5', 1.0, '2026-12-15', NULL);
        """
    )
    connection.commit()
    connection.close()

    with pytest.raises(ValueError, match="invalid status"):
        SQLiteStore(path)


def test_sqlite_status_triggers_reject_null_on_nullable_schema(tmp_path):
    import sqlite3

    path = tmp_path / "nullable-status-schema.sqlite3"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE namespace_policies (
            namespace TEXT PRIMARY KEY, policy_signature TEXT NOT NULL
        );
        CREATE TABLE reservations (
            id INTEGER PRIMARY KEY, namespace TEXT, amount TEXT,
            created_at REAL, utc_day TEXT, idempotency_key TEXT, status TEXT
        );
        CREATE TABLE idempotency_keys (
            namespace TEXT, key_hash TEXT, reservation_id INTEGER, created_at REAL
        );
        CREATE TABLE audit_events (
            id INTEGER PRIMARY KEY, namespace TEXT, created_at REAL,
            event_type TEXT, outcome TEXT, reason_code TEXT, reservation_id INTEGER
        );
        """
    )
    connection.commit()
    connection.close()

    SQLiteStore(path)
    connection = sqlite3.connect(path)
    try:
        with pytest.raises(
            sqlite3.IntegrityError,
            match="new reservations must start pending",
        ):
            connection.execute(
                """
                INSERT INTO reservations
                    (namespace, amount, created_at, utc_day, status)
                VALUES ('nullable', '5', 1.0, '2026-12-15', NULL)
                """
            )
    finally:
        connection.close()


@pytest.mark.parametrize(
    "table,definition",
    [
        ("namespace_policies", "namespace TEXT PRIMARY KEY"),
        ("reservations", "id INTEGER PRIMARY KEY, namespace TEXT"),
        ("idempotency_keys", "namespace TEXT PRIMARY KEY"),
        ("audit_events", "id INTEGER PRIMARY KEY, namespace TEXT"),
    ],
)
def test_sqlite_store_rejects_partial_schemas_transactionally(
    tmp_path, table, definition
):
    import sqlite3

    path = tmp_path / ("partial-%s.sqlite3" % table)
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE %s (%s)" % (table, definition))
    connection.commit()
    connection.close()

    with pytest.raises(ValueError, match="missing required columns"):
        SQLiteStore(path)

    # Failed initialization must not leave the other newly-created tables
    # or migration objects behind.
    connection = sqlite3.connect(path)
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }
    connection.close()
    assert tables == {table}


def test_sqlite_online_backup_preserves_reservations_and_idempotency_tombstones(
    tmp_path,
):
    import sqlite3

    source_path = tmp_path / "source.sqlite3"
    backup_path = tmp_path / "backup.sqlite3"
    store = SQLiteStore(source_path)

    committed_id, _ = store.reserve_with_id(
        "backup", "5", "committed-key", "100", 10, "policy-v1"
    )
    store.set_status("backup", committed_id, "committed")
    pending_id, _ = store.reserve_with_id(
        "backup", "7", "pending-key", "100", 10, "policy-v1"
    )

    source = sqlite3.connect(source_path)
    destination = sqlite3.connect(backup_path)
    try:
        source.backup(destination)
        assert destination.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"
    finally:
        destination.close()
        source.close()

    restored = SQLiteStore(backup_path)
    records = restored.list_reservations("backup")
    assert {record["id"]: record["status"] for record in records} == {
        committed_id: "committed",
        pending_id: "pending",
    }
    assert restored.daily_spent("backup") == Decimal("12")

    with pytest.raises(SecurityViolation, match="Duplicate idempotency_key"):
        restored.reserve_with_id(
            "backup", "1", "committed-key", "100", 10, "policy-v1"
        )


def test_sqlite_policy_signature_ignores_recipient_order(tmp_path):
    path = tmp_path / "recipient-order.sqlite3"
    first_policy = AgentSecurityPolicy(
        max_single_tx_usd=Decimal("100"),
        max_daily_spend_usd=Decimal("100"),
        max_tx_per_minute=10,
        approved_recipients=("vendor_a", "vendor_b"),
    )
    second_policy = AgentSecurityPolicy(
        max_single_tx_usd=Decimal("100"),
        max_daily_spend_usd=Decimal("100"),
        max_tx_per_minute=10,
        approved_recipients=("vendor_b", "vendor_a"),
    )

    first = FinGuardrail(first_policy, store=SQLiteStore(path), namespace="shared")

    @first.protect
    def first_payment(recipient, amount):
        return "ok"

    first_payment("vendor_a", Decimal("10"))

    second = FinGuardrail(second_policy, store=SQLiteStore(path), namespace="shared")

    @second.protect
    def second_payment(recipient, amount):
        return "ok"

    second_payment("vendor_b", Decimal("10"))
    assert second.daily_spent == Decimal("20")


def test_sqlite_policy_signature_migrates_legacy_recipient_order(tmp_path):
    import json
    import sqlite3

    path = tmp_path / "legacy-policy-order.sqlite3"
    policy = AgentSecurityPolicy(
        max_single_tx_usd=Decimal("100"),
        max_daily_spend_usd=Decimal("100"),
        max_tx_per_minute=10,
        approved_recipients=("vendor_b", "vendor_a"),
    )
    first = FinGuardrail(policy, store=SQLiteStore(path), namespace="legacy-policy")

    @first.protect
    def first_payment(recipient, amount):
        return "ok"

    first_payment("vendor_b", Decimal("10"))

    # This is the exact 0.3.x serialization: recipient order was preserved.
    legacy_signature = json.dumps(
        {
            "max_single_tx_usd": "100",
            "max_daily_spend_usd": "100",
            "max_tx_per_minute": 10,
            "approved_recipients": ["vendor_b", "vendor_a"],
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    connection = sqlite3.connect(path)
    connection.execute(
        "UPDATE namespace_policies SET policy_signature = ? "
        "WHERE namespace = ?",
        (legacy_signature, "legacy-policy"),
    )
    connection.commit()
    connection.close()

    upgraded = FinGuardrail(
        policy, store=SQLiteStore(path), namespace="legacy-policy"
    )

    @upgraded.protect
    def second_payment(recipient, amount):
        return "ok"

    assert second_payment("vendor_a", Decimal("10")) == "ok"
    assert upgraded.daily_spent == Decimal("20")

    connection = sqlite3.connect(path)
    try:
        stored = connection.execute(
            "SELECT policy_signature FROM namespace_policies "
            "WHERE namespace = ?",
            ("legacy-policy",),
        ).fetchone()[0]
    finally:
        connection.close()
    assert json.loads(stored)["approved_recipients"] == ["vendor_a", "vendor_b"]


def test_sqlite_reservation_uses_one_timestamp_for_utc_day(
    tmp_path, monkeypatch
):
    from datetime import datetime, timezone

    from finguardrail import storage as storage_module

    path = tmp_path / "utc-midnight.sqlite3"
    store = SQLiteStore(path)
    before_midnight = datetime(
        2026, 12, 31, 23, 59, 59, 900000, tzinfo=timezone.utc
    ).timestamp()
    monkeypatch.setattr(storage_module.time, "time", lambda: before_midnight)

    reservation_id, _ = store.reserve_with_id(
        "midnight", "5", None, "100", 10, "policy-v1"
    )
    record = store.list_reservations("midnight")[0]

    assert record["id"] == reservation_id
    assert record["created_at"] == before_midnight
    assert record["utc_day"] == "2026-12-31"

@pytest.mark.parametrize("amount", ["0", "-1", "NaN", "Infinity", "-Infinity"])
def test_sqlite_store_rejects_non_positive_or_non_finite_amounts(tmp_path, amount):
    store = SQLiteStore(tmp_path / "invalid-amount.sqlite3")
    with pytest.raises(ValueError, match="amount must be a finite positive"):
        store.reserve_with_id(
            "payments", amount, None, "100", 10, "policy-v1"
        )


@pytest.mark.parametrize(
    "max_daily_spend", ["0", "-1", "NaN", "Infinity", "-Infinity"]
)
def test_sqlite_store_rejects_invalid_daily_limits(tmp_path, max_daily_spend):
    store = SQLiteStore(tmp_path / "invalid-daily-limit.sqlite3")
    with pytest.raises(ValueError, match="max_daily_spend must be a finite positive"):
        store.reserve_with_id(
            "payments", "1", None, max_daily_spend, 10, "policy-v1"
        )


@pytest.mark.parametrize("rate_limit", [True, False, 0, -1, 1.5, "3"])
def test_sqlite_store_rejects_invalid_rate_limits(tmp_path, rate_limit):
    store = SQLiteStore(tmp_path / "invalid-rate-limit.sqlite3")
    with pytest.raises(
        ValueError, match="max_tx_per_minute must be a positive integer"
    ):
        store.reserve_with_id(
            "payments", "1", None, "100", rate_limit, "policy-v1"
        )


def test_sqlite_store_rejects_invalid_idempotency_key_and_policy_signature(tmp_path):
    store = SQLiteStore(tmp_path / "invalid-reservation-metadata.sqlite3")
    for key in ("", "   ", 123):
        with pytest.raises(ValueError, match="idempotency_key"):
            store.reserve_with_id(
                "payments", "1", key, "100", 10, "policy-v1"
            )
    for signature in ("", "   ", None):
        with pytest.raises(ValueError, match="policy_signature"):
            store.reserve_with_id(
                "payments", "1", None, "100", 10, signature
            )


def test_sqlite_store_rejects_empty_namespace_before_reserving(tmp_path):
    store = SQLiteStore(tmp_path / "invalid-namespace.sqlite3")
    with pytest.raises(ValueError, match="namespace must be a non-empty string"):
        store.reserve_with_id("", "1", None, "100", 10, "policy-v1")


def test_sqlite_opens_040_schema_compatible_database(tmp_path):
    """A manually constructed 0.4.0-schema fixture retains state in 0.5.0."""
    import hashlib
    import json
    import sqlite3
    from datetime import datetime, timezone

    path = str(tmp_path / "fin-guardrail-040.sqlite3")
    created_at = time.time()
    utc_day = datetime.fromtimestamp(created_at, timezone.utc).date().isoformat()
    key = "invoice-from-040"
    key_hash = hashlib.sha256(key.encode("utf-8")).hexdigest()
    policy_signature = json.dumps(
        {
            "max_single_tx_usd": "100",
            "max_daily_spend_usd": "100",
            "max_tx_per_minute": 100,
            "approved_recipients": ["vendor"],
        },
        sort_keys=True,
        separators=(",", ":"),
    )

    # Reconstruct the 0.4.0 tables, indexes, and lifecycle triggers from the
    # published source. This is a schema-compatible fixture, not a database
    # captured from an actual 0.4.0 installation. No 0.5.0 code initializes it.
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE namespace_policies (
            namespace TEXT PRIMARY KEY,
            policy_signature TEXT NOT NULL
        );
        CREATE TABLE reservations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            namespace TEXT NOT NULL,
            amount TEXT NOT NULL,
            created_at REAL NOT NULL,
            utc_day TEXT NOT NULL,
            idempotency_key TEXT,
            status TEXT NOT NULL DEFAULT 'pending'
        );
        CREATE TABLE idempotency_keys (
            namespace TEXT NOT NULL,
            key_hash TEXT NOT NULL,
            reservation_id INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY(namespace, key_hash)
        );
        CREATE TABLE audit_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            namespace TEXT NOT NULL,
            created_at REAL NOT NULL,
            event_type TEXT NOT NULL,
            outcome TEXT NOT NULL,
            reason_code TEXT,
            reservation_id INTEGER
        );
        CREATE INDEX idx_audit_events_namespace_time
            ON audit_events(namespace, id);
        CREATE UNIQUE INDEX idx_reservations_namespace_key
            ON reservations(namespace, idempotency_key)
            WHERE idempotency_key IS NOT NULL AND status != 'released';
        CREATE INDEX idx_reservations_namespace_day
            ON reservations(namespace, utc_day, status);
        CREATE INDEX idx_reservations_namespace_time
            ON reservations(namespace, created_at);
        CREATE INDEX idx_reservations_namespace_status
            ON reservations(namespace, status, id);
        CREATE TRIGGER trg_reservations_valid_status_insert
        BEFORE INSERT ON reservations
        WHEN NEW.status IS NULL OR NEW.status != 'pending'
        BEGIN
            SELECT RAISE(ABORT, 'new reservations must start pending');
        END;
        CREATE TRIGGER trg_reservations_valid_status_update
        BEFORE UPDATE OF status ON reservations
        WHEN NEW.status IS NULL
          OR NEW.status NOT IN ('pending', 'committed', 'uncertain', 'released')
          OR (
            NEW.status != OLD.status
            AND NOT (
                (OLD.status = 'pending'
                 AND NEW.status IN ('committed', 'uncertain', 'released'))
                OR
                (OLD.status = 'uncertain'
                 AND NEW.status IN ('committed', 'released'))
            )
          )
        BEGIN
            SELECT RAISE(ABORT, 'invalid reservation status transition');
        END;
        """
    )
    connection.execute(
        "INSERT INTO namespace_policies VALUES (?, ?)",
        ("default", policy_signature),
    )
    connection.execute(
        """
        INSERT INTO reservations
            (id, namespace, amount, created_at, utc_day, idempotency_key, status)
        VALUES (41, 'default', '12.50', ?, ?, ?, 'pending')
        """,
        (created_at, utc_day, key),
    )
    # The 0.4.0 lifecycle trigger requires creation as pending, then a valid
    # transition to committed, exactly as the production reservation flow does.
    connection.execute(
        "UPDATE reservations SET status = 'committed' WHERE id = 41"
    )
    connection.execute(
        "INSERT INTO idempotency_keys VALUES (?, ?, ?, ?)",
        ("default", key_hash, 41, created_at),
    )
    connection.execute(
        """
        INSERT INTO audit_events
            (id, namespace, created_at, event_type, outcome, reason_code,
             reservation_id)
        VALUES (17, 'default', ?, 'reservation.created', 'allowed', NULL, 41)
        """,
        (created_at,),
    )
    connection.commit()
    connection.close()

    # Opening this pre-existing 0.4.0-schema fixture with 0.5.0 must retain state.
    guard = FinGuardrail(make_policy(), store=SQLiteStore(path))
    assert guard.daily_spent == Decimal("12.50")
    reservation = guard.list_reservations()[0]
    assert reservation["id"] == 41
    assert reservation["amount"] == Decimal("12.50")
    assert reservation["idempotency_key"] == key
    assert reservation["status"] == "committed"
    assert guard.list_events()[0]["id"] == 17

    @guard.protect
    def pay(recipient, amount):
        return amount

    with pytest.raises(SecurityViolation, match="Duplicate"):
        pay("vendor", Decimal("1"), idempotency_key=key)
    assert pay("vendor", Decimal("2")) == Decimal("2")
    assert guard.daily_spent == Decimal("14.50")
