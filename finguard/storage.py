"""Durable SQLite-backed reservation storage for FinGuard."""

import os
import sqlite3
import time
from datetime import datetime, timezone
from decimal import Decimal


class SecurityViolation(Exception):
    """Raised when a financial action violates a configured security boundary."""


class SQLiteStore:
    """Persistent, process-safe reservation store backed by a local SQLite database.

    SQLite serializes write transactions, so separate processes sharing this
    database file observe atomic budget, velocity, and idempotency checks.
    This is intended for processes on one host and a local filesystem; it is
    not a distributed database or a multi-host coordination service.
    """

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
            connection.execute("PRAGMA journal_mode=WAL")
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
                    idempotency_key TEXT
                )
                """
            )
            connection.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS
                idx_reservations_namespace_key
                ON reservations(namespace, idempotency_key)
                WHERE idempotency_key IS NOT NULL
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS
                idx_reservations_namespace_day
                ON reservations(namespace, utc_day)
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS
                idx_reservations_namespace_time
                ON reservations(namespace, created_at)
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

    def reserve(self, namespace, amount, idempotency_key,
                max_daily_spend, max_tx_per_minute, policy_signature):
        """Atomically reserve budget and velocity, returning current daily spend."""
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
                    WHERE namespace = ? AND idempotency_key = ?
                    LIMIT 1
                    """,
                    (namespace, idempotency_key),
                ).fetchone()
                if duplicate:
                    raise SecurityViolation("Duplicate idempotency_key")

            rows = connection.execute(
                """
                SELECT amount FROM reservations
                WHERE namespace = ? AND utc_day = ?
                """,
                (namespace, utc_day),
            ).fetchall()
            # Sum decimal strings in Python: SQLite NUMERIC/REAL aggregation
            # can introduce binary floating-point rounding into money limits.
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

            connection.execute(
                """
                INSERT INTO reservations
                    (namespace, amount, created_at, utc_day, idempotency_key)
                VALUES (?, ?, ?, ?, ?)
                """,
                (namespace, str(value), now, utc_day, idempotency_key),
            )
            connection.commit()
            return spent + value
        except sqlite3.IntegrityError as exc:
            raise SecurityViolation("Duplicate idempotency_key") from exc
        finally:
            if connection.in_transaction:
                connection.rollback()
            connection.close()


__all__ = ["SQLiteStore", "SecurityViolation"]
