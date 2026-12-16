import json
import sqlite3

import pytest

from finguardrail.cli import main
from finguardrail.storage import SecurityViolation, SQLiteStore


def _make_db(path):
    store = SQLiteStore(path)
    store.reserve_with_id(
        "payments", "12.50", "private-idempotency-key",
        "100", 10, "policy-v1",
    )
    return store


def test_cli_lists_reservations_without_exposing_idempotency_key(tmp_path, capsys):
    path = tmp_path / "ledger.sqlite3"
    _make_db(path)

    assert main([
        "reservations", "--db", str(path), "--namespace", "payments"
    ]) == 0
    output = capsys.readouterr().out
    records = json.loads(output)

    assert len(records) == 1
    assert records[0]["amount"] == "12.50"
    assert records[0]["idempotency_key_present"] is True
    assert "private-idempotency-key" not in output


def test_cli_filters_events_by_reason_code(tmp_path, capsys):
    path = tmp_path / "ledger.sqlite3"
    store = _make_db(path)
    store.record_event(
        "payments", "decision.blocked", "blocked", "daily_budget_exceeded"
    )

    assert main([
        "events", "--db", str(path), "--namespace", "payments",
        "--reason-code", "daily_budget_exceeded",
    ]) == 0
    records = json.loads(capsys.readouterr().out)
    assert len(records) == 1
    assert records[0]["reason_code"] == "daily_budget_exceeded"


def test_cli_filters_events_by_reservation_id(tmp_path, capsys):
    path = tmp_path / "ledger.sqlite3"
    store = _make_db(path)
    reservation_id = store.list_reservations("payments")[0]["id"]
    store.record_event(
        "payments", "reservation.status_changed", "committed",
        "wrapped_call_returned", reservation_id,
    )
    store.record_event(
        "payments", "reservation.status_changed", "committed",
        "wrapped_call_returned", reservation_id + 100,
    )

    assert main([
        "events", "--db", str(path), "--namespace", "payments",
        "--reservation-id", str(reservation_id),
    ]) == 0
    records = json.loads(capsys.readouterr().out)
    assert records
    assert {record["reservation_id"] for record in records} == {reservation_id}


