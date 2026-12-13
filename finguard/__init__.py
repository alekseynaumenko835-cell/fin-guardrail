import time
from decimal import Decimal
from functools import wraps
from pydantic import BaseModel

class SecurityViolation(Exception):
    """Raised when an AI agent violates a financial security boundary."""
    pass

class MathAuditError(SecurityViolation):
    """Raised when LLM-calculated numbers diverge from deterministic math."""
    pass

class AgentSecurityPolicy(BaseModel):
    max_single_tx_usd: Decimal = Decimal("1000.00")
    max_daily_spend_usd: Decimal = Decimal("5000.00")
    max_tx_per_minute: int = 3
    approved_recipients: list[str]

class FinGuard:
    def __init__(self, policy: AgentSecurityPolicy):
        self.policy = policy
        self.daily_spent = Decimal("0.00")
        self.tx_timestamps: list[float] = []

    def verify_math(
        self,
        expected_result: Decimal,
        llm_claimed_amount: Decimal,
        tolerance: Decimal = Decimal("0.01"),
    ) -> Decimal:
        if abs(expected_result - llm_claimed_amount) > tolerance:
            raise MathAuditError(
                f"Blocked LLM math hallucination: calculated {expected_result}, LLM claimed {llm_claimed_amount}"
            )
        return expected_result

    def protect(self, func):
        @wraps(func)
        def wrapper(recipient: str, amount: Decimal, *args, **kwargs):
            amount = Decimal(str(amount))
            now = time.time()

            if recipient not in self.policy.approved_recipients:
                raise SecurityViolation(f"Blocked unauthorized recipient: {recipient}")

            if amount > self.policy.max_single_tx_usd:
                raise SecurityViolation(
                    f"Amount ${amount} exceeds single transaction limit of ${self.policy.max_single_tx_usd}"
                )

            if self.daily_spent + amount > self.policy.max_daily_spend_usd:
                raise SecurityViolation("Daily spending limit exceeded")

            self.tx_timestamps = [t for t in self.tx_timestamps if now - t < 60]
            if len(self.tx_timestamps) >= self.policy.max_tx_per_minute:
                raise SecurityViolation("Rate limit exceeded: potential agent loop detected")

            result = func(recipient, amount, *args, **kwargs)
            self.daily_spent += amount
            self.tx_timestamps.append(now)
            return result

        return wrapper

__all__ = [
    "SecurityViolation",
    "MathAuditError",
    "AgentSecurityPolicy",
    "FinGuard",
]
