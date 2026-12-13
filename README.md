🛡️ fin-guardrail

Zero-trust security & deterministic math guardrails for financial AI agents.
Autonomous AI agents are increasingly connected to payment APIs, corporate wallets, invoicing tools, and financial workflows. However, LLMs hallucinate arithmetic, can get stuck in execution loops, and remain vulnerable to Prompt Injection attacks hidden inside external emails or invoices.
fin-guardrail acts as a deterministic Python firewall between your LLM agent and any function that moves money or approves financial numbers.

⚡ Core Protections

1. Prompt Injection Defense (Recipient Allowlists): Blocks unauthorized transfers even if an attacker tricks the LLM via malicious instructions in an invoice or email.
2. Deterministic Math Audit (Decimal): Re-verifies LLM-calculated taxes, totals, and splits using exact decimal.Decimal arithmetic—catching floating-point bugs and arithmetic hallucinations before execution.
3. Hard Spend Caps: Enforces strict per-transaction and daily USD spending limits that the model cannot override.
4. Loop & Velocity Circuit Breaker: Automatically freezes execution if a malfunctioning or compromised agent attempts rapid-fire transactions.

🚀 Quickstart

python
from decimal import Decimal
from finguard import AgentSecurityPolicy, FinGuard

# 1. Define strict security boundaries for your AI agent
policy = AgentSecurityPolicy(
    max_single_tx_usd=Decimal("1000.00"),
    max_daily_spend_usd=Decimal("5000.00"),
    max_tx_per_minute=3,
    approved_recipients=["aws_billing", "stripe_payout"]
)

guard = FinGuard(policy)

# 2. Wrap your payment or financial execution tool
@guard.protect
def send_payment(recipient: str, amount: Decimal):
    # Your Stripe, Mercury, Wise, or bank API call
    print(f"Paid ${amount} to {recipient}")

# Legitimate call succeeds:
send_payment("aws_billing", Decimal("250.00"))

# Prompt injection transfer is blocked:
send_payment("attacker_account", Decimal("500.00"))  # -> Raises SecurityViolation

# LLM math hallucination is caught before approval:
guard.verify_math(
    expected_result=Decimal("1000") * Decimal("0.20"),
    llm_claimed_amount=Decimal("280.00")
)  # -> Raises MathAuditError

🗺️ Roadmap

• [x] Deterministic Decimal math audit & policy decorator (@guard.protect)
• [x] Velocity / loop circuit breaker & recipient allowlisting
• [ ] PyPI package release (pip install fin-guardrail)
• [ ] Native tool-calling wrappers for OpenAI, Anthropic Claude, and LangGraph
• [ ] Human-in-the-loop (HITL) approval hooks for high-value transactions

📄 License

MIT