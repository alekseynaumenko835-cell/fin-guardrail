# Changelog

All notable changes to FinGuardrail are documented here.

## [0.5.0] — 2026-12-15

### Changed

- Rebranded the product from FinGuard to **FinGuardrail**.
- Renamed the Python import package from `finguard` to `finguardrail`.
- Renamed the public guard class from `FinGuard` to `FinGuardrail`.
- Renamed the console command from `finguard` to `fin-guardrail`.
- Kept the PyPI distribution name `fin-guardrail` and the SQLite schema unchanged.
- Made the public API rename an intentional breaking change; legacy import and CLI aliases are not included.

### Verification

- GitHub Actions: all 13 CI jobs passed on the release commit.
- Built wheel and source distribution installed successfully in clean environments.
- Python 3.9–3.13 test matrix, lint, coverage, LangChain/MCP compatibility, and the 0.4.0-to-0.5.0 SQLite upgrade-compatibility check passed.
- GitHub Release and PyPI publication completed successfully.

## [0.4.0] — 2026-12-15

FinGuard 0.4.0 added durable reservations, operator recovery, structured audit events, and optional agent-tool integrations.

### Added

- Explicit reservation lifecycle: `pending`, `committed`, `uncertain`, and `released`.
- SQLite-backed reservation persistence, same-host process coordination, recovery, and operator reconciliation.
- Provider idempotency-key context helper via `get_current_idempotency_key()`.
- Structured audit events with stable reason codes and namespace-scoped filtering.
- Reservation and audit-history retention controls, plus dry-run-first SQLite compaction.
- `finguard` CLI commands for reservations, events, database diagnostics, and reconciliation.
- Optional LangChain `StructuredTool` and official MCP SDK 2.3+ server-tool adapters.
- Runnable simulated-payment example and expanded integration, recovery, and concurrency tests.

### Changed

- Protected calls validate callable signatures and bind positional, keyword-only, and default arguments before policy evaluation.
- Lazy generator, async-generator, and awaitable results are rejected so execution cannot escape reservation accounting.
- Security violations expose stable machine-readable error codes.
- SQLite reservation state transitions are validated and protected by database triggers.
- Package build metadata uses the SPDX license expression format and a current setuptools build requirement.

### Security and operational notes

- FinGuard is an application-level guardrail, not a sandbox, reference monitor, or isolation boundary.
- LangChain returns protected tool copies; applications must expose only those copies to agents.
- MCP protection applies to calls dispatched through the registered protected tool; original function references and alternate routes remain outside that boundary.
- SQLite coordinates processes on one host, not multiple hosts.
- Provider-side authorization and idempotency remain necessary. FinGuard cannot guarantee exactly-once execution across a network boundary.
- Exceptions, timeouts, cancellation, or process loss can leave a reservation pending or uncertain. Operators must verify the provider's transaction record before reconciliation.
- Amounts are interpreted as USD; FinGuard does not perform currency conversion.

### Compatibility

- The base package supports Python 3.9 and newer with Pydantic v2 (`pydantic>=2.0.0,<3.0.0`); Pydantic v3 is not yet supported.
- The MCP integration requires Python 3.11 or newer and the official MCP SDK 2.3+.
- LangChain integration is optional and supports `langchain-core>=0.3.0,<2.0.0`.
- Existing SQLite reservations are migrated as committed to preserve previously accounted spend.

[0.5.0]: https://github.com/alekseynaumenko835-cell/fin-guardrail/releases/tag/v0.5.0
[0.4.0]: https://github.com/alekseynaumenko835-cell/fin-guardrail/releases/tag/v0.4.0
