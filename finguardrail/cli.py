"""Command-line tools for inspecting and reconciling a FinGuardrail SQLite ledger."""

import argparse
import json
import sqlite3
import sys
from decimal import Decimal
from pathlib import Path

from .storage import SecurityViolation, SQLiteStore


def _namespace(value):
    if not value.strip():
        raise argparse.ArgumentTypeError("namespace must not be empty")
    return value


def _bounded_limit(value):
    try:
        limit = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("limit must be an integer") from exc
    if not 1 <= limit <= 1000:
        raise argparse.ArgumentTypeError("limit must be between 1 and 1000")
    return limit


def _positive_id(value):
    try:
        reservation_id = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "reservation ID must be an integer"
        ) from exc
    if reservation_id <= 0:
        raise argparse.ArgumentTypeError("reservation ID must be positive")
    return reservation_id


def _parser():
    parser = argparse.ArgumentParser(
        prog="fin-guardrail",
        description="Inspect and safely reconcile a local FinGuardrail SQLite ledger.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    for name in ("reservations", "events", "reconcile", "doctor"):
        command = commands.add_parser(name)
        command.add_argument(
            "--db", required=True, help="Path to the FinGuardrail SQLite database"
        )
        command.add_argument(
            "--namespace", type=_namespace, default="default"
        )

    reservations = commands.choices["reservations"]
    reservations.add_argument(
        "--status", choices=SQLiteStore.VALID_STATUSES, default=None
    )
    reservations.add_argument("--limit", type=_bounded_limit, default=100)

    events = commands.choices["events"]
    events.add_argument("--event-type", default=None)
    events.add_argument("--outcome", default=None)
    events.add_argument("--reason-code", default=None)
    events.add_argument("--reservation-id", type=_positive_id, default=None)
    events.add_argument("--limit", type=_bounded_limit, default=100)

    reconcile = commands.choices["reconcile"]
    reconcile.add_argument("reservation_id", type=int)
    reconcile.add_argument(
        "--outcome", required=True, choices=("succeeded", "not_executed")
    )
    return parser


def _json_default(value):
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError("Unsupported JSON value: %s" % type(value).__name__)


def _print_json(value):
    print(json.dumps(value, indent=2, sort_keys=True, default=_json_default))


def _doctor(path):
    uri = path.resolve().as_uri() + "?mode=ro"
    try:
        connection = sqlite3.connect(uri, uri=True)
    except sqlite3.Error as exc:
        return {
            "database": str(path),
            "sqlite_version": sqlite3.sqlite_version,
            "integrity_check": "unavailable",
            "required_tables_present": False,
            "missing_tables": [],
            "error": str(exc),
            "ok": False,
        }
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        required = {
            "namespace_policies", "reservations", "idempotency_keys", "audit_events"
        }
        missing = sorted(required - tables)
        required_columns = {
            "namespace_policies": {"namespace", "policy_signature"},
            "reservations": {
                "id", "namespace", "amount", "created_at", "utc_day",
                "idempotency_key", "status",
            },
            "idempotency_keys": {
                "namespace", "key_hash", "reservation_id", "created_at",
            },
            "audit_events": {
                "id", "namespace", "created_at", "event_type", "outcome",
                "reason_code", "reservation_id",
            },
        }
        missing_columns = {}
        for table_name in sorted(required & tables):
            actual_columns = {
                row[1] for row in connection.execute(
                    "PRAGMA table_info(%s)" % table_name
                )
            }
            absent = sorted(required_columns[table_name] - actual_columns)
            if absent:
                missing_columns[table_name] = absent
        schema_valid = not missing_columns
        invalid_reservation_statuses = []
        if (
            "reservations" in tables
            and "status" in {
                row[1]
                for row in connection.execute("PRAGMA table_info(reservations)")
            }
        ):
            invalid_reservation_statuses = [
                {"id": row[0], "status": row[1]}
                for row in connection.execute(
                    """
                    SELECT id, status FROM reservations
                    WHERE status IS NULL OR status NOT IN (
                        'pending', 'committed', 'uncertain', 'released'
                    )
                    ORDER BY id LIMIT 10
                    """
                )
            ]
        triggers = {
            row[0]: row[1] or ""
            for row in connection.execute(
                "SELECT name, sql FROM sqlite_master WHERE type = 'trigger'"
            )
        }
        required_triggers = SQLiteStore.REQUIRED_TRIGGER_FRAGMENTS
        missing_triggers = sorted(set(required_triggers) - set(triggers))
        invalid_triggers = sorted(
            name
            for name, fragments in required_triggers.items()
            if name in triggers
            and not all(
                fragment in triggers[name] for fragment in fragments
            )
        )
        triggers_valid = not missing_triggers and not invalid_triggers
        return {
            "database": str(path),
            "sqlite_version": sqlite3.sqlite_version,
            "integrity_check": integrity,
            "required_tables_present": not missing,
            "missing_tables": missing,
            "required_columns_valid": schema_valid,
            "missing_columns": missing_columns,
            "invalid_reservation_statuses": invalid_reservation_statuses,
            "required_triggers_valid": triggers_valid,
            "missing_triggers": missing_triggers,
            "invalid_triggers": invalid_triggers,
            "ok": (
                integrity == "ok" and not missing and schema_valid
                and not invalid_reservation_statuses and triggers_valid
            ),
        }
    except sqlite3.Error as exc:
        return {
            "database": str(path),
            "sqlite_version": sqlite3.sqlite_version,
            "integrity_check": "error",
            "required_tables_present": False,
            "missing_tables": [],
            "error": str(exc),
            "ok": False,
        }
    finally:
        connection.close()


def _is_legacy_schema(path):
    """Recognize the known 0.3.x schema before allowing an automatic migration."""
    uri = path.resolve().as_uri() + "?mode=ro"
    try:
        connection = sqlite3.connect(uri, uri=True)
        try:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            if not {"namespace_policies", "reservations"}.issubset(tables):
                return False
            policy_columns = {
                row[1] for row in connection.execute(
                    "PRAGMA table_info(namespace_policies)"
                )
            }
            reservation_columns = {
                row[1] for row in connection.execute(
                    "PRAGMA table_info(reservations)"
                )
            }
            return (
                {"namespace", "policy_signature"}.issubset(policy_columns)
                and {
                    "id", "namespace", "amount", "created_at",
                    "utc_day", "idempotency_key",
                }.issubset(reservation_columns)
                and "status" not in reservation_columns
            )
        finally:
            connection.close()
    except sqlite3.Error:
        return False


def main(argv=None):
    parser = _parser()
    args = parser.parse_args(argv)
    path = Path(args.db).expanduser()

    # Never let a typo silently create a fresh, empty ledger.
    if not path.is_file():
        print("Database file does not exist: %s" % path, file=sys.stderr)
        return 2

    diagnostics = _doctor(path)
    if args.command == "doctor":
        _print_json(diagnostics)
        return 0 if diagnostics["ok"] else 1

    # A recognized 0.3.x ledger is safe to migrate using SQLiteStore's
    # transactional schema migration. Unknown/incomplete schemas are not.
    if not diagnostics["ok"] and _is_legacy_schema(path):
        try:
            SQLiteStore(path)
        except (sqlite3.Error, OSError, ValueError) as exc:
            print("FinGuardrail database migration failed: %s" % exc, file=sys.stderr)
            return 1
        diagnostics = _doctor(path)

    if not diagnostics["ok"]:
        _print_json(diagnostics)
        return 1

    try:
        store = SQLiteStore(path)
        if args.command == "reservations":
            records = store.list_reservations(
                args.namespace, status=args.status, limit=args.limit
            )
            # The CLI intentionally never prints raw idempotency keys.
            for record in records:
                key = record.pop("idempotency_key", None)
                record["idempotency_key_present"] = key is not None
            _print_json(records)
            return 0

        if args.command == "events":
            records = store.list_events(
                args.namespace,
                event_type=args.event_type,
                outcome=args.outcome,
                reason_code=args.reason_code,
                reservation_id=args.reservation_id,
                limit=args.limit,
            )
            _print_json(records)
            return 0

        if args.command == "reconcile":
            target = "committed" if args.outcome == "succeeded" else "released"
            record = store.set_status(
                args.namespace,
                args.reservation_id,
                target,
            )
            _print_json({
                "reservation_id": record["id"],
                "status": record["status"],
                "outcome": args.outcome,
            })
            return 0
    except SecurityViolation as exc:
        print("%s [%s]" % (str(exc), exc.code), file=sys.stderr)
        return 1
    except (sqlite3.Error, OSError, ValueError) as exc:
        print("FinGuardrail database operation failed: %s" % exc, file=sys.stderr)
        return 1

    parser.error("unsupported command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
