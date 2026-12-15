"""Command-line tools for inspecting and reconciling a FinGuard SQLite ledger."""

import argparse
import json
import sqlite3
import sys
from decimal import Decimal
from pathlib import Path

from .storage import SecurityViolation, SQLiteStore


def _parser():
    parser = argparse.ArgumentParser(
        prog="finguard",
        description="Inspect and safely reconcile a local FinGuard SQLite ledger.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    for name in ("reservations", "events", "reconcile", "doctor"):
        command = commands.add_parser(name)
        command.add_argument(
            "--db", required=True, help="Path to the FinGuard SQLite database"
        )
        command.add_argument("--namespace", default="default")

    reservations = commands.choices["reservations"]
    reservations.add_argument(
        "--status", choices=SQLiteStore.VALID_STATUSES, default=None
    )
    reservations.add_argument("--limit", type=int, default=100)

    events = commands.choices["events"]
    events.add_argument("--event-type", default=None)
    events.add_argument("--outcome", default=None)
    events.add_argument("--reason-code", default=None)
    events.add_argument("--limit", type=int, default=100)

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
    connection = sqlite3.connect(uri, uri=True)
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        required = {"reservations", "idempotency_keys", "audit_events"}
        missing = sorted(required - tables)
        result = {
            "database": str(path),
            "sqlite_version": sqlite3.sqlite_version,
            "integrity_check": integrity,
            "required_tables_present": not missing,
            "missing_tables": missing,
            "ok": integrity == "ok" and not missing,
        }
        return result
    finally:
        connection.close()


def main(argv=None):
    parser = _parser()
    args = parser.parse_args(argv)
    path = Path(args.db).expanduser()

    # Never let a typo silently create a fresh, empty ledger.
    if not path.is_file():
        print("Database file does not exist: %s" % path, file=sys.stderr)
        return 2

    if args.command == "doctor":
        result = _doctor(path)
        _print_json(result)
        return 0 if result["ok"] else 1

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
            limit=args.limit,
        )
        _print_json(records)
        return 0

    if args.command == "reconcile":
        target = "committed" if args.outcome == "succeeded" else "released"
        try:
            record = store.set_status(
                args.namespace,
                args.reservation_id,
                target,
                ("pending", "uncertain"),
            )
        except SecurityViolation as exc:
            print(str(exc), file=sys.stderr)
            return 1
        _print_json({
            "reservation_id": record["id"],
            "status": record["status"],
            "outcome": args.outcome,
        })
        return 0

    parser.error("unsupported command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
