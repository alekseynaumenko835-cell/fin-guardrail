"""Deterministic security guardrails for financial AI-agent tools."""

import inspect
import threading
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from functools import wraps
from typing import Callable, List, Optional, Set, Tuple

from pydantic import BaseModel, ConfigDict, model_validator


class SecurityViolation(Exception):
    """Raised when an AI agent violates a financial security boundary."""


class MathAuditError(SecurityViolation):
    """Raised when claimed financial math differs from deterministic math."""


class AgentSecurityPolicy(BaseModel):
    """Immutable limits applied by a FinGuard instance."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_single_tx_usd: Decimal = Decimal("1000.00")
    max_daily_spend_usd: Decimal = Decimal("5000.00")
    max_tx_per_minute: int = 3
    approved_recipients: Tuple[str, ...]

    @model_validator(mode="after")
    def validate_policy(self):
        for field_name in ("max_single_tx_usd", "max_daily_spend_usd"):
            value = getattr(self, field_name)
            if not value.is_finite() or value <= 0:
                raise ValueError("%s must be a finite positive Decimal" % field_name)

        if self.max_tx_per_minute <= 0:
            raise ValueError("max_tx_per_minute must be a positive integer")

        if not self.approved_recipients:
            raise ValueError("approved_recipients must not be empty")
        if any(not isinstance(item, str) or not item.strip()
               for item in self.approved_recipients):
            raise ValueError("approved_recipients must contain non-empty strings")
        if len(set(self.approved_recipients)) != len(self.approved_recipients):
            raise ValueError("approved_recipients must not contain duplicates")
        return self


class FinGuard:
    """Guard synchronous and asynchronous functions that execute financial actions.

    State is process-local and in-memory. Use a durable shared store and an
    external idempotency mechanism for multi-process or production deployments.
    """

    def __init__(self, policy: AgentSecurityPolicy):
        self.policy = policy
        self.daily_spent = Decimal("0")
        self.tx_timestamps: List[float] = []
        self._utc_day = datetime.now(timezone.utc).date()
        self._idempotency_keys: Set[str] = set()
        self._lock = threading.RLock()

    @staticmethod
    def _as_decimal(value, label: str) -> Decimal:
        try:
            result = value if isinstance(value, Decimal) else Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise SecurityViolation("%s must be a valid decimal amount" % label)
        if not result.is_finite():
            raise SecurityViolation("%s must be finite" % label)
        return result

    def verify_math(
        self,
        expected_result: Decimal,
        llm_claimed_amount: Decimal,
        tolerance: Decimal = Decimal("0.01"),
    ) -> Decimal:
        expected = self._as_decimal(expected_result, "expected_result")
        claimed = self._as_decimal(llm_claimed_amount, "llm_claimed_amount")
        allowed = self._as_decimal(tolerance, "tolerance")
        if allowed < 0:
            raise SecurityViolation("tolerance cannot be negative")
        if abs(expected - claimed) > allowed:
            raise MathAuditError(
                "Math audit failed: deterministic result %s, claimed result %s"
                % (expected, claimed)
            )
        return expected

    def _reserve(self, recipient: str, amount, idempotency_key: Optional[str]) -> Decimal:
        value = self._as_decimal(amount, "amount")
        if value <= 0:
            raise SecurityViolation("amount must be greater than zero")
        if not isinstance(recipient, str) or not recipient.strip():
            raise SecurityViolation("recipient must be a non-empty string")

        key = idempotency_key
        if key is not None and (not isinstance(key, str) or not key.strip()):
            raise SecurityViolation("idempotency_key must be a non-empty string")

        now = time.monotonic()
        today = datetime.now(timezone.utc).date()

        # Reserve budget and velocity atomically before calling the tool. A failed
        # or timed-out external call keeps its reservation: its outcome may be
        # unknown, so releasing the budget could permit a duplicate payment.
        with self._lock:
            if today != self._utc_day:
                self._utc_day = today
                self.daily_spent = Decimal("0")
                self.tx_timestamps = []

            if recipient not in self.policy.approved_recipients:
                raise SecurityViolation("Blocked unauthorized recipient: %s" % recipient)
            if value > self.policy.max_single_tx_usd:
                raise SecurityViolation(
                    "Amount %s exceeds single transaction limit %s"
                    % (value, self.policy.max_single_tx_usd)
                )
            if key is not None and key in self._idempotency_keys:
                raise SecurityViolation("Duplicate idempotency_key")
            if self.daily_spent + value > self.policy.max_daily_spend_usd:
                raise SecurityViolation("Daily spending limit exceeded")

            self.tx_timestamps = [stamp for stamp in self.tx_timestamps
                                  if now - stamp < 60]
            if len(self.tx_timestamps) >= self.policy.max_tx_per_minute:
                raise SecurityViolation("Rate limit exceeded")

            self.daily_spent += value
            self.tx_timestamps.append(now)
            if key is not None:
                self._idempotency_keys.add(key)
        return value

    def protect(self, func: Callable):
        """Decorate a tool function; optionally accept idempotency_key= per call."""
        if inspect.iscoroutinefunction(func):
            @wraps(func)
            async def async_wrapper(recipient: str, amount: Decimal, *args, **kwargs):
                idempotency_key = kwargs.pop("idempotency_key", None)
                value = self._reserve(recipient, amount, idempotency_key)
                return await func(recipient, value, *args, **kwargs)
            return async_wrapper

        @wraps(func)
        def wrapper(recipient: str, amount: Decimal, *args, **kwargs):
            idempotency_key = kwargs.pop("idempotency_key", None)
            value = self._reserve(recipient, amount, idempotency_key)
            return func(recipient, value, *args, **kwargs)

        return wrapper


__all__ = [
    "SecurityViolation",
    "MathAuditError",
    "AgentSecurityPolicy",
    "FinGuard",
]
