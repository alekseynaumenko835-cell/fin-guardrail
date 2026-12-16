"""Deterministic security guardrails for financial AI-agent tools."""

import inspect
import json
import threading
import time
from contextvars import ContextVar
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from functools import wraps
from typing import Callable, Dict, List, Optional, Set, Tuple

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from .storage import SecurityViolation, SQLiteStore

_CURRENT_IDEMPOTENCY_KEY: ContextVar[Optional[str]] = ContextVar(
    "finguardrail_idempotency_key", default=None
)


def _signature_with_idempotency_key(signature):
    """Expose the consumed key to tools that inspect call signatures."""
    if "idempotency_key" in signature.parameters:
        # The MCP adapter supplies this parameter on its synthetic bridge.
        return signature
    parameters = list(signature.parameters.values())
    key_parameter = inspect.Parameter(
        "idempotency_key",
        kind=inspect.Parameter.KEYWORD_ONLY,
        default=None,
        annotation=Optional[str],
    )
    var_keyword_index = next(
        (
            index for index, parameter in enumerate(parameters)
            if parameter.kind is inspect.Parameter.VAR_KEYWORD
        ),
        len(parameters),
    )
    parameters.insert(var_keyword_index, key_parameter)
    return signature.replace(parameters=parameters)


def get_current_idempotency_key() -> Optional[str]:
    """Return the idempotency key for the currently executing protected call.

    Use this inside a protected function to pass the same key to an external
    provider's idempotency mechanism. The value is context-local and is reset
    when the protected function exits.
    """
    return _CURRENT_IDEMPOTENCY_KEY.get()


class MathAuditError(SecurityViolation):
    """Raised when claimed financial math differs from deterministic math."""

    def __init__(self, message):
        super().__init__(message, code="math_audit_failed")


