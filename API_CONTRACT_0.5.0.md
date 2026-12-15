# FinGuardrail 0.5.0 — Public API Contract

**Status: Released.** This document describes the public API shipped in PyPI version 0.5.0.

## 1. Canonical naming

| Surface | 0.5.0 name |
|---|---|
| Product | FinGuardrail |
| PyPI distribution | `fin-guardrail` |
| Python import package | `finguardrail` |
| Main guard class | `FinGuardrail` |
| CLI executable | `fin-guardrail` |
| GitHub repository | `fin-guardrail` |

The old `finguard` import package and `finguard` executable are removed from the 0.5.0 artifacts. No compatibility alias is included. The 0.4.0 release remains available and unchanged.

## 2. Core public exports

- `AgentSecurityPolicy`
- `FinGuardrail`
- `SecurityViolation`
- `MathAuditError`
- `SQLiteStore`
- `get_current_idempotency_key`

Example:

```python
from decimal import Decimal
from finguardrail import (
    AgentSecurityPolicy,
    FinGuardrail,
    SecurityViolation,
    SQLiteStore,
    get_current_idempotency_key,
)
```

## 3. Core behavior

### AgentSecurityPolicy

Preserve the immutable Pydantic v2 policy model and its validated fields:

- `max_single_tx_usd` — positive finite Decimal; default 1000.00.
- `max_daily_spend_usd` — positive finite Decimal; default 5000.00.
- `max_tx_per_minute` — positive integer; default 3.
- `approved_recipients` — required, non-empty tuple of unique non-empty strings.

Unknown fields remain forbidden. Boolean values are not accepted as numeric limits.

### FinGuardrail

Constructor:

```python
FinGuardrail(
    policy: AgentSecurityPolicy,
    store: SQLiteStore | None = None,
    namespace: str = "default",
)
```

Public behavior includes:

- `protect` for wrapping synchronous and asynchronous functions.
- `verify_math` for deterministic arithmetic comparison.
- `daily_spent` property.
- `list_events` and `list_reservations`.
- Reservation lifecycle and reconciliation behavior.
- Stable machine-readable `SecurityViolation.code` values.

### SQLiteStore and persistence

SQLite persistence coordinates processes on one host. Existing 0.4.0 databases remain readable by 0.5.0. The package rename does not reset or discard user ledgers.

### Idempotency

`get_current_idempotency_key()` remains context-local and works across asynchronous calls. The wrapper consumes the optional `idempotency_key` keyword rather than forwarding it to the wrapped business function.

## 4. Optional integrations

### LangChain

Module: `finguardrail.integrations.langchain`

- `protect_langchain_tool(guard, tool)`
- `protect_langchain_tools(guard, tools)`

The integration returns protected copies of supported StructuredTool objects; applications must give agents only those protected copies.

### MCP

Module: `finguardrail.integrations.mcp`

- `protect_mcp_tool(guard, server, *, name=None, title=None, description=None, annotations=None, icons=None, meta=None, structured_output=None)`

The integration protects calls dispatched through the registered protected tool. It does not intercept other routes or direct access to the original function/provider.

## 5. CLI contract

Executable: `fin-guardrail`

- `reservations --db PATH [--namespace NAME] [--status STATUS] [--limit N]`
- `events --db PATH [--namespace NAME] [--event-type TYPE] [--outcome OUTCOME] [--reason-code CODE] [--limit N]`
- `doctor --db PATH [--namespace NAME]`
- `reconcile --db PATH [--namespace NAME] RESERVATION_ID --outcome succeeded|not_executed`

Safety behavior: missing databases are not silently created; `doctor` is read-only; raw idempotency keys are never printed; reconciliation is an explicit operator action and does not contact a payment provider.

## 6. Error and compatibility contract

- `SecurityViolation` exposes a stable `code` field.
- `MathAuditError` remains a `SecurityViolation` subtype with code `math_audit_failed`.
- Python >=3.9 and Pydantic >=2,<3.
- LangChain and MCP extras remain optional; MCP requires Python >=3.11.
- Distribution name remains `fin-guardrail`.

## 7. Breaking change and migration

```python
# 0.4.0
from finguard import FinGuard

# 0.5.0
from finguardrail import FinGuardrail
```

Install/upgrade command:

```bash
python -m pip install --upgrade fin-guardrail
```

The old import and CLI names are not aliased in 0.5.0. Historical 0.4.0 release records may mention them to explain migration.
