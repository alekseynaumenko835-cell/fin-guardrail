# FinGuard 0.4.0

FinGuard 0.4.0 strengthens the deterministic guard layer between financial AI agents and the tools they can invoke. This release adds durable reservation lifecycle management, operator recovery workflows, structured audit events, and optional agent-tool integrations.

> **Release status:** Published to PyPI on 2026-12-15. This document records the historical 0.4.0 release; it is not the 0.5.0 release candidate.

## Highlights

- **Durable operation reservations:** SQLite-backed `pending`, `committed`, `uncertain`, and `released` states keep budget and idempotency holds across process restarts.
- **Conservative failure recovery:** Exceptions, timeouts, cancellation, process loss, and local commit failures do not silently free a potentially executed operation. Operators can inspect and reconcile reservations after verifying provider-side records.
- **Structured audit events:** Namespace-scoped events and stable reason codes make policy decisions and reservation transitions inspectable without recording raw recipient names, amounts, idempotency keys, function arguments, or provider responses.
- **Operational CLI:** Inspect reservations and events, run read-only database diagnostics, and reconcile verified outcomes.
- **Optional agent integrations:** Protect LangChain `StructuredTool` and official MCP server-tool dispatch paths.
- **Storage maintenance:** Dry-run-first reservation and audit retention, idempotency tombstones, and explicit SQLite compaction.
- **Expanded verification:** Recovery and fault-injection tests, same-host multi-process idempotency tests, Python 3.9–3.13 CI, pinned integration compatibility checks, and clean wheel/sdist installation checks.

## Compatibility

- Base package: Python 3.9+ and Pydantic v2 (`pydantic>=2,<3`).
- LangChain integration: optional; `langchain-core>=0.3,<2`.
- MCP integration: optional; official MCP SDK 2.3+ and Python 3.11+.
- Existing legacy SQLite reservations are migrated as committed so previously accounted spend remains accounted.

## Upgrade and operational notes

- Back up the SQLite database before upgrading. Use SQLite's online backup API and protect backups because they contain idempotency-key material.
- SQLite coordination is for processes sharing a local database on one host; it is not a multi-host distributed database.
- Provider-side authorization and idempotency are still required. FinGuard cannot guarantee exactly-once execution across a network boundary.
- After an unknown provider outcome, do not blindly retry. Verify the provider's transaction history before reconciling a pending or uncertain reservation.
- LangChain and MCP adapters protect only the registered/exposed routes. Do not expose original tool references or alternate provider paths to the agent.
- FinGuard is an application-level guardrail, not a sandbox, reference monitor, or complete payment-security platform.
- Amounts are interpreted as USD; FinGuard does not perform currency conversion.

## Installation

```bash
pip install fin-guardrail==0.4.0
```

Optional integrations:

```bash
pip install 'fin-guardrail[langchain]'
pip install 'fin-guardrail[mcp]'
```

For this release, import the library as `finguard`:

```python
from finguard import FinGuard
```
