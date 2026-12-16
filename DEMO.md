# FinGuardrail demo

A short, reproducible walkthrough of FinGuardrail 0.5.0. The demo uses a simulated payment function and a temporary SQLite database. It does **not** connect to a payment provider or move money.

## Run it

From the repository root:

\`\`\`bash
python -m pip install -e .
python examples/simulated_payment.py
\`\`\`

The example is intentionally self-contained and can be run repeatedly. It demonstrates:

1. An approved payment reaches the simulated provider.
2. A recipient outside the allowlist is rejected before the provider function runs.
3. Reusing an idempotency key is rejected.
4. A payment that would exceed the daily budget is rejected.
5. A payment above the per-transaction limit is rejected.
6. Reservation states and structured audit events can be inspected afterward.

The configured limits are deliberately small for the demo: USD 75 per transaction, USD 50 daily, five calls per minute, and one approved recipient. The first approved payment is USD 25, leaving insufficient daily budget for the later USD 30 scenario.

## 75-second video storyboard

| Time | What to show | Narration |
|---|---|---|
| 0–8 s | Title card: “FinGuardrail 0.5.0 — deterministic policy checks for financial AI tools” | “An AI agent can propose a financial action. But should the model itself decide whether that action is allowed?” |
| 8–18 s | Show the flow: AI agent → FinGuardrail → protected tool → simulated provider | “FinGuardrail adds an application-side policy layer before a protected financial function executes.” |
| 18–30 s | Show the policy in \`examples/simulated_payment.py\`: transaction cap, daily budget, velocity, approved recipient | “You define explicit limits in Python: approved recipients, per-transaction amount, daily budget, and request velocity.” |
| 30–42 s | Run \`python examples/simulated_payment.py\`; show the approved payment result | “The approved 25-dollar example passes through to the simulated provider.” |
| 42–58 s | Show the four blocked scenarios and their rejection messages | “Then the same demo tries an unapproved recipient, a duplicate request key, an over-budget payment, and an amount above the transaction cap. Those calls are rejected before reaching the provider function.” |
| 58–68 s | Highlight provider call count, daily spend, reservation states, and audit events | “The example makes the boundary visible: only the allowed call reaches the provider stub, while reservation state and decision events remain inspectable.” |
| 68–75 s | End card with GitHub and PyPI links | “FinGuardrail is open source. Try the reproducible example and review the limits before integrating it into your own application.” |

## Recording checklist

- Record a clean terminal at a readable font size.
- Start from the repository root so the command is visible.
- Keep the policy configuration on screen long enough to read.
- Show the successful provider result before the rejected scenarios.
- Make the provider-call count visible; it should be one for this example.
- End on the repository URL: https://github.com/alekseynaumenko835-cell/fin-guardrail
- Keep the video around 60–90 seconds; do not speed-read the terminal output.

## Suggested video description

**FinGuardrail 0.5.0** is a Python guard layer for financial tools used by AI agents. It applies deterministic policy checks in application code before a protected function executes.

This local demo shows an approved operation and four rejected cases: an unapproved recipient, a duplicate idempotency key, a daily-budget breach, and a per-transaction limit breach.

- GitHub: https://github.com/alekseynaumenko835-cell/fin-guardrail
- PyPI: https://pypi.org/project/fin-guardrail/

The example uses a simulated provider and does not move real money.

## Important scope

This is a focused library demo, not a complete payment-security system. FinGuardrail does not provide identity verification, provider-side authorization, human approval, settlement, or multi-host distributed coordination. Keep provider-side authorization and idempotency enabled, and review the project's documented limitations before deployment.
