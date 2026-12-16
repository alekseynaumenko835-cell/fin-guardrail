# FinGuardrail 0.6.0 Release Plan

**Status: PLANNING — not released.**  
**Current stable release:** 0.5.0  
**Target:** improve the developer experience and confidence of the existing MCP integration without expanding the security claims of the library.

## Product direction

FinGuardrail remains a local-first Python policy-enforcement library for financial AI-agent tool calls. Version 0.6.0 should make the existing capabilities easier to integrate, inspect, and verify. It should not add unrelated features merely to increase code size.

## Scope

### P0 — MCP integration that developers can run

- [x] Add a complete, self-contained MCP server/client example using the official MCP Python SDK.
- [x] Use a simulated financial action only; no broker, payment provider, live trade, or real money.
- [x] Demonstrate an allowed call, a policy-rejected call, and duplicate idempotency-key rejection.
- [x] Show the protected tool schema and explain that only calls routed through the registered protected tool are covered.
- [x] Document installation and exact run commands.

### P0 — Integration correctness

- [ ] Review the MCP adapter against the currently supported MCP SDK range.
- [x] Add regression coverage for schema generation and end-to-end failure behavior; existing tests cover sync/async tools.
- [x] Verify that rejected calls never invoke the simulated provider function.
- [x] Keep optional dependencies optional; base installation must not require MCP or LangChain.

### P1 — Audit usability

- [x] Add reservation-ID filtering to the Python audit API, SQLite query, and CLI.
- [x] Preserve existing positional arguments and validate reservation IDs.
- [x] Add in-memory, SQLite, and CLI regression tests.

### P1 — Release quality

- [ ] Run the full Python-version and optional-integration test matrix.
- [ ] Build wheel and source distribution and inspect their contents.
- [ ] Test installation of the built artifacts in a clean environment.
- [ ] Run the documented quickstart and MCP example from a clean environment.
- [ ] Update README, CHANGELOG, and release notes only after implementation is complete.

## Explicit non-goals

- No live payments, brokerage connections, or trading execution.
- No claim that FinGuardrail is a sandbox, complete security boundary, or payment processor.
- No multi-currency conversion or exchange-rate logic.
- No separately hosted FinGuardrail service; an MCP host process is used only when a developer chooses the MCP integration.
- No rename of the GitHub repository, PyPI distribution, or Python import.
- No release/version bump until tests and packaging checks pass.

## Acceptance criteria

- A developer can install the MCP extra and run the example by following the README alone.
- The example proves that policy rejection happens before the simulated side effect.
- Duplicate active idempotency keys are rejected.
- The base package installs and imports without optional integrations.
- All required CI jobs pass; package artifacts are built and inspected.
- Documentation accurately states the limits of the protection boundary.

## Release gate

Only after all acceptance criteria pass:

1. Set the package version to 0.6.0.
2. Update the changelog and release notes.
3. Merge the release PR into main.
4. Create the v0.6.0 GitHub release.
5. Publish fin-guardrail==0.6.0 to PyPI.
6. Verify the published artifacts and perform a clean-install smoke test.
