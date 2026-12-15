import json
import sqlite3

import pytest

from finguard.cli import main
from finguard.storage import SQLiteStore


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


def test_cli_reports_database_operation_errors_cleanly(tmp_path, capsys):
    path = tmp_path / "incomplete.sqlite3"
    connection = sqlite3.connect(path)
    for table in (
        "namespace_policies", "reservations", "idempotency_keys", "audit_events"
    ):
        connection.execute("CREATE TABLE %s (id INTEGER)" % table)
    connection.commit()
    connection.close()

    assert main(["events", "--db", str(path)]) == 1
    assert "database operation failed" in capsys.readouterr().err
