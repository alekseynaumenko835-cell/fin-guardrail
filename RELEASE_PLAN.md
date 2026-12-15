# FinGuard 0.4.0 Release Plan

Living checklist for the hardening release after 0.3.0.

> **Status (2026-12-15): NOT READY TO RELEASE.** Work is on draft PR #4, branch `hardening/0.4.0-core-audit`. PR is open and unmerged. `main` is unchanged. Package metadata remains `0.3.0`; 0.4.0 has not been published.

## Release dashboard

| Area | Current state | Remaining gate |
|---|---|---|
| Core policy and reservations | Implemented on PR branch | Final review |
| SQLite persistence and recovery | Implemented; edge-case audit ongoing | Finish provider/crash recovery audit |
| Agent integrations | LangChain and MCP adapters implemented | Review compatibility and bypass boundaries |
| Audit and operations | Events, CLI, doctor, retention and compaction implemented | Final operator-workflow review |
| CI and packaging | Latest PR CI passed 8/8 | Re-run on final candidate |
| Versioning and publication | Not started | Changelog, version bump, build, tag and publish |

## 1. Completed on the release-candidate branch

These changes are in PR #4, not in the published 0.3.0 package.

- [x] Deterministic recipient, amount, transaction-count, velocity and daily-budget policy checks.
- [x] Decimal-based arithmetic checks and stable machine-readable security error codes.
- [x] Sync/async protected calls with signature/default handling and explicit callable/signature validation.
- [x] Reject lazy generator and async-generator execution paths that could escape reservation accounting.
- [x] Reservation lifecycle: `pending`, `committed`, `uncertain`, `released`.
- [x] Conservative handling of exceptions, timeouts, cancellation and process crashes.
- [x] Explicit operator reconciliation; pending/uncertain reservations are not released automatically.
- [x] Same-host SQLite persistence, atomic reservation checks and cross-process concurrency tests.
- [x] SQLite lifecycle triggers, legacy migration coverage and doctor validation.
- [x] Serialize concurrent legacy migrations; reject partial schemas and invalid or NULL reservation states without silently rewriting data.
- [x] Idempotency-key tombstones, explicit history pruning and dry-run-first SQLite compaction.
- [x] Structured audit events, reason-code filtering and minimized sensitive data.
- [x] CLI for reservations, events, doctor and reconciliation.
- [x] Provider idempotency-key context helper for sync and async calls.
- [x] Optional LangChain StructuredTool and MCP server-tool adapters, with integration tests.
- [x] Runnable simulated-payment demo and expanded README/SECURITY documentation.
- [x] CI matrix for Python 3.9–3.13, lint and package build/install checks.
- [x] Idempotent repeated reconciliation: same terminal outcome is a no-op; conflicting outcome is rejected.

## 2. Verification evidence

- [x] Latest candidate PR workflow: `49461666563`, head `bd0f6f2a398a7beee98b1407dad24cfce532c523`; **8/8 jobs successful** (lint, build/install, coverage, Python 3.9–3.13).
- [x] Latest candidate test suite: **151 passed** on Python 3.13.18; total coverage **92%** (777 statements, 64 missed). LangChain adapter 100%, MCP adapter 91%, CLI 87%, SQLite storage 93%.
- [x] Latest clean dependency install resolved `pydantic 2.14.4`, `langchain-core 0.3.86`, and MCP SDK `2.3.0`; package build/install and public import passed.
- [x] Concurrent legacy-migration startup, partial-schema rollback, invalid/NULL reservation-state checks, provider-recovery tests, and callable-signature validation are included in the verified candidate suite.
- [x] Earlier recovery-test workflow: `49457369146`, head `ef2577e8e89e4bec480b251490a98344bb41f885`; all 8 jobs successful.
- [ ] Re-run the complete workflow after any further code or documentation changes before selecting the final candidate.
- [ ] Review final diff for API, compatibility, security and documentation regressions.

Passing CI is evidence that the checked suite passes; it is not proof of production security or external-provider correctness.

## 3. Remaining release blockers

### P0 — External-provider recovery and idempotency

- [ ] Audit every path from reservation creation through provider call to local commit; current tests cover timeout, async cancellation, lost response across restart and reconciliation, but the full path audit remains open.
- [ ] Test provider success followed by lost response, timeout, cancellation and process termination.
- [x] Test application restart after a simulated provider-success/lost-response window: the `uncertain` hold and original key survive; a blind retry is blocked before reaching the provider. Provider lookup/reconciliation is still required before deciding the next action.
- [x] Test reconciliation of uncertain records, including repeated identical and conflicting operator decisions, in memory and SQLite.
- [x] Verify restart recovery for a process-crash `pending` reservation (the subprocess exits abruptly; the next SQLite-backed instance recovers the hold and original key). The same operator workflow is documented for `pending` and `uncertain` records.
- [x] Document that provider-side idempotency is mandatory for safe retries; FinGuard does not promise distributed exactly-once execution.
- [x] Document the provider-adapter pattern and `get_current_idempotency_key()` limitations, including child-task context inheritance and detached-work caveat.

### P0 — Release quality and compatibility

- [ ] Complete review of public API/error-code stability, Python 3.9+ support and optional dependency behavior. Static review covers sync/async wrappers, positional/keyword-only/default binding, context-local idempotency keys, adapter schemas and lazy optional imports; CI has exercised Python 3.9–3.13 and the current LangChain/MCP dependency versions. Final compatibility and API stability sign-off remains open.
- [ ] Run the complete suite and inspect coverage on the final candidate.
- [ ] Review CLI behavior, read-only doctor, migration compatibility and backup/recovery guidance.
- [ ] Align README, SECURITY.md, examples and package metadata with actual capabilities.
- [ ] Final security-boundary review: direct provider routes, original tool references, database write access and multi-host limits remain explicit.

### P0 — Prepare and publish 0.4.0

- [ ] Add a changelog with user-visible changes, migration notes and limitations.
- [ ] Change `pyproject.toml` from `0.3.0` to `0.4.0` only after release-candidate approval.
- [ ] Build wheel and source distribution; inspect contents and install both in a clean environment.
- [ ] Obtain maintainer approval to mark PR #4 ready and merge it. Do not merge without explicit approval.
- [ ] After merge approval, create the `v0.4.0` tag/release and release notes.
- [ ] Publish to PyPI only after verifying tag, artifacts and publishing workflow.
- [ ] Install the published package in a clean environment and verify quickstart and demo.
- [ ] Announce the release and update docs/badges if needed.

## 4. Post-0.4.0 roadmap — not release blockers

- [ ] Human-in-the-loop approval hooks.
- [ ] Additional native agent/tool integrations beyond LangChain and MCP.
- [ ] Shared-state backend for multi-host deployments (SQLite remains single-host).
- [ ] More provider-specific examples and integration test harnesses.
- [ ] Adoption feedback, issue triage and docs improvements based on real users.

## 5. Release decision rule

0.4.0 is release-ready only when every P0 item is complete, final-candidate CI is green, package artifacts install cleanly, limitations are documented, and the maintainer explicitly approves merge and publication.

**Current decision: NOT READY.** The branch contains substantial implementation and passing CI, but provider-recovery audit and release preparation remain open.
