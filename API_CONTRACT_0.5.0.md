# FinGuardrail 0.5.0 — Public API Contract

Status: IMPLEMENTED CANDIDATE CONTRACT. The package/class/CLI migration is implemented on the 0.5.0 branch and covered by CI. The canonical `finguardrail` import namespace still requires independent availability verification before release.

## 1. Naming

| Surface | 0.5.0 target |
|---|---|
| Product | FinGuardrail |
| PyPI distribution | `fin-guardrail` (unchanged) |
| Python import package | `finguardrail` (candidate; registry check pending) |
| Main guard class | `FinGuardrail` |
| CLI executable | `fin-guardrail` |
| GitHub repository | `fin-guardrail` (unchanged) |

The old `finguard` import and `finguard` executable are removed from the 0.5.0 artifacts. No compatibility alias is planned. The 0.4.0 release remains available and unchanged.

## 2. Core public exports

Preserve the current 0.4.0 public surface, changing only the guard class name:

- `AgentSecurityPolicy`
- `FinGuardrail` (renamed from `FinGuard`)
- `SecurityViolation`
- `MathAuditError`
- `SQLiteStore`
- `get_current_idempotency_key`

Target import example:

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

`MathAuditError` remains a public export for deterministic arithmetic-check failures.

## 3. Core behavior that must remain stable

### AgentSecurityPolicy

Preserve the current immutable Pydantic v2 policy model and fields:

- `max_single_tx_usd` — positive finite Decimal; default 1000.00.
- `max_daily_spend_usd` — positive finite Decimal; default 5000.00.
- `max_tx_per_minute` — positive integer; default 3.
- `approved_recipients` — required, non-empty tuple of unique non-empty strings.

Unknown fields remain forbidden. Boolean values must not be accepted as numeric limits.

### FinGuardrail

Preserve the current constructor contract:

```python
FinGuardrail(
    policy: AgentSecurityPolicy,
    store: SQLiteStore | None = None,
    namespace: str = "default",
)
```

Preserve current methods and semantics, including:

- `protect` for wrapping synchronous and asynchronous functions.
- `verify_math` for deterministic arithmetic comparison.
- `daily_spent` property.
- `list_events` and `list_reservations`.
- Reservation lifecycle and reconciliation behavior.
- Stable machine-readable `SecurityViolation.code` values.

The rename must not change enforcement behavior, exception semantics, reservation accounting, or database compatibility.

### SQLiteStore and persistence

Keep SQLite persistence and same-host multi-process coordination. Preserve the existing schema and migration behavior; do not silently reset, discard, or rewrite existing user ledgers during the package rename. Existing 0.4.0 databases must remain readable by 0.5.0.

### Idempotency

Keep `get_current_idempotency_key()` context-local and preserve its behavior across asynchronous calls. The wrapper consumes the optional `idempotency_key` keyword rather than forwarding it to the wrapped business function.

## 4. Optional integrations

Keep optional dependencies optional.

### LangChain

Module: `finguardrail.integrations.langchain`

Public functions:

- `protect_langchain_tool(guard, tool)`
- `protect_langchain_tools(guard, tools)`

Preserve the behavior of returning protected copies of StructuredTool objects. Keep the original tools unchanged.

### MCP

Module: `finguardrail.integrations.mcp`

Public function:

- `protect_mcp_tool(guard, server, *, name=None, title=None, description=None, annotations=None, icons=None, meta=None, structured_output=None)`

Preserve official MCP SDK v2 integration behavior and Python 3.11+ dependency boundary.

## 5. CLI contract

Executable: `fin-guardrail`

Preserve subcommands:

- `reservations --db PATH [--namespace NAME] [--status STATUS] [--limit N]`
- `events --db PATH [--namespace NAME] [--event-type TYPE] [--outcome OUTCOME] [--reason-code CODE] [--limit N]`
- `doctor --db PATH [--namespace NAME]`
- `reconcile --db PATH [--namespace NAME] RESERVATION_ID --outcome succeeded|not_executed`

Preserve the safety behavior: missing databases are not silently created; doctor is read-only; raw idempotency keys are never printed; reconciliation remains an explicit operator action and does not contact a payment provider.

## 6. Error and compatibility contract

- Keep `SecurityViolation` and its stable `code` field.
- Keep `MathAuditError` as a SecurityViolation subtype with code `math_audit_failed`.
- Preserve existing reason/error codes and test them as API.
- Keep Python >=3.9 and Pydantic >=2,<3.
- Keep LangChain extra optional; keep MCP extra optional and restricted to Python >=3.11.
- Keep distribution name `fin-guardrail`, extras `test`, `langchain`, and `mcp`.

## 7. Breaking change and migration

0.5.0 is a deliberate breaking import/API rename:

- `from finguard import FinGuard` becomes `from finguardrail import FinGuardrail`.
- `finguard` command becomes `fin-guardrail`.
- Integration imports move under `finguardrail.integrations`.

Install/upgrade command remains:

```bash
python -m pip install --upgrade fin-guardrail
```

No automatic import alias is included. Historical 0.4.0 release notes may mention the old names solely to explain migration.

## 8. Acceptance tests

- [x] Public `__all__` matches the agreed exports.
- [x] Old package and old CLI are absent from built wheel and sdist.
- [x] New package imports and CLI entry point work in clean environments.
- [x] Regression test opens a 0.4.0-schema SQLite database and verifies spend, reservation, audit, and idempotency state.
- [x] Core, idempotency, audit, reservation, CLI, LangChain, and MCP regression suites pass.
- [x] Stable exception codes remain covered by regression tests.
- [x] Python 3.9–3.13 CI matrix passes on candidate commit `6ffdb702edb436a0effd65bb48162a485de1a6ff`.
- [x] Wheel and sdist both install cleanly in isolated environments.