def test_cli_reconciles_only_pending_or_uncertain_records(tmp_path, capsys):
    path = tmp_path / "ledger.sqlite3"
    store = _make_db(path)
    reservation_id = store.list_reservations("payments")[0]["id"]

    assert main([
        "reconcile", "--db", str(path), "--namespace", "payments",
        str(reservation_id), "--outcome", "succeeded",
    ]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "committed"

    assert main([
        "reconcile", "--db", str(path), "--namespace", "payments",
        str(reservation_id), "--outcome", "not_executed",
    ]) != 0


def test_cli_doctor_is_read_only_and_checks_database(tmp_path, capsys):
    path = tmp_path / "ledger.sqlite3"
    _make_db(path)
    before = path.stat().st_mtime_ns

    assert main(["doctor", "--db", str(path)]) == 0
    result = json.loads(capsys.readouterr().out)

    assert result["ok"] is True
    assert result["integrity_check"] == "ok"
    assert path.stat().st_mtime_ns == before


def test_cli_does_not_create_database_for_a_typo(tmp_path, capsys):
    path = tmp_path / "missing.sqlite3"
    assert main(["doctor", "--db", str(path)]) == 2
    assert not path.exists()
    assert "does not exist" in capsys.readouterr().err


def test_cli_doctor_reports_corrupt_database_schema(tmp_path, capsys):
    path = tmp_path / "unrelated.sqlite3"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE unrelated (id INTEGER)")
    connection.commit()
    connection.close()

    assert main(["doctor", "--db", str(path)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] is False
    assert "reservations" in result["missing_tables"]


@pytest.mark.parametrize("limit", ["0", "-1", "1001", "1.5", "nope"])
def test_cli_rejects_invalid_limits_before_opening_database(limit, tmp_path):
    with pytest.raises(SystemExit) as exc:
        main([
            "events", "--db", str(tmp_path / "not-created.sqlite3"),
            "--limit", limit,
        ])
    assert exc.value.code == 2
    assert not (tmp_path / "not-created.sqlite3").exists()


def test_cli_rejects_blank_namespace_before_opening_database(tmp_path):
    with pytest.raises(SystemExit) as exc:
        main([
            "reservations", "--db", str(tmp_path / "not-created.sqlite3"),
            "--namespace", "   ",
        ])
    assert exc.value.code == 2
    assert not (tmp_path / "not-created.sqlite3").exists()


def test_cli_rejects_database_with_required_tables_but_no_triggers(
    tmp_path, capsys
):
    path = tmp_path / "incomplete.sqlite3"
    connection = sqlite3.connect(path)
    for table in (
        "namespace_policies", "reservations", "idempotency_keys", "audit_events"
    ):
        connection.execute("CREATE TABLE %s (id INTEGER)" % table)
    connection.commit()
    connection.close()

    assert main(["events", "--db", str(path)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] is False
    assert result["required_tables_present"] is True
    assert result["required_columns_valid"] is False
    assert set(result["missing_columns"]) == {
        "namespace_policies", "reservations", "idempotency_keys", "audit_events"
    }
    assert result["required_triggers_valid"] is False
    assert len(result["missing_triggers"]) == 2


def test_cli_doctor_detects_missing_columns_in_named_tables(tmp_path, capsys):
    path = tmp_path / "missing-columns.sqlite3"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE namespace_policies (
            namespace TEXT PRIMARY KEY, policy_signature TEXT NOT NULL
        );
        CREATE TABLE reservations (
            id INTEGER PRIMARY KEY, namespace TEXT, amount TEXT,
            created_at REAL, utc_day TEXT, idempotency_key TEXT
        );
        CREATE TABLE idempotency_keys (
            namespace TEXT, key_hash TEXT, reservation_id INTEGER,
            created_at REAL
        );
        CREATE TABLE audit_events (
            id INTEGER PRIMARY KEY, namespace TEXT, created_at REAL,
            event_type TEXT, outcome TEXT, reason_code TEXT,
            reservation_id INTEGER
        );
        """
    )
    connection.commit()
    connection.close()

    assert main(["doctor", "--db", str(path)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["required_tables_present"] is True
    assert result["required_columns_valid"] is False
    assert result["missing_columns"] == {"reservations": ["status"]}


def test_cli_migrates_a_known_legacy_database_before_listing(tmp_path, capsys):
    path = tmp_path / "legacy.sqlite3"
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
        CREATE UNIQUE INDEX idx_reservations_namespace_key
        ON reservations(namespace, idempotency_key)
        WHERE idempotency_key IS NOT NULL;
        INSERT INTO namespace_policies(namespace, policy_signature)
        VALUES ('payments', 'legacy-policy');
        INSERT INTO reservations(
            namespace, amount, created_at, utc_day, idempotency_key
        ) VALUES ('payments', '7.25', 1700000000, '2023-11-14', 'legacy-key');
        """
    )
    connection.commit()
    connection.close()

    assert main([
        "reservations", "--db", str(path), "--namespace", "payments"
    ]) == 0
    records = json.loads(capsys.readouterr().out)

    assert len(records) == 1
    assert records[0]["amount"] == "7.25"
    assert records[0]["status"] == "committed"
    assert records[0]["idempotency_key_present"] is True

    migrated = SQLiteStore(path)
    with pytest.raises(SecurityViolation, match="Duplicate idempotency_key"):
        migrated.reserve_with_id(
            "payments", "1", "legacy-key", "100", 10, "legacy-policy"
        )



def test_cli_doctor_detects_invalid_persisted_reservation_status(
    tmp_path, capsys
):
    path = tmp_path / "invalid-status.sqlite3"
    _make_db(path)
    connection = sqlite3.connect(path)
    connection.execute(
        "DROP TRIGGER trg_reservations_valid_status_update"
    )
    connection.execute(
        "UPDATE reservations SET status = 'mystery' WHERE namespace = 'payments'"
    )
    connection.commit()
    connection.close()

    assert main(["doctor", "--db", str(path)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] is False
    assert result["invalid_reservation_statuses"] == [
        {"id": 1, "status": "mystery"}
    ]


def test_cli_doctor_detects_null_persisted_reservation_status(
    tmp_path, capsys
):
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
        VALUES (1, 'payments', '5', 1.0, '2026-12-15', NULL);
        """
    )
    connection.commit()
    connection.close()

    assert main(["doctor", "--db", str(path)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["invalid_reservation_statuses"] == [
        {"id": 1, "status": None}
    ]

def test_cli_doctor_detects_missing_or_replaced_lifecycle_triggers(
    tmp_path, capsys
):
    path = tmp_path / "ledger.sqlite3"
    _make_db(path)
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

    assert main(["doctor", "--db", str(path)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] is False
    assert result["required_triggers_valid"] is False
    assert result["invalid_triggers"] == [
        "trg_reservations_valid_status_update"
    ]
