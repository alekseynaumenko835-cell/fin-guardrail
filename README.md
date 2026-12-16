<div align="center">

# FinGuardrail

### Deterministic security guardrails for financial AI agents.

**Put a policy-enforcing layer between an AI agent and tools that can move money.**

[![PyPI version](https://img.shields.io/pypi/v/fin-guardrail?logo=pypi&logoColor=white)](https://pypi.org/project/fin-guardrail/)
[![Python versions](https://img.shields.io/pypi/pyversions/fin-guardrail)](https://pypi.org/project/fin-guardrail/)
[![Tests](https://github.com/alekseynaumenko835-cell/fin-guardrail/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/alekseynaumenko835-cell/fin-guardrail/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![GitHub stars](https://img.shields.io/github/stars/alekseynaumenko835-cell/fin-guardrail?style=social)](https://github.com/alekseynaumenko835-cell/fin-guardrail/stargazers)

[Quickstart](#quickstart) · [Runnable demo](examples/simulated_payment.py) · [MCP demo](examples/mcp_simulated_payment.py) · [Integrations](#langchain-integration) · [Security model](#important-limitations) · [Roadmap](#roadmap) · [Contributing](CONTRIBUTING.md) · [Security policy](SECURITY.md)

</div>

---

## Why FinGuardrail?

An AI agent may decide that it should send money, issue a refund, or pay a vendor. The model's decision is not an authorization decision.

**FinGuardrail adds a deterministic policy check between the agent and the tool that performs the operation.** Your application defines the rules; FinGuardrail checks the proposed call before the wrapped function runs.

This is useful when you are building:
- **Financial AI agents** that can initiate payments, refunds, or vendor payouts.
- **Agent tool integrations** where recipient, amount, budget, or request-frequency limits must be enforced in application code.
- **Local prototypes and services** that need persistent, same-host reservation state and an inspectable decision history.

### What it adds

- Recipient allowlists and per-transaction limits.
- Daily budget reservations and request-velocity limits.
- Idempotency-key checks to reject duplicate active requests.
- SQLite-backed reservations and structured audit events.
- Optional adapters for LangChain tools and MCP server tools.

FinGuardrail is a **policy guardrail, not a payment processor or a complete security boundary**. It does not authenticate users, approve transactions with a provider, guarantee exactly-once execution across network failures, or replace provider-side authorization and idempotency. Keep those controls in place.

## How it works

```mermaid
flowchart LR
    A["AI agent"] -->|"proposes an action"| B["FinGuardrail policy checks"]
    B -->|"allowed"| C["Protected tool"]
    B -->|"rejected"| D["SecurityViolation"]
    C --> E["Payment / financial API"]
```

The model proposes. Your application defines the policy. FinGuardrail enforces the configured checks before the wrapped function is called.

## Quickstart

**Install**

```bash
pip install --upgrade fin-guardrail
```

**Protect a tool**

```python
from decimal import Decimal
from finguardrail import AgentSecurityPolicy, FinGuardrail, SecurityViolation

policy = AgentSecurityPolicy(
    max_single_tx_usd=Decimal("1000.00"),
    max_daily_spend_usd=Decimal("5000.00"),
    max_tx_per_minute=3,
    approved_recipients=("aws_billing", "stripe_payout"),
)

guard = FinGuardrail(policy)

@guard.protect
def send_payment(recipient: str, amount: Decimal):
    # Your existing payment-provider call goes here.
    return {"recipient": recipient, "amount": str(amount)}

try:
    result = send_payment(
        "aws_billing",
        Decimal("250.00"),
        idempotency_key="invoice-2026-001",
    )
except SecurityViolation as exc:
    print(f"Blocked by FinGuardrail: {exc}")
```

A repeated active idempotency key is rejected. FinGuardrail consumes the optional `idempotency_key` keyword; it is not forwarded to the wrapped function.
Do not declare `idempotency_key` as an explicit parameter on a function passed to `@guard.protect`; that name is reserved for FinGuardrail. The LangChain and MCP adapters add it to their public tool schemas on FinGuardrail's behalf.

To pass the same request key to a provider that supports idempotency, read it inside the protected function with `get_current_idempotency_key()`. It is context-local, works across `await`, and is automatically restored after success or failure:

```python
from finguardrail import get_current_idempotency_key

@guard.protect
def send_payment(recipient: str, amount: Decimal):
    return payment_provider.charge(
        recipient=recipient,
        amount=amount,
        idempotency_key=get_current_idempotency_key(),
    )
```

Use the provider's documented key format and keep provider-side idempotency enabled. The helper returns `None` when no key was supplied. The provider must enforce key uniqueness and return the original result for a repeated key; FinGuardrail's local key ledger cannot guarantee exactly-once execution across a network boundary. Never blindly retry an unknown provider outcome. `ContextVar` values are copied into child async tasks created inside the protected call, so do not pass this context into detached/background work that outlives the call; pass an explicit request key to such work instead.

Policy rejections expose a stable machine-readable `SecurityViolation.code` in addition to the human-readable exception message. Use `exc.code == "daily_budget_exceeded"` in application logic rather than parsing message text. Common codes include `recipient_not_allowed`, `transaction_limit_exceeded`, `daily_budget_exceeded`, `velocity_limit_exceeded`, `duplicate_idempotency_key`, `invalid_recipient`, `invalid_amount`, and `invalid_idempotency_key`. Math audit failures use `math_audit_failed`.

### Run the local demo

The repository includes a self-contained example that simulates a payment provider and demonstrates allowed and blocked operations. It does not connect to a real payment service or move money:

```bash
python examples/simulated_payment.py
```

The demo uses a temporary SQLite database, so it can be run repeatedly without leaving state behind.

**What to look for:**
- The approved $25.00 request reaches the simulated provider, with its idempotency key available inside the protected function.
- Four policy violations are rejected before the simulated provider function runs.
- The final summary shows one provider call, $25.00 in daily spend, reservation states, and recent audit events.

This is a small, runnable illustration of the policy boundary—not a payment integration, benchmark, or production-readiness test.

## Migration from 0.4.0

Version 0.5.0 intentionally renames the public Python API and command-line executable. The PyPI distribution remains `fin-guardrail`, so the install command does not change.

| 0.4.0 | 0.5.0 |
|---|---|
| `from finguard import FinGuard` | `from finguardrail import FinGuardrail` |
| `from finguard import AgentSecurityPolicy` | `from finguardrail import AgentSecurityPolicy` |
| `finguard reservations ...` | `fin-guardrail reservations ...` |
| `finguard events ...` | `fin-guardrail events ...` |

Update imports and scripts when upgrading. The old `finguard` import package and `finguard` executable are not provided as compatibility aliases in 0.5.0. The SQLite schema and reservation data format are unchanged by this rename; nevertheless, back up your ledger before upgrading and verify it with `fin-guardrail doctor --db PATH` after installation.

## Command-line operations

After installing FinGuardrail, use the `fin-guardrail` command to inspect a local SQLite ledger and reconcile reservations:

```bash
fin-guardrail reservations --db ./var/finguardrail.sqlite3 --namespace payments --status uncertain
fin-guardrail events --db ./var/finguardrail.sqlite3 --namespace payments --reason-code daily_budget_exceeded
fin-guardrail events --db ./var/finguardrail.sqlite3 --namespace payments --reservation-id 42
fin-guardrail doctor --db ./var/finguardrail.sqlite3
fin-guardrail reconcile --db ./var/finguardrail.sqlite3 --namespace payments 42 --outcome succeeded
```

The CLI never prints raw idempotency keys. `doctor` opens the database read-only, checks SQLite integrity, required tables and columns, and the expected reservation lifecycle triggers, and does not create a missing database. It reports missing or replaced triggers instead of silently repairing them. Reconciliation is an explicit operator action: use `succeeded` only after confirming execution, and `not_executed` only after confirming that the external operation did not happen. The CLI does not contact a payment provider or determine the external outcome.

## Persistent state with SQLite

The optional SQLite store was introduced in version 0.3.0. By default, reservation state is local to each `FinGuardrail` instance; pass a file-backed `SQLiteStore` to persist reservations and coordinate processes on the same host.

~~~python
from decimal import Decimal
from finguardrail import AgentSecurityPolicy, FinGuardrail, SQLiteStore

policy = AgentSecurityPolicy(
    max_single_tx_usd=Decimal("1000"),
    max_daily_spend_usd=Decimal("5000"),
    max_tx_per_minute=10,
    approved_recipients=("approved_vendor",),
)

store = SQLiteStore("./var/finguardrail.sqlite3")
guard = FinGuardrail(policy, store=store, namespace="payments")

@guard.protect
def send_payment(recipient, amount):
    return {"recipient": recipient, "amount": str(amount)}
~~~

Each worker must use the same database file, namespace, and policy limits to share a budget. SQLite transactions make reservations atomic between local processes. Use a different namespace for an independent budget. SQLite is not a multi-host distributed database; do not use a network filesystem for coordination.

SQLite also installs database triggers that reject invalid reservation status changes, including attempts to rewrite terminal records through direct SQL updates. These triggers enforce the documented lifecycle against accidental or unsupported writes; they are **not a tamper-proof security boundary**. Anyone who can modify the database file or its schema can bypass or remove them. Protect filesystem access, retain provider-side authorization/idempotency, and treat the provider as the source of truth.

## SQLite backup and restore

Treat the SQLite ledger as security-sensitive operational data. Reservation rows contain the original idempotency keys (the CLI hides them, but the database does not); restrict filesystem access and encrypt backups at rest.

For a live database, use SQLite's online backup API instead of copying the database file while the application may be writing to it:

```python
from pathlib import Path
import sqlite3

Path("./backups").mkdir(parents=True, exist_ok=True)
source_uri = Path("./var/finguardrail.sqlite3").resolve().as_uri() + "?mode=ro"
source = sqlite3.connect(source_uri, uri=True)
destination = sqlite3.connect("./backups/finguardrail.sqlite3")
try:
    source.backup(destination)
    integrity = destination.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok":
        raise RuntimeError(f"Backup integrity check failed: {integrity}")
finally:
    destination.close()
    source.close()
```

The backup must be treated as one complete database, including reservations, namespace policies, audit events, and the `idempotency_keys` tombstone table. Do not export only the visible reservation rows: that can discard duplicate-key protection.

To restore, stop every process that uses the ledger, preserve the current database for investigation, and restore the complete backup before restarting workers. Then run `fin-guardrail doctor --db ./var/finguardrail.sqlite3` and inspect pending/uncertain reservations. A backup is only a point-in-time snapshot: it may not contain operations performed after it was taken. Before allowing new provider calls after a restore, compare the snapshot with provider-side transaction history and reconcile any operations that occurred after the backup. Never infer that a missing local row means the provider operation did not happen.

Keep backups access-controlled, encrypted, and on a separate failure domain. Test restoration periodically; a backup that has never been restored is not a verified recovery plan.

## LangChain integration

Install the optional integration extra:

```bash
pip install "fin-guardrail[langchain]"
```

Wrap an existing LangChain `StructuredTool` without changing the original tool:

```python
from decimal import Decimal

from langchain_core.tools import StructuredTool
from finguardrail import AgentSecurityPolicy, FinGuardrail
from finguardrail.integrations.langchain import protect_langchain_tool, protect_langchain_tools

def send_payment(recipient: str, amount: Decimal) -> str:
    # Call your payment provider here.
    return "Payment request submitted"

langchain_tool = StructuredTool.from_function(
    func=send_payment,
    name="send_payment",
    description="Submit a payment to an approved recipient.",
)

guard = FinGuardrail(
    AgentSecurityPolicy(
        max_single_tx_usd=Decimal("1000"),
        max_daily_spend_usd=Decimal("5000"),
        max_tx_per_minute=3,
        approved_recipients=("approved_vendor",),
    )
)

protected_tool = protect_langchain_tool(guard, langchain_tool)

# For multiple tools, prepare the complete agent tool list in one step.
# Give the agent only this returned list, never the original tools.
agent_tools = protect_langchain_tools(guard, [langchain_tool])

# Invoke the protected copy, not the original tool.
result = agent_tools[0].invoke({
    "recipient": "approved_vendor",
    "amount": "25.00",
    "idempotency_key": "invoice-2026-001",
})
```

The adapter supports synchronous and asynchronous `StructuredTool` functions. It returns a copy of the original tool with a protected function and an extended argument model, preserving its existing LangChain configuration (including callbacks, error handlers, response format, metadata, and tags). The copy adds an optional `idempotency_key` input consumed by FinGuardrail; the original tool and its schema are not modified. Calls through the returned tool pass through the same recipient, amount, velocity, budget, reservation, and audit checks as `@guard.protect`.

The adapter currently accepts Pydantic-backed `StructuredTool` instances with named `recipient` and `amount` arguments. Use `protect_langchain_tools(guard, tools)` to prepare a complete agent tool list; it returns protected copies and rejects duplicate tool names. It does not wrap arbitrary LangChain `BaseTool` implementations. **This adapter is not a sandbox or a capability boundary:** it returns a protected copy and cannot revoke references to the original tool, its underlying function, or other code paths that can perform the same action. Keep the original tool and function private to your application and give agents only the protected copy. If an agent can access the original tool or another unguarded payment path, it can bypass FinGuardrail; the adapter deliberately does not mutate or disable the original. Provider-side authorization and idempotency remain necessary.

## MCP server integration

Install the optional integration extra (Python 3.11+; official MCP SDK v2):

```bash
pip install "fin-guardrail[mcp]"
```

Register financial tools through `protect_mcp_tool`. The decorator passes the protected callable to the MCP server's own tool registry, so normal MCP `tools/call` dispatch reaches FinGuardrail before the function runs:

```python
from decimal import Decimal

from mcp.server import MCPServer
from finguardrail import AgentSecurityPolicy, FinGuardrail
from finguardrail.integrations.mcp import protect_mcp_tool

mcp = MCPServer("Payments")
guard = FinGuardrail(
    AgentSecurityPolicy(
        max_single_tx_usd=Decimal("1000"),
        max_daily_spend_usd=Decimal("5000"),
        max_tx_per_minute=3,
        approved_recipients=("approved_vendor",),
    )
)

@protect_mcp_tool(
    guard,
    mcp,
    name="send_payment",
    description="Submit a payment to an approved recipient.",
)
async def send_payment(recipient: str, amount: int) -> str:
    # Call your provider here.
    return "Payment request submitted"

if __name__ == "__main__":
    # For local development. Use TLS and explicit transport security
    # configuration when deploying behind a public hostname.
    mcp.run(transport="streamable-http", host="127.0.0.1", port=8000)
```

The MCP input schema includes an optional `idempotency_key`; FinGuardrail consumes it and does not forward it to the original function. Both synchronous and asynchronous tools are supported. The adapter requires named `recipient` and `amount` parameters and the official `mcp` SDK v2 `MCPServer` API.

**Scope matters:** this protects calls routed through the registered MCP tool. It does not intercept other server routes, direct calls to the original function, other MCP servers, or direct provider access. Keep unprotected function references and provider clients private; retain provider-side authorization and idempotency. This is a tool-registration integration, not a sandbox or a complete MCP server firewall.


### Run the end-to-end MCP demo

The repository also includes a runnable MCP client/server round trip. It starts a local stdio server as a child process and checks one allowed request, one unapproved recipient, and one duplicate idempotency key:

```bash
pip install "fin-guardrail[mcp]"
python examples/mcp_simulated_payment.py
```

All actions are simulated. The example does not connect to a payment provider or move money. It is an integration demonstration, not a production payment service. The example and its test require Python 3.11+ and the official MCP Python SDK v2.


## What it checks

| Guardrail | Behavior |
| --- | --- |
| Recipient allowlist | Rejects recipients not explicitly approved in policy |
| Per-transaction limit | Rejects amounts above the configured maximum |
| Daily spending budget | Reserves budget before the wrapped function runs |
| Velocity limit | Limits calls within a rolling 60-second window |
| Idempotency key | Rejects a key already reserved in the selected store namespace |
| Decimal math audit | Compares a claimed amount with an independently supplied expected result |

Amounts are interpreted as USD because policy limits are denominated in USD. FinGuardrail does not receive or validate a currency code and does not perform conversion; convert amounts to USD using trusted application logic before calling a protected tool. Amounts are parsed as `Decimal`; zero, negative, NaN, and infinite transaction amounts are rejected.

### Deterministic math audit

Use `verify_math` when your application has an independently calculated expected value:

```python
from decimal import Decimal

guard.verify_math(
    expected_result=Decimal("1000") * Decimal("0.20"),
    llm_claimed_amount=Decimal("200.00"),
)
```

The expected result must come from trusted application logic. FinGuardrail compares values; it does not independently derive the expected financial calculation.

## Reservation lifecycle and reconciliation

Every protected call creates a reservation before the wrapped function executes.

| Status | Meaning | Counts against daily budget? |
| --- | --- | --- |
| `pending` | Reserved; execution has not yet been recorded as complete | Yes |
| `committed` | Wrapped function returned normally | Yes |
| `uncertain` | Wrapped function raised; external outcome may be unknown | Yes |
| `released` | Operator confirmed the operation was not executed | No |

Inspect records and resolve an uncertain operation only after checking the provider:

```python
# Select a record, then check its status with the payment provider.
reservation = guard.list_reservations(status="uncertain")[0]

# If the provider confirms execution:
guard.reconcile(reservation["id"], outcome="succeeded")

# Alternatively, only if the provider confirms no execution:
# guard.reconcile(reservation["id"], outcome="not_executed")
```

A process crash may leave a `pending` reservation. It is intentionally treated as a budget hold until reviewed. Reconciliation does not contact a payment provider and does not prove settlement; it records the operator's decision. Keep provider-side idempotency and transaction history as the source of truth. If the application restarts after a timeout or lost response, create a new `FinGuardrail` with the same SQLite database and namespace, inspect the recovered `pending`/`uncertain` reservation, and check the provider using the stored provider idempotency key. A blind retry with the same FinGuardrail key is rejected until the reservation is explicitly reconciled; do not choose `not_executed` merely because the response was lost. Repeating the same terminal reconciliation (`succeeded` after `succeeded`, or `not_executed` after `not_executed`) is an idempotent no-op; attempting to switch between those outcomes is rejected.

### Safe history retention

SQLite history can be pruned explicitly after a retention period. The operation is a dry run by default:

```python
# Preview eligible terminal records older than 90 days.
preview = guard.prune_history(older_than_days=90)

# Apply only after reviewing the preview.
result = guard.prune_history(older_than_days=90, dry_run=False)
```

Only old `committed` and `released` history rows are eligible. `pending` and `uncertain` reservations are never pruned. FinGuardrail keeps a compact SHA-256 idempotency-key tombstone for committed operations even after their detailed history row is deleted, so pruning does not make a previously used key reusable. These tombstones are retained indefinitely by default; this favors duplicate-execution safety over a strictly bounded database size.

### Reclaiming SQLite disk space

Deleting old history makes pages reusable by SQLite, but it does not necessarily shrink the database file on disk. Inspect reclaimable space first:

```python
preview = guard.compact_storage()  # read-only estimate
print(preview)
```

To rebuild the database file and reclaim unused pages, run this during a quiet maintenance window:

```python
result = guard.compact_storage(dry_run=False)
print(result["file_bytes_before"], result["file_bytes_after"])
```

This runs SQLite `VACUUM`. It may temporarily block other processes using the same database file and waits up to the configured SQLite timeout. Do not run it on every request; schedule it after meaningful history pruning and preferably during low traffic. Compaction preserves active reservations, namespace policies, and idempotency-key tombstones. It does not remove permanent idempotency tombstones, so that ledger can continue growing slowly.

## Audit events and decision history

FinGuardrail exposes a small structured event journal for reviewing policy decisions and reservation transitions:

```python
# Newest events for this FinGuardrail namespace.
for event in guard.list_events(limit=100):
    print(event)

# Filter blocked decisions by outcome or exact reason code.
blocked = guard.list_events(event_type="decision.blocked", outcome="blocked")
budget_blocks = guard.list_events(reason_code="daily_budget_exceeded")
reservation_history = guard.list_events(reservation_id=42)
```

Events include a timestamp, event type, outcome, a stable reason code where available, and an optional reservation ID. The journal records successful reservation creation, blocked policy decisions, and reservation status changes. It does not record raw recipient names, amounts, idempotency keys, function arguments, or provider responses.

With `SQLiteStore`, events persist in the same database and are isolated by namespace. Without SQLite, they remain in process memory and are lost when the process exits. A blocked-decision event is best-effort: if the audit database itself is unavailable, the original policy exception is preserved rather than replaced by a logging error.

Audit events are retained until explicitly pruned. Preview eligible events older than 365 days, then delete only after review:

```python
preview = guard.prune_events(older_than_days=365)
result = guard.prune_events(older_than_days=365, dry_run=False)
```

Event retention is separate from reservation-history retention. Pruning events does not alter reservations, budget totals, or idempotency-key tombstones. The journal is an operational audit aid, not a tamper-proof or cryptographically signed compliance log; anyone with write access to the SQLite file can alter it.

## Important limitations

FinGuardrail is a guardrail library, not a complete payment-security platform.

- Without `SQLiteStore`, budget, velocity, and idempotency state are local to one `FinGuardrail` instance. Separate instances do not share state, even in the same process; use one instance per budget or use a shared SQLite store.
- With `SQLiteStore`, reservations persist and coordinate processes sharing the same local database file.
- SQLite is single-host only; use a different shared-state backend for multi-machine deployments.
- The daily budget rolls over at the UTC calendar-day boundary.
- A successful wrapped call moves its reservation to `committed`.
- The protected function must await the provider operation and must not return while a payment is still running in a detached/background task. FinGuardrail commits the reservation when the wrapped function returns; it cannot track side effects that continue after that point. If background execution is required, use a separate durable job workflow with its own reservation, provider idempotency, and reconciliation.
- If a wrapped call raises or times out, its reservation moves to `uncertain` and continues consuming budget. A process crash can leave a reservation in `pending`.
- Pending and uncertain reservations are never released automatically. Check the payment provider or external system before reconciling an outcome.
- Use `guard.list_reservations()` to inspect recent records. Use `guard.reconcile(id, outcome="succeeded")` when the provider confirms execution, or `guard.reconcile(id, outcome="not_executed")` only when you have verified that it did not execute. The latter releases the budget hold and permits reuse of that reservation's idempotency key.
- Reconciliation is an operator decision; FinGuardrail cannot determine whether an external payment actually settled.
- The library does not provide authentication, identity verification, provider-side authorization, multi-host distributed locking, transaction settlement, or human approval workflows.
- Keep provider-side idempotency, authorization, limits, reconciliation, and any required human approval enabled.

Treat FinGuardrail as an additional defense layer. Review your threat model and retain provider-side controls, reconciliation, and any required human approval. SQLite is for one host; multi-host deployments need another shared-state backend.

## Compatibility

- Python 3.9+
- Pydantic 2+
- Synchronous and asynchronous decorated functions

## Development

```bash
git clone https://github.com/alekseynaumenko835-cell/fin-guardrail.git
cd fin-guardrail
python -m pip install -e ".[test]"
python -m pytest -q
```

The GitHub Actions test workflow runs the test suite on Python 3.9–3.13.

## Roadmap

The release checklist and current 0.5.0 status are tracked in [RELEASE_PLAN_0.5.0.md](RELEASE_PLAN_0.5.0.md).

- [x] Decimal-based math audit
- [x] Recipient allowlisting and transaction limits
- [x] Instance-local daily budget and velocity reservations
- [x] Idempotency-key checks
- [x] Reservation lifecycle states and manual reconciliation
- [x] Explicit SQLite history pruning with permanent idempotency tombstones
- [x] SQLite VACUUM maintenance with dry-run space estimates
- [x] Sync and async decorators
- [x] Optional SQLite persistence and same-host cross-process atomic reservations
- [x] Optional LangChain StructuredTool integration
- [x] Optional MCP Python SDK server-tool integration
- [ ] Native integrations for other popular AI-agent tool interfaces
- [ ] Human-in-the-loop approval hooks
- [x] Structured audit events, decision reason codes, and explicit event retention

Have an idea or a use case? [Open an issue](https://github.com/alekseynaumenko835-cell/fin-guardrail/issues/new/choose).

## Contributing

Contributions, bug reports, integration ideas, and thoughtful security reviews are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

If FinGuardrail is useful, consider giving the project a ⭐. It helps other developers discover it.

## Security

Please do not report exploitable vulnerabilities in public issues. See [SECURITY.md](SECURITY.md) for responsible disclosure guidance.

## License

FinGuardrail is released under the [MIT License](LICENSE).
