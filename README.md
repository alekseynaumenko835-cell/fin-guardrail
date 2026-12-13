🛡️ fin-guardrail

Deterministic math & risk guardrails for autonomous financial AI agents.
LLMs are great at reasoning over news and market context, but they hallucinate arithmetic and occasionally emit malformed execution parameters. If you wire an AI agent directly to a broker or exchange API, one hallucinated decimal point can wipe out an account.
fin-guardrail acts as a zero-trust, deterministic Python firewall between your LLM agent and your execution layer.

⚡ What It Catches

1. Position Sizing Hallucinations: Re-calculates exact position sizes using decimal.Decimal (avoiding floating-point bugs) and blocks orders if the LLM's math drifts beyond tolerance.
2. Inverted Stop-Losses: Prevents the agent from submitting BUY orders with a stop-loss above the entry price (or SELL orders below).
3. Fat-Finger & Notional Limits: Hard-caps maximum USD exposure per trade.
4. Ticker Allowlists: Restricts agent execution strictly to pre-approved assets.

🚀 Quickstart

python
from decimal import Decimal
from finguard import RiskPolicy, guard_agent_trade, verify_position_math

# 1. Verify LLM position sizing math before execution
verify_position_math(
    account_balance=10000,
    risk_percent=1.0,
    entry_price=150,
    stop_loss=145,
    llm_suggested_qty=200  # Raises MathVerificationError (exact is 20.00)
)

# 2. Wrap your broker execution function with strict risk policies
policy = RiskPolicy(
    max_order_usd=Decimal("5000"),
    allowed_tickers=["AAPL", "NVDA", "BTCUSDT"]
)

@guard_agent_trade(policy)
def execute_order(ticker, side, quantity, entry_price, stop_loss, market_price):
    # Your broker API call (Alpaca, Interactive Brokers, Binance, etc.)
    pass

🗺️ Roadmap

• [x] Deterministic Decimal position sizing check
• [x] Pydantic execution intent validation & @guard_agent_trade decorator
• [ ] PyPI package release (pip install fin-guardrail)
• [ ] Native tool-calling examples for OpenAI, Anthropic Claude, and LangGraph
• [ ] Daily drawdown circuit breaker

📄 License

MIT