class AgentSecurityPolicy(BaseModel):
    """Immutable limits applied by a FinGuardrail instance."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_single_tx_usd: Decimal = Decimal("1000.00")
    max_daily_spend_usd: Decimal = Decimal("5000.00")
    max_tx_per_minute: int = 3
    approved_recipients: Tuple[str, ...]

    @field_validator(
        "max_single_tx_usd", "max_daily_spend_usd", "max_tx_per_minute",
        mode="before",
    )
    @classmethod
    def reject_boolean_limits(cls, value):
        # bool is an int subclass in Python; accepting True as a limit of 1
        # is almost certainly a configuration mistake.
        if isinstance(value, bool):
            raise ValueError("boolean values are not valid policy limits")
        return value

    @field_validator("max_tx_per_minute", mode="before")
    @classmethod
    def require_integer_rate_limit(cls, value):
        if isinstance(value, bool):
            raise ValueError("boolean values are not valid policy limits")
        if not isinstance(value, int):
            raise ValueError("max_tx_per_minute must be an integer")
        return value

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


class FinGuardrail:
    """Guard synchronous and asynchronous financial tool functions.

    Without a store, reservation state is local to this FinGuardrail instance.
    Pass SQLiteStore to persist state and coordinate processes on one host.
    """

    _ACTIVE_STATUSES = ("pending", "committed", "uncertain")
    _RECONCILABLE_STATUSES = ("pending", "uncertain")

    def __init__(self, policy: AgentSecurityPolicy,
                 store: Optional[SQLiteStore] = None,
                 namespace: str = "default"):
        if not isinstance(policy, AgentSecurityPolicy):
            raise TypeError("policy must be an AgentSecurityPolicy instance")
        if not isinstance(namespace, str) or not namespace.strip():
            raise ValueError("namespace must be a non-empty string")
        if store is not None and not isinstance(store, SQLiteStore):
            raise TypeError("store must be a SQLiteStore or None")
        self.policy = policy
        self.store = store
        self.namespace = namespace
        self._daily_spent = (
            store.daily_spent(namespace) if store is not None else Decimal("0")
        )
        self.tx_timestamps: List[float] = []
        self._utc_day = datetime.now(timezone.utc).date()
        self._idempotency_keys: Set[str] = set()
        self._memory_reservations: Dict[int, dict] = {}
        self._memory_events: List[dict] = []
        self._next_reservation_id = 1
        self._next_event_id = 1
        self._lock = threading.RLock()

    @property
    def daily_spent(self) -> Decimal:
        """Return current namespace spend, refreshing the UTC day if needed."""
        if self.store is not None:
            return self.store.daily_spent(self.namespace)
        today = datetime.now(timezone.utc).date()
        with self._lock:
            if today != self._utc_day:
                self._utc_day = today
                self._daily_spent = Decimal("0")
                self.tx_timestamps = []
            return self._daily_spent

    @daily_spent.setter
    def daily_spent(self, value: Decimal) -> None:
        self._daily_spent = value

    @staticmethod
    def _as_decimal(value, label: str) -> Decimal:
        try:
            result = value if isinstance(value, Decimal) else Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise SecurityViolation(
                "%s must be a valid decimal amount" % label,
                code="invalid_amount",
            )
        if not result.is_finite():
            raise SecurityViolation(
                "%s must be finite" % label,
                code="invalid_amount",
            )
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
            raise SecurityViolation(
                "tolerance cannot be negative",
                code="invalid_tolerance",
            )
        if abs(expected - claimed) > allowed:
            raise MathAuditError(
                "Math audit failed: deterministic result %s, claimed result %s"
                % (expected, claimed)
            )
        return expected

    def _record_event(self, event_type, outcome, reason_code=None,
                      reservation_id=None):
        """Record minimal structured audit metadata; never store raw inputs."""
        if self.store is not None:
            return self.store.record_event(
                self.namespace, event_type, outcome, reason_code, reservation_id
            )
        with self._lock:
            event = {
                "id": self._next_event_id,
                "created_at": time.time(),
                "event_type": event_type,
                "outcome": outcome,
                "reason_code": reason_code,
                "reservation_id": reservation_id,
            }
            self._next_event_id += 1
            self._memory_events.append(event)
            return event["id"]

    def _record_event_best_effort(self, event_type, outcome, reason_code=None):
        # A logging failure must never replace the original policy exception.
        try:
            self._record_event(event_type, outcome, reason_code)
        except Exception:
            pass

    @staticmethod
    def _decision_reason_code(exc):
        """Return the stable machine-readable code carried by the exception."""
        return getattr(exc, "code", "security_policy_rejected")

    def list_events(self, event_type=None, outcome=None, limit=100,
                    reason_code=None, reservation_id=None):
        """List newest events with optional filters (maximum 1000)."""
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
        if self.store is not None:
            return self.store.list_events(
                self.namespace, event_type=event_type, outcome=outcome,
                reason_code=reason_code, reservation_id=reservation_id,
                limit=limit
            )
        with self._lock:
            events = list(reversed(self._memory_events))
            if event_type is not None:
                events = [item for item in events if item["event_type"] == event_type]
            if outcome is not None:
                events = [item for item in events if item["outcome"] == outcome]
            if reason_code is not None:
                events = [item for item in events if item["reason_code"] == reason_code]
            if reservation_id is not None:
                events = [
                    item for item in events
                    if item["reservation_id"] == reservation_id
                ]
            return [dict(item) for item in events[:limit]]

    def _reserve(self, recipient: str, amount,
                 idempotency_key: Optional[str]):
        value = self._as_decimal(amount, "amount")
        if value <= 0:
            raise SecurityViolation(
                "amount must be greater than zero", code="invalid_amount"
            )
        if not isinstance(recipient, str) or not recipient.strip():
            raise SecurityViolation(
                "recipient must be a non-empty string", code="invalid_recipient"
            )
        key = idempotency_key
        if key is not None and (not isinstance(key, str) or not key.strip()):
            raise SecurityViolation(
                "idempotency_key must be a non-empty string",
                code="invalid_idempotency_key",
            )
        if recipient not in self.policy.approved_recipients:
            raise SecurityViolation(
                "Blocked unauthorized recipient: %s" % recipient,
                code="recipient_not_allowed",
            )
        if value > self.policy.max_single_tx_usd:
            raise SecurityViolation(
                "Amount %s exceeds single transaction limit %s"
                % (value, self.policy.max_single_tx_usd),
                code="transaction_limit_exceeded",
            )

        if self.store is not None:
            policy_signature = json.dumps(
                {
                    "max_single_tx_usd": str(self.policy.max_single_tx_usd),
                    "max_daily_spend_usd": str(self.policy.max_daily_spend_usd),
                    "max_tx_per_minute": self.policy.max_tx_per_minute,
                    "approved_recipients": sorted(self.policy.approved_recipients),
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            reservation_id, self.daily_spent = self.store.reserve_with_id(
                self.namespace, value, key,
                self.policy.max_daily_spend_usd,
                self.policy.max_tx_per_minute,
                policy_signature,
            )
            return reservation_id, value

        now = time.monotonic()
        wall_time = time.time()
        utc_now = datetime.fromtimestamp(wall_time, timezone.utc)
        today = utc_now.date()
        with self._lock:
            if today != self._utc_day:
                self._utc_day = today
                self._daily_spent = Decimal("0")
                self.tx_timestamps = []
            if key is not None and key in self._idempotency_keys:
                raise SecurityViolation(
                    "Duplicate idempotency_key",
                    code="duplicate_idempotency_key",
                )
            if self._daily_spent + value > self.policy.max_daily_spend_usd:
                raise SecurityViolation(
                    "Daily spending limit exceeded",
                    code="daily_budget_exceeded",
                )
            self.tx_timestamps = [stamp for stamp in self.tx_timestamps
                                  if now - stamp < 60]
            if len(self.tx_timestamps) >= self.policy.max_tx_per_minute:
                raise SecurityViolation(
                    "Rate limit exceeded",
                    code="velocity_limit_exceeded",
                )
            reservation_id = self._next_reservation_id
            self._next_reservation_id += 1
            self._memory_reservations[reservation_id] = {
                "id": reservation_id,
                "amount": value,
                "created_at": wall_time,
                "utc_day": today.isoformat(),
                "idempotency_key": key,
                "status": "pending",
            }
            self._daily_spent += value
            self.tx_timestamps.append(now)
            if key is not None:
                self._idempotency_keys.add(key)
            # Keep the in-memory reservation and its creation event atomic.
            # If audit recording fails, roll back the hold before the provider
            # can be called; otherwise an orphan pending reservation remains.
            event_count = len(self._memory_events)
            next_event_id = self._next_event_id
            try:
                self._record_event(
                    "reservation.created", "allowed",
                    reservation_id=reservation_id
                )
            except Exception:
                self._memory_reservations.pop(reservation_id, None)
                self._daily_spent -= value
                if self.tx_timestamps and self.tx_timestamps[-1] == now:
                    self.tx_timestamps.pop()
                if key is not None:
                    self._idempotency_keys.discard(key)
                del self._memory_events[event_count:]
                self._next_event_id = next_event_id
                if self._next_reservation_id == reservation_id + 1:
                    self._next_reservation_id = reservation_id
                raise
        return reservation_id, value

    def _set_reservation_status(self, reservation_id, status):
        allowed_from = SQLiteStore.ALLOWED_TRANSITIONS[status]
        if self.store is not None:
            # The status transition is the durable operation. Do not make
            # its success depend on a separate budget refresh that can fail
            # after the transaction has already committed.
            return self.store.set_status(
                self.namespace, reservation_id, status
            )

        with self._lock:
            record = self._memory_reservations.get(reservation_id)
            if record is None:
                raise SecurityViolation(
                    "Reservation not found or no longer in a reconcilable state",
                    code="reservation_state_conflict",
                )
            # Repeating the same terminal reconciliation is a safe no-op.
            # A different terminal outcome still conflicts and cannot rewrite history.
            if record["status"] == status and status in ("committed", "released"):
                return dict(record)
            if record["status"] not in allowed_from:
                raise SecurityViolation(
                    "Reservation not found or no longer in a reconcilable state",
                    code="reservation_state_conflict",
                )
            old_status = record["status"]
            record["status"] = status
            self._memory_events.append({
                "id": self._next_event_id,
                "created_at": time.time(),
                "event_type": "reservation.status_changed",
                "outcome": status,
                "reason_code": (
                    "wrapped_call_raised" if status == "uncertain"
                    else "wrapped_call_returned"
                    if status == "committed" and old_status == "pending"
                    else "operator_reconciliation"
                ),
                "reservation_id": reservation_id,
            })
            self._next_event_id += 1
            if status == "released":
                if record["utc_day"] == datetime.now(timezone.utc).date().isoformat():
                    self._daily_spent -= record["amount"]
                key = record["idempotency_key"]
                if key is not None:
                    self._idempotency_keys.discard(key)
            return dict(record)

    def _mark_uncertain(self, reservation_id):
        # Preserve the original tool exception if recording uncertainty itself
        # fails. The persisted pending state remains a conservative budget hold.
        try:
            return self._set_reservation_status(
                reservation_id, "uncertain"
            )
        except Exception:
            return None

    def _mark_committed(self, reservation_id):
        try:
            return self._set_reservation_status(
                reservation_id, "committed"
            )
        except Exception as exc:
            raise SecurityViolation(
                "The protected function returned, but reservation %s could not "
                "be marked committed. Treat the external outcome as successful "
                "and reconcile this reservation before retrying."
                % reservation_id,
                code="reservation_state_conflict",
            ) from exc

    def list_reservations(self, status=None, limit=100):
        """List recent reservations; pending and uncertain entries need review."""
        if status is not None and status not in SQLiteStore.VALID_STATUSES:
            raise ValueError("Invalid reservation status")
        if self.store is not None:
            return self.store.list_reservations(self.namespace, status, limit)
        if (
            not isinstance(limit, int)
            or isinstance(limit, bool)
            or not 1 <= limit <= 1000
        ):
            raise ValueError("limit must be an integer between 1 and 1000")
        with self._lock:
            records = sorted(
                self._memory_reservations.values(),
                key=lambda item: item["id"],
                reverse=True,
            )
            if status is not None:
                records = [item for item in records if item["status"] == status]
            return [dict(item) for item in records[:limit]]

    def reconcile(self, reservation_id, outcome):
        """Resolve a pending/uncertain reservation after checking the provider.

        outcome='succeeded' keeps the budget consumed. outcome='not_executed'
        releases the budget hold and allows reuse of its idempotency key.
        """
        if outcome == "succeeded":
            target = "committed"
        elif outcome == "not_executed":
            target = "released"
        else:
            raise ValueError("outcome must be 'succeeded' or 'not_executed'")
        return self._set_reservation_status(
            reservation_id, target
        )

    def prune_history(self, older_than_days=90, dry_run=True):
        """Prune old SQLite history; pending/uncertain holds are never deleted.

        A dry run is the default. Permanent idempotency-key tombstones are kept
        even when their corresponding old committed history rows are pruned.
        """
        if self.store is None:
            raise SecurityViolation(
                "History pruning requires a persistent SQLiteStore"
            )
        return self.store.prune_reservations(
            self.namespace, older_than_days=older_than_days, dry_run=dry_run
        )

    def prune_events(self, older_than_days=365, dry_run=True):
        """Prune old audit events from SQLite; preview is the default."""
        if self.store is None:
            raise SecurityViolation(
                "Audit event pruning requires a persistent SQLiteStore"
            )
        return self.store.prune_events(
            self.namespace, older_than_days=older_than_days, dry_run=dry_run
        )

    def compact_storage(self, dry_run=True):
        """Inspect or reclaim unused SQLite file space.

        The default is a read-only estimate. Run the actual VACUUM operation
        during a maintenance window; it may temporarily block other processes
        using the same database file.
        """
        if self.store is None:
            raise SecurityViolation(
                "Storage compaction requires a persistent SQLiteStore"
            )
        return self.store.compact_database(dry_run=dry_run)

    def protect(self, func: Callable):
        """Protect a function accepting named recipient and amount parameters.

        The optional idempotency_key keyword is consumed by FinGuardrail and is
        deliberately not forwarded to the wrapped function.
        """
        if not callable(func):
            raise TypeError("func must be callable")
        callable_impl = getattr(func, "__call__", None)
        if (
            inspect.isgeneratorfunction(func)
            or inspect.isasyncgenfunction(func)
            or inspect.isgeneratorfunction(callable_impl)
            or inspect.isasyncgenfunction(callable_impl)
        ):
            raise TypeError(
                "Generator functions are not supported by FinGuardrail.protect"
            )
        try:
            signature = inspect.signature(func)
        except (TypeError, ValueError) as exc:
            raise TypeError(
                "Protected callables must expose an inspectable signature"
            ) from exc
        parameters = signature.parameters
        if (
            "idempotency_key" in parameters
            and not getattr(func, "__finguardrail_mcp_bridge__", False)
        ):
            raise ValueError(
                "The function signature already defines reserved field "
                "'idempotency_key'; remove it from the original function"
            )
        if "recipient" not in parameters or "amount" not in parameters:
            raise TypeError(
                "Protected functions must define 'recipient' and 'amount' parameters"
            )

        def prepare_call(args, kwargs):
            call_kwargs = dict(kwargs)
            idempotency_key = call_kwargs.pop("idempotency_key", None)
            bound = signature.bind(*args, **call_kwargs)
            bound.apply_defaults()
            recipient = bound.arguments["recipient"]
            amount = bound.arguments["amount"]
            try:
                reservation_id, value = self._reserve(
                    recipient, amount, idempotency_key
                )
            except SecurityViolation as exc:
                self._record_event_best_effort(
                    "decision.blocked", "blocked",
                    self._decision_reason_code(exc),
                )
                raise
            bound.arguments["amount"] = value
            return bound, reservation_id, idempotency_key

        is_async_callable = (
            inspect.iscoroutinefunction(func)
            or inspect.iscoroutinefunction(callable_impl)
        )
        if is_async_callable:
            @wraps(func)
            async def async_wrapper(*args, **kwargs):
                bound, reservation_id, idempotency_key = prepare_call(
                    args, kwargs
                )
                token = _CURRENT_IDEMPOTENCY_KEY.set(idempotency_key)
                try:
                    try:
                        result = await func(*bound.args, **bound.kwargs)
                        if (
                            inspect.isgenerator(result)
                            or inspect.isasyncgen(result)
                            or inspect.isawaitable(result)
                        ):
                            raise TypeError(
                                "Protected functions must return eagerly; lazy "
                                "generator and coroutine results are unsupported"
                            )
                    except BaseException:
                        self._mark_uncertain(reservation_id)
                        raise
                    self._mark_committed(reservation_id)
                    return result
                finally:
                    _CURRENT_IDEMPOTENCY_KEY.reset(token)
            async_wrapper.__signature__ = _signature_with_idempotency_key(
                signature
            )
            return async_wrapper

        @wraps(func)
        def wrapper(*args, **kwargs):
            bound, reservation_id, idempotency_key = prepare_call(
                args, kwargs
            )
            token = _CURRENT_IDEMPOTENCY_KEY.set(idempotency_key)
            try:
                try:
                    result = func(*bound.args, **bound.kwargs)
                    if (
                        inspect.isgenerator(result)
                        or inspect.isasyncgen(result)
                        or inspect.isawaitable(result)
                    ):
                        raise TypeError(
                            "Protected functions must return eagerly; lazy "
                            "generator and coroutine results are unsupported"
                        )
                except BaseException:
                    self._mark_uncertain(reservation_id)
                    raise
                self._mark_committed(reservation_id)
                return result
            finally:
                _CURRENT_IDEMPOTENCY_KEY.reset(token)
        wrapper.__signature__ = _signature_with_idempotency_key(signature)
        return wrapper


__all__ = [
    "SecurityViolation",
    "MathAuditError",
    "AgentSecurityPolicy",
    "FinGuardrail",
    "SQLiteStore",
    "get_current_idempotency_key",
]
