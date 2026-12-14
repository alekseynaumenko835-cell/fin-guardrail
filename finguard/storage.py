"""Durable SQLite-backed reservation storage for FinGuard."""

import os
import sqlite3
import time
from datetime import datetime, timezone
from decimal import Decimal


class SecurityViolation(Exception):
    """Raised when a financial action violates a configured security boundary."""


class SQLiteStore:
    """Persistent reservation storage for processes on one host.

    Pending reservations are conservative holds. They count against the daily
    budget until explicitly reconciled. SQLite is not a distributed database.
    """

    VALID_STATUSES = ("pending", "committed", "uncertain", "released")

    def __init__(self, path, timeout=10.0):
        if not isinstance(path, (str, os.PathLike)) or not str(path).strip():
            raise ValueError("path must be a non-empty filesystem path")
        if str(path) == ":memory:":
            raise ValueError("SQLiteStore requires a file-backed database")
        if not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ValueError("timeout must be positive")
        self.path = os.fspath(path)
        self.timeout = float(timeout)
        parent = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(parent, exist_ok=True)
        connection = self._connect()
        try:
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
                    status TEXT NOT NULL DEFAULT 'committed'
                )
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
                    "ALTER TABLE reservations ADD COLUMN status TEXT NOT NULL DEFAULT 'committed'"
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
        finally:
            connection.close()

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
        now = time.time()
        utc_day = datetime.now(timezone.utc).date().isoformat()
        value = Decimal(amount)
        daily_limit = Decimal(max_daily_spend)

        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")

            configured = connection.execute(
                "SELECT policy_signature FROM namespace_policies WHERE namespace = ?",
                (namespace,),
            ).fetchone()
            if configured is None:
                connection.execute(
                    "INSERT INTO namespace_policies(namespace, policy_signature) VALUES (?, ?)",
                    (namespace, policy_signature),
                )
            elif configured[0] != policy_signature:
                raise SecurityViolation(
                    "Policy mismatch for SQLite namespace; use identical limits and recipients"
                )

            if idempotency_key is not None:
                duplicate = connection.execute(
                    """
                    SELECT 1 FROM reservations
                    WHERE namespace = ? AND idempotency_key = ? AND status != 'released'
                    LIMIT 1
                    """,
                    (namespace, idempotency_key),
                ).fetchone()
                if duplicate:
                    raise SecurityViolation("Duplicate idempotency_key")

            rows = connection.execute(
                """
                SELECT amount FROM reservations
                WHERE namespace = ? AND utc_day = ? AND status != 'released'
                """,
                (namespace, utc_day),
            ).fetchall()
            spent = sum((Decimal(row[0]) for row in rows), Decimal("0"))
            if spent + value > daily_limit:
                raise SecurityViolation("Daily spending limit exceeded")

            row = connection.execute(
                """
                SELECT COUNT(*) FROM reservations
                WHERE namespace = ? AND created_at > ?
                """,
                (namespace, now - 60.0),
            ).fetchone()
            if row[0] >= max_tx_per_minute:
                raise SecurityViolation("Rate limit exceeded")

            cursor = connection.execute(
                """
                INSERT INTO reservations
                    (namespace, amount, created_at, utc_day, idempotency_key, status)
                VALUES (?, ?, ?, ?, ?, 'pending')
                """,
                (namespace, str(value), now, utc_day, idempotency_key),
            )
            reservation_id = cursor.lastrowid
            connection.commit()
            return reservation_id, spent + value
        except sqlite3.IntegrityError as exc:
            raise SecurityViolation("Duplicate idempotency_key") from exc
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
        self.set_status(namespace, reservation_id, "committed", ("pending",))
        return daily_spent

    def set_status(self, namespace, reservation_id, status, allowed_from):
        """Atomically transition a reservation from one of allowed_from states."""
        if status not in self.VALID_STATUSES:
            raise ValueError("Invalid reservation status")
        allowed_from = tuple(allowed_from)
        if not allowed_from:
            raise ValueError("allowed_from must not be empty")
        placeholders = ",".join("?" for _ in allowed_from)
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                """
                UPDATE reservations SET status = ?
                WHERE namespace = ? AND id = ? AND status IN (""" + placeholders + ")",
                (status, namespace, reservation_id) + allowed_from,
            )
            if cursor.rowcount != 1:
                raise SecurityViolation(
                    "Reservation not found or no longer in a reconcilable state"
                )
            row = connection.execute(
                """
                SELECT id, amount, created_at, utc_day, idempotency_key, status
                FROM reservations WHERE namespace = ? AND id = ?
                """,
                (namespace, reservation_id),
            ).fetchone()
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
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 1000:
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
