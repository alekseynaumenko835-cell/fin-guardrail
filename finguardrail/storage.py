"""Durable SQLite-backed reservation storage for FinGuardrail."""

import hashlib
import json
import math
import os
import sqlite3
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation


class SecurityViolation(Exception):
    """Raised when a financial action violates a configured security boundary.

    The stable code attribute is intended for application logic and monitoring.
    The human-readable message remains available through str(exception).
    """

    def __init__(self, message, code="security_policy_rejected"):
        super().__init__(message)
        self.code = code


class SQLiteStore:
    """Persistent reservation storage for processes on one host.

    Pending reservations are conservative holds. They count against the daily
    budget until explicitly reconciled. SQLite is not a distributed database.
    """

    VALID_STATUSES = ("pending", "committed", "uncertain", "released")
    ALLOWED_TRANSITIONS = {
        "committed": ("pending", "uncertain"),
        "uncertain": ("pending",),
        "released": ("pending", "uncertain"),
    }

    REQUIRED_TRIGGER_FRAGMENTS = {
        "trg_reservations_valid_status_insert": (
            "NEW.status IS NULL",
            "NEW.status != 'pending'",
            "RAISE(ABORT, 'new reservations must start pending')",
        ),
        "trg_reservations_valid_status_update": (
            "NEW.status IS NULL",
            "OLD.status = 'pending'",
            "NEW.status IN ('committed', 'uncertain', 'released')",
            "OLD.status = 'uncertain'",
            "NEW.status IN ('committed', 'released')",
            "RAISE(ABORT, 'invalid reservation status transition')",
        ),
    }

    def __init__(self, path, timeout=10.0):
        if not isinstance(path, (str, os.PathLike)) or not str(path).strip():
            raise ValueError("path must be a non-empty filesystem path")
        if str(path) == ":memory:":
            raise ValueError("SQLiteStore requires a file-backed database")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
            raise ValueError("timeout must be a finite positive number")
        try:
            normalized_timeout = float(timeout)
        except (OverflowError, TypeError, ValueError):
            raise ValueError("timeout must be a finite positive number")
        max_timeout = 2_147_483_647 / 1000
        if (
            not math.isfinite(normalized_timeout)
            or normalized_timeout <= 0
            or normalized_timeout > max_timeout
        ):
            raise ValueError(
                "timeout must be a finite positive number within SQLite's "
                "millisecond limit"
            )
        self.path = os.fspath(path)
        self.timeout = normalized_timeout
        parent = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(parent, exist_ok=True)
        connection = self._connect()
        try:
            # Serialize first-time schema creation and legacy migrations across
            # processes opening the same database concurrently.
            connection.execute("BEGIN IMMEDIATE")
            # A brand-new empty database may be initialized, and a complete
            # supported legacy schema may be migrated. Never reconstruct
            # missing FinGuardrail tables in an existing database: doing so could
            # silently discard reservations or idempotency history after
            # accidental deletion or an incomplete restore.
            existing_tables = {
                row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            }
            existing_reservation_columns = (
                {
                    row[1] for row in connection.execute(
                        "PRAGMA table_info(reservations)"
                    ).fetchall()
                }
                if "reservations" in existing_tables else set()
            )
            required_tables = {
                "namespace_policies", "reservations",
                "idempotency_keys", "audit_events",
            }

            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS namespace_policies (
                    namespace TEXT PRIMARY KEY,
                    policy_signature TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS reservations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    namespace TEXT NOT NULL,
                    amount TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    utc_day TEXT NOT NULL,
                    idempotency_key TEXT,
                    status TEXT NOT NULL DEFAULT 'pending'
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS idempotency_keys (
                    namespace TEXT NOT NULL,
                    key_hash TEXT NOT NULL,
                    reservation_id INTEGER NOT NULL,
                    created_at REAL NOT NULL,
                    PRIMARY KEY(namespace, key_hash)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    namespace TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    event_type TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    reason_code TEXT,
                    reservation_id INTEGER
                )
                """
            )
            # Reject unknown or partially initialized schemas before running
            # migrations or accepting reservations. The only supported legacy
            # omission is reservations.status, which is added below.
            required_columns = {
                "namespace_policies": {"namespace", "policy_signature"},
                "reservations": {
                    "id", "namespace", "amount", "created_at", "utc_day",
                    "idempotency_key",
                },
                "idempotency_keys": {
                    "namespace", "key_hash", "reservation_id", "created_at",
                },
                "audit_events": {
                    "id", "namespace", "created_at", "event_type", "outcome",
                    "reason_code", "reservation_id",
                },
            }
            for table, required in required_columns.items():
                actual = {
                    row[1]
                    for row in connection.execute(
                        "PRAGMA table_info(%s)" % table
                    ).fetchall()
                }
                missing = sorted(required - actual)
                if missing:
                    raise ValueError(
                        "Unsupported SQLite schema: table %s is missing required "
                        "columns: %s" % (table, ", ".join(missing))
                    )

            # The supported pre-status legacy format may contain just the
            # reservations table, or namespace_policies plus reservations.
            # All other partial schemas fail closed after column validation,
            # so malformed single-table schemas retain their precise error.
            legacy_schema = (
                "reservations" in existing_tables
                and existing_tables.issubset(
                    {"namespace_policies", "reservations"}
                )
                and {
                    "id", "namespace", "amount", "created_at",
                    "utc_day", "idempotency_key",
                }.issubset(existing_reservation_columns)
                and "status" not in existing_reservation_columns
            )
            if (
                existing_tables
                and not required_tables.issubset(existing_tables)
                and not legacy_schema
            ):
                missing_tables = sorted(required_tables - existing_tables)
                raise ValueError(
                    "Unsupported SQLite schema: existing database is missing "
                    "required FinGuardrail tables: %s" % ", ".join(missing_tables)
                )

            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_audit_events_namespace_time
                ON audit_events(namespace, id)
                """
            )
            columns = {
                row[1] for row in connection.execute(
                    "PRAGMA table_info(reservations)"
                ).fetchall()
            }
            # Existing 0.3.x reservations are treated as committed so an
            # upgrade never silently gives back previously reserved budget.
            if "status" not in columns:
                connection.execute(
                    "ALTER TABLE reservations ADD COLUMN status TEXT NOT NULL "
                    "DEFAULT 'committed'"
                )

            invalid_status = connection.execute(
                """
                SELECT id, status FROM reservations
                WHERE status IS NULL
                   OR status NOT IN ('pending', 'committed', 'uncertain', 'released')
                LIMIT 1
                """
            ).fetchone()
            if invalid_status is not None:
                raise ValueError(
                    "Unsupported SQLite data: reservation %s has invalid status %r"
                    % (invalid_status[0], invalid_status[1])
                )

            connection.execute("DROP INDEX IF EXISTS idx_reservations_namespace_key")
            connection.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_reservations_namespace_key
                ON reservations(namespace, idempotency_key)
                WHERE idempotency_key IS NOT NULL AND status != 'released'
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_reservations_namespace_day
                ON reservations(namespace, utc_day, status)
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_reservations_namespace_time
                ON reservations(namespace, created_at)
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_reservations_namespace_status
                ON reservations(namespace, status, id)
                """
            )

            # Enforce the reservation lifecycle in SQLite as well as in Python.
            # A caller with a SQL connection must not be able to rewrite a
            # terminal reservation or invent an unknown status.
            connection.execute(
                "DROP TRIGGER IF EXISTS trg_reservations_valid_status_insert"
            )
            connection.execute(
                """
                CREATE TRIGGER trg_reservations_valid_status_insert
                BEFORE INSERT ON reservations
                WHEN NEW.status IS NULL OR NEW.status != 'pending'
                BEGIN
                    SELECT RAISE(ABORT, 'new reservations must start pending');
                END
                """
            )
            connection.execute(
                "DROP TRIGGER IF EXISTS trg_reservations_valid_status_update"
            )
            connection.execute(
                """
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
                END
                """
            )
            # Migrate active historical keys into a compact permanent ledger.
            # This prevents a pruned reservation row from making a key reusable.
            legacy_keys = connection.execute(
                """
                SELECT namespace, idempotency_key, id, created_at
                FROM reservations
                WHERE idempotency_key IS NOT NULL AND status != 'released'
                """
            ).fetchall()
            for key_namespace, key_value, reservation_id, created_at in legacy_keys:
                key_hash = hashlib.sha256(key_value.encode("utf-8")).hexdigest()
                connection.execute(
                    """
                    INSERT OR IGNORE INTO idempotency_keys
                        (namespace, key_hash, reservation_id, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (key_namespace, key_hash, reservation_id, created_at),
                )
            connection.commit()
        finally:
            if connection.in_transaction:
                connection.rollback()
            connection.close()

    @staticmethod
    def _policy_signatures_match(existing, requested):
        """Compare policy signatures while tolerating 0.3.x recipient ordering.

        The approved-recipient collection is a set for policy purposes. Older
        releases serialized its tuple order; newer releases serialize a sorted
        list. No other policy field or recipient value may differ.
        """
        try:
            old_policy = json.loads(existing)
            new_policy = json.loads(requested)
        except (TypeError, ValueError):
            return False
        expected_fields = {
            "max_single_tx_usd",
            "max_daily_spend_usd",
            "max_tx_per_minute",
            "approved_recipients",
        }
        if (
            not isinstance(old_policy, dict)
            or not isinstance(new_policy, dict)
            or set(old_policy) != expected_fields
            or set(new_policy) != expected_fields
        ):
            return False
        old_recipients = old_policy["approved_recipients"]
        new_recipients = new_policy["approved_recipients"]
        if (
            not isinstance(old_recipients, list)
            or not isinstance(new_recipients, list)
            or any(not isinstance(item, str) for item in old_recipients)
            or any(not isinstance(item, str) for item in new_recipients)
        ):
            return False
        return (
            sorted(old_recipients) == sorted(new_recipients)
            and all(
                old_policy[field] == new_policy[field]
                for field in expected_fields - {"approved_recipients"}
            )
        )

    def _connect(self):
        connection = sqlite3.connect(
            self.path, timeout=self.timeout, isolation_level=None
        )
        connection.execute("PRAGMA busy_timeout = %d" % int(self.timeout * 1000))
        return connection

    @staticmethod
    def _reservation_dict(row):
        return {
            "id": row[0],
            "amount": Decimal(row[1]),
            "created_at": row[2],
            "utc_day": row[3],
            "idempotency_key": row[4],
            "status": row[5],
        }

    def reserve_with_id(self, namespace, amount, idempotency_key,
                        max_daily_spend, max_tx_per_minute, policy_signature):
        """Create a pending reservation atomically and return (id, daily_spent)."""
        if not isinstance(namespace, str) or not namespace.strip():
            raise ValueError("namespace must be a non-empty string")
        try:
            value = Decimal(str(amount))
            daily_limit = Decimal(str(max_daily_spend))
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError("amount and max_daily_spend must be valid Decimals")
        if not value.is_finite() or value <= 0:
            raise ValueError("amount must be a finite positive Decimal")
        if not daily_limit.is_finite() or daily_limit <= 0:
            raise ValueError("max_daily_spend must be a finite positive Decimal")
        if (
            not isinstance(max_tx_per_minute, int)
            or isinstance(max_tx_per_minute, bool)
            or max_tx_per_minute <= 0
        ):
            raise ValueError("max_tx_per_minute must be a positive integer")
        if idempotency_key is not None and (
            not isinstance(idempotency_key, str) or not idempotency_key.strip()
        ):
            raise ValueError("idempotency_key must be a non-empty string or None")
        if not isinstance(policy_signature, str) or not policy_signature.strip():
            raise ValueError("policy_signature must be a non-empty string")

        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            # Timestamp after acquiring the write lock so lock waits cannot
            # make the rate-window or UTC-day decision use stale time.
            now = time.time()
            # Derive both fields from one clock reading so a request that
            # straddles UTC midnight cannot get a mismatched timestamp/day.
            utc_day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()

            configured = connection.execute(
                "SELECT policy_signature FROM namespace_policies WHERE namespace = ?",
                (namespace,),
            ).fetchone()
            if configured is None:
                connection.execute(
                    "INSERT INTO namespace_policies(namespace, policy_signature) "
                    "VALUES (?, ?)",
                    (namespace, policy_signature),
                )
            elif configured[0] != policy_signature:
                if not self._policy_signatures_match(
                    configured[0], policy_signature
                ):
                    raise SecurityViolation(
                        "Policy mismatch for SQLite namespace; use identical limits "
                        "and recipients",
                        code="policy_mismatch",
                    )
                # 0.3.x stored approved recipients in caller-supplied order.
                # Canonicalize that legacy signature once the equivalent
                # policy is used, so an upgrade does not reject the old ledger.
                connection.execute(
                    "UPDATE namespace_policies SET policy_signature = ? "
                    "WHERE namespace = ?",
                    (policy_signature, namespace),
                )

            key_hash = None
            if idempotency_key is not None:
                key_hash = hashlib.sha256(
                    idempotency_key.encode("utf-8")
                ).hexdigest()
                duplicate = connection.execute(
                    """
                    SELECT 1 FROM idempotency_keys
                    WHERE namespace = ? AND key_hash = ?
                    LIMIT 1
                    """,
                    (namespace, key_hash),
                ).fetchone()
                if duplicate:
                    raise SecurityViolation(
                        "Duplicate idempotency_key",
                        code="duplicate_idempotency_key",
                    )

            rows = connection.execute(
                """
                SELECT amount FROM reservations
                WHERE namespace = ? AND utc_day = ? AND status != 'released'
                """,
                (namespace, utc_day),
            ).fetchall()
            spent = sum((Decimal(row[0]) for row in rows), Decimal("0"))
            if spent + value > daily_limit:
                raise SecurityViolation(
                    "Daily spending limit exceeded",
                    code="daily_budget_exceeded",
                )

            row = connection.execute(
                """
                SELECT COUNT(*) FROM reservations
                WHERE namespace = ? AND created_at > ?
                """,
                (namespace, now - 60.0),
            ).fetchone()
            if row[0] >= max_tx_per_minute:
                raise SecurityViolation(
                    "Rate limit exceeded",
                    code="velocity_limit_exceeded",
                )

            cursor = connection.execute(
                """
                INSERT INTO reservations
                    (namespace, amount, created_at, utc_day, idempotency_key, status)
                VALUES (?, ?, ?, ?, ?, 'pending')
                """,
                (namespace, str(value), now, utc_day, idempotency_key),
            )
            reservation_id = cursor.lastrowid
            if key_hash is not None:
                connection.execute(
                    """
                    INSERT INTO idempotency_keys
                        (namespace, key_hash, reservation_id, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (namespace, key_hash, reservation_id, now),
                )
            connection.execute(
                """
                INSERT INTO audit_events
                    (namespace, created_at, event_type, outcome, reason_code,
                     reservation_id)
                VALUES (?, ?, 'reservation.created', 'allowed', NULL, ?)
                """,
                (namespace, now, reservation_id),
            )
            connection.commit()
            return reservation_id, spent + value
        finally:
            if connection.in_transaction:
                connection.rollback()
            connection.close()

    def reserve(self, namespace, amount, idempotency_key,
                max_daily_spend, max_tx_per_minute, policy_signature):
        """Backward-compatible reservation call returning current daily spend."""
        reservation_id, daily_spent = self.reserve_with_id(
            namespace, amount, idempotency_key, max_daily_spend,
            max_tx_per_minute, policy_signature,
        )
        self.set_status(namespace, reservation_id, "committed")
        return daily_spent

    def set_status(self, namespace, reservation_id, status):
        """Atomically apply a permitted reservation state transition.

        Callers cannot supply the source states: the transition graph is an
        invariant owned by the storage layer.
        """
        if status not in self.ALLOWED_TRANSITIONS:
            raise ValueError("Invalid reservation transition target")
        allowed_from = self.ALLOWED_TRANSITIONS[status]
        placeholders = ",".join("?" for _ in allowed_from)
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            previous = connection.execute(
                """
                SELECT id, amount, created_at, utc_day, idempotency_key, status
                FROM reservations WHERE namespace = ? AND id = ?
                """,
                (namespace, reservation_id),
            ).fetchone()
            if previous is not None and previous[5] == status and status in (
                "committed", "released"
            ):
                # A repeated identical reconciliation is idempotent: do not
                # change budget/key state or append a duplicate audit event.
                connection.commit()
                return self._reservation_dict(previous)
            cursor = connection.execute(
                """
                UPDATE reservations SET status = ?
                WHERE namespace = ? AND id = ? AND status IN (""" + placeholders + ")",
                (status, namespace, reservation_id) + allowed_from,
            )
            if cursor.rowcount != 1:
                raise SecurityViolation(
                    "Reservation not found or no longer in a reconcilable state",
                    code="reservation_state_conflict",
                )
            row = connection.execute(
                """
                SELECT id, amount, created_at, utc_day, idempotency_key, status
                FROM reservations WHERE namespace = ? AND id = ?
                """,
                (namespace, reservation_id),
            ).fetchone()
            if status == "released" and row[4] is not None:
                key_hash = hashlib.sha256(row[4].encode("utf-8")).hexdigest()
                connection.execute(
                    """
                    DELETE FROM idempotency_keys
                    WHERE namespace = ? AND key_hash = ? AND reservation_id = ?
                    """,
                    (namespace, key_hash, reservation_id),
                )
            connection.execute(
                """
                INSERT INTO audit_events
                    (namespace, created_at, event_type, outcome, reason_code,
                     reservation_id)
                VALUES (?, ?, 'reservation.status_changed', ?, ?, ?)
                """,
                (
                    namespace, time.time(), status,
                    (
                        "wrapped_call_raised" if status == "uncertain"
                        else "wrapped_call_returned" if status == "committed"
                        and previous[5] == "pending"
                        else "operator_reconciliation"
                    ),
                    reservation_id,
                ),
            )
            connection.commit()
            return self._reservation_dict(row)
        finally:
            if connection.in_transaction:
                connection.rollback()
            connection.close()

    def list_reservations(self, namespace, status=None, limit=100):
        """Return the newest reservation records for a namespace."""
        if status is not None and status not in self.VALID_STATUSES:
            raise ValueError("Invalid reservation status")
        if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or not 1 <= limit <= 1000
        ):
            raise ValueError("limit must be an integer between 1 and 1000")
        connection = self._connect()
        try:
            if status is None:
                rows = connection.execute(
                    """
                    SELECT id, amount, created_at, utc_day, idempotency_key, status
                    FROM reservations WHERE namespace = ?
                    ORDER BY id DESC LIMIT ?
                    """,
                    (namespace, limit),
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT id, amount, created_at, utc_day, idempotency_key, status
                    FROM reservations WHERE namespace = ? AND status = ?
                    ORDER BY id DESC LIMIT ?
                    """,
                    (namespace, status, limit),
                ).fetchall()
            return [self._reservation_dict(row) for row in rows]
        finally:
            connection.close()

    def prune_reservations(self, namespace, older_than_days=90, dry_run=True):
        """Prune old terminal history while preserving permanent key tombstones.

        Pending and uncertain rows are never eligible. Committed rows with
        idempotency keys may be deleted from the history table, but their
        SHA-256 key tombstones remain to prevent duplicate execution forever.
        Released rows are also eligible; their key tombstones were removed
        when they were released.

        dry_run=True reports the number of eligible rows without deleting them.
        """
        if (not isinstance(older_than_days, int)
                or isinstance(older_than_days, bool)
                or older_than_days < 1):
            raise ValueError("older_than_days must be a positive integer")
        if not isinstance(dry_run, bool):
            raise ValueError("dry_run must be a bool")
        cutoff = time.time() - older_than_days * 86400
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            count = connection.execute(
                """
                SELECT COUNT(*) FROM reservations
                WHERE namespace = ?
                  AND status IN ('committed', 'released')
                  AND created_at < ?
                """,
                (namespace, cutoff),
            ).fetchone()[0]
            if not dry_run:
                connection.execute(
                    """
                    DELETE FROM reservations
                    WHERE namespace = ?
                      AND status IN ('committed', 'released')
                      AND created_at < ?
                    """,
                    (namespace, cutoff),
                )
            connection.commit()
            return {"eligible": count, "deleted": 0 if dry_run else count,
                    "dry_run": dry_run}
        finally:
            if connection.in_transaction:
                connection.rollback()
            connection.close()

    def prune_events(self, namespace, older_than_days=365, dry_run=True):
        """Prune old audit events explicitly; preview is the default."""
        if (not isinstance(older_than_days, int)
                or isinstance(older_than_days, bool)
                or older_than_days < 1):
            raise ValueError("older_than_days must be a positive integer")
        if not isinstance(dry_run, bool):
            raise ValueError("dry_run must be a bool")
        cutoff = time.time() - older_than_days * 86400
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            count = connection.execute(
                """
                SELECT COUNT(*) FROM audit_events
                WHERE namespace = ? AND created_at < ?
                """,
                (namespace, cutoff),
            ).fetchone()[0]
            if not dry_run:
                connection.execute(
                    """
                    DELETE FROM audit_events
                    WHERE namespace = ? AND created_at < ?
                    """,
                    (namespace, cutoff),
                )
            connection.commit()
            return {
                "eligible": count,
                "deleted": 0 if dry_run else count,
                "dry_run": dry_run,
            }
        finally:
            if connection.in_transaction:
                connection.rollback()
            connection.close()

    def compact_database(self, dry_run=True):
        """Report reclaimable SQLite space or compact the database with VACUUM.

        dry_run=True is read-only and reports free pages plus an estimated
        reclaimable byte count. With dry_run=False, VACUUM rebuilds the
        database file and reclaims unused pages. It requires an exclusive
        database lock and may wait up to the configured connection timeout
        for other readers/writers. Schedule compaction during low traffic.
        """
        if not isinstance(dry_run, bool):
            raise ValueError("dry_run must be a bool")

        connection = self._connect()
        try:
            page_size = connection.execute("PRAGMA page_size").fetchone()[0]
            page_count = connection.execute("PRAGMA page_count").fetchone()[0]
            freelist_count = connection.execute(
                "PRAGMA freelist_count"
            ).fetchone()[0]
            before_bytes = os.path.getsize(self.path)
            estimated_reclaimable = freelist_count * page_size

            if dry_run:
                return {
                    "dry_run": True,
                    "file_bytes_before": before_bytes,
                    "file_bytes_after": before_bytes,
                    "page_size": page_size,
                    "page_count_before": page_count,
                    "free_pages_before": freelist_count,
                    "estimated_reclaimable_bytes": estimated_reclaimable,
                    "reclaimed_bytes": 0,
                }

            # VACUUM must run outside an explicit transaction. The connection
            # is in autocommit mode; SQLite obtains the required database lock.
            connection.execute("VACUUM")
            connection.execute("PRAGMA optimize")

            after_page_count = connection.execute(
                "PRAGMA page_count"
            ).fetchone()[0]
            after_bytes = os.path.getsize(self.path)
            after_free_pages = connection.execute(
                "PRAGMA freelist_count"
            ).fetchone()[0]
            return {
                "dry_run": False,
                "file_bytes_before": before_bytes,
                "file_bytes_after": after_bytes,
                "page_size": page_size,
                "page_count_before": page_count,
                "page_count_after": after_page_count,
                "free_pages_before": freelist_count,
                "free_pages_after": after_free_pages,
                "estimated_reclaimable_bytes": estimated_reclaimable,
                "reclaimed_bytes": max(0, before_bytes - after_bytes),
            }
        finally:
            connection.close()

    def record_event(self, namespace, event_type, outcome, reason_code=None,
                     reservation_id=None):
        """Persist a minimal audit event without raw financial or identity data."""
        if not isinstance(namespace, str) or not namespace.strip():
            raise ValueError("namespace must be a non-empty string")
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError("event_type must be a non-empty string")
        if not isinstance(outcome, str) or not outcome.strip():
            raise ValueError("outcome must be a non-empty string")
        if reason_code is not None and not isinstance(reason_code, str):
            raise ValueError("reason_code must be a string or None")
        connection = self._connect()
        try:
            cursor = connection.execute(
                """
                INSERT INTO audit_events
                    (namespace, created_at, event_type, outcome, reason_code,
                     reservation_id)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    namespace, time.time(), event_type, outcome,
                    reason_code, reservation_id,
                ),
            )
            return cursor.lastrowid
        finally:
            connection.close()

    def list_events(self, namespace, event_type=None, outcome=None, limit=100,
                    reason_code=None, reservation_id=None):
        """Return newest namespace audit events with optional filters."""
        if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or not 1 <= limit <= 1000
        ):
            raise ValueError("limit must be an integer between 1 and 1000")
        if reservation_id is not None and (
            not isinstance(reservation_id, int)
            or isinstance(reservation_id, bool)
            or reservation_id <= 0
        ):
            raise ValueError("reservation_id must be a positive integer or None")
        clauses = ["namespace = ?"]
        values = [namespace]
        if event_type is not None:
            clauses.append("event_type = ?")
            values.append(event_type)
        if outcome is not None:
            clauses.append("outcome = ?")
            values.append(outcome)
        if reason_code is not None:
            clauses.append("reason_code = ?")
            values.append(reason_code)
        if reservation_id is not None:
            clauses.append("reservation_id = ?")
            values.append(reservation_id)
        values.append(limit)
        connection = self._connect()
        try:
            rows = connection.execute(
                """
                SELECT id, created_at, event_type, outcome, reason_code, reservation_id
                FROM audit_events WHERE %s ORDER BY id DESC LIMIT ?
                """ % " AND ".join(clauses),
                tuple(values),
            ).fetchall()
            return [
                {
                    "id": row[0],
                    "created_at": row[1],
                    "event_type": row[2],
                    "outcome": row[3],
                    "reason_code": row[4],
                    "reservation_id": row[5],
                }
                for row in rows
            ]
        finally:
            connection.close()

    def daily_spent(self, namespace):
        """Return active reservations for the current UTC day."""
        utc_day = datetime.now(timezone.utc).date().isoformat()
        connection = self._connect()
        try:
            rows = connection.execute(
                """
                SELECT amount FROM reservations
                WHERE namespace = ? AND utc_day = ? AND status != 'released'
                """,
                (namespace, utc_day),
            ).fetchall()
            return sum((Decimal(row[0]) for row in rows), Decimal("0"))
        finally:
            connection.close()


__all__ = ["SQLiteStore", "SecurityViolation"]
