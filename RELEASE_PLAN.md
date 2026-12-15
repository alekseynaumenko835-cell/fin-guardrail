# FinGuard 0.4.0 Release Plan

Living checklist for the hardening release after 0.3.0.

> **Status (2026-12-15): PR #4 MERGED; POST-MERGE CI GREEN; AWAITING RELEASE APPROVAL.** The 0.4.0 candidate is merged into `main` at `b7a163e4cda5535c28ffa1d07d0dcc8198ea47d7`. Post-merge workflow `49476715267` completed successfully with 12/12 jobs. Package metadata is `0.4.0`; candidate wheel and sdist passed archive inspection and clean installation before merge. No 0.4.0 tag, GitHub Release, or PyPI publication has been created.

## Release dashboard

| Area | Current state | Remaining gate |
|---|---|---|
| Core policy and reservations | Implemented and reviewed; 190-test suite green on the 0.4.0 candidate | Separate approval for release |
| SQLite persistence and recovery | Provider-path audit and failure-boundary tests completed; recovery docs reviewed | Separate approval for release |
| Agent integrations | LangChain/MCP adapter boundaries reviewed; pinned compatibility matrix green | Separate approval for release |
| Audit and operations | CLI, read-only doctor, retention, compaction, backup/restore and reconciliation reviewed | Separate approval for release |
| CI and packaging | Post-merge workflow `49476715267` on `main` commit `b7a163e4cda5535c28ffa1d07d0dcc8198ea47d7` passed 12/12 jobs. Candidate packaging checks inspected the wheel (12 entries) and sdist (30 entries), installed both separately in clean environments, and verified `fin-guardrail 0.4.0` metadata and `finguard` import. | Any further code change requires fresh CI |
| Versioning and publication | Changelog draft and 0.4.0 candidate metadata/artifacts verified; no tag or PyPI publish. PyPI workflow now requires manual dispatch with an exact tag and checks tag/package-version equality. | Separate explicit approval for GitHub Release/tag and PyPI publication |

## 1. Completed on the release-candidate branch

These changes are merged into `main` by PR #4; they are not yet in a published package.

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
- [x] Reject incomplete existing SQLite databases without recreating missing FinGuard tables; preserve the supported pre-status legacy reservation schema and verify that failed initialization leaves existing tables/data untouched.
- [x] Idempotency-key tombstones, explicit history pruning and dry-run-first SQLite compaction.
- [x] Structured audit events, reason-code filtering and minimized sensitive data.
- [x] CLI for reservations, events, doctor and reconciliation.
- [x] Provider idempotency-key context helper for sync and async calls.
- [x] Optional LangChain StructuredTool and MCP server-tool adapters, with integration tests.
- [x] MCP tests exercise registered server dispatch plus stdio and streamable-HTTP client round trips, including blocked calls, duplicate keys, interrupted calls and server disconnect.
- [x] LangChain tests cover sync/async invocation, protected copies, preserved configuration and the documented original-tool bypass boundary.
- [x] Runnable simulated-payment demo and expanded README/SECURITY documentation.
- [x] CI matrix for Python 3.9–3.13, lint and package build/install checks.
- [x] Idempotent repeated reconciliation: same terminal outcome is a no-op; conflicting outcome is rejected.
- [x] Add an unreleased 0.4.0 changelog draft with user-visible changes, compatibility notes and security limitations.
- [x] Validate direct SQLite reservation inputs (finite positive amounts and daily limits, positive integer rate limits, namespace, idempotency key and policy signature), with regression tests.
- [x] Align in-memory reservation timestamps and UTC-day accounting to one wall-clock reading; refresh the in-memory daily counter after UTC midnight, with regression tests.
- [x] Preserve 0.3.x SQLite policy-signature compatibility when canonicalizing approved-recipient order; equivalent legacy signatures are upgraded transactionally and covered by a regression test.
- [x] Cover provider-confirmed success followed by local commit-storage failure both before and after the committed state is persisted; verify the reservation remains held and duplicate retry is blocked until operator reconciliation.
- [x] Roll back in-memory reservation, spend accounting, active idempotency key and creation-event bookkeeping when the reservation audit event fails; verify provider is not called and a later retry succeeds.
- [x] Inject a SQLite audit-write failure while recording provider uncertainty; verify the status transition rolls back, the reservation remains `pending`, its spend hold and idempotency key remain occupied, blind retry is blocked, and operator reconciliation succeeds after the audit fault is removed.
- [x] Inject a SQLite audit-write failure during `reconcile(..., outcome="not_executed")`; verify the release transition and idempotency-key deletion roll back together, the pending hold and key continue blocking retries, and the key becomes reusable only after the audit fault is removed and reconciliation commits.

## 2. Verification evidence

- [x] Earlier candidate PR workflow: `49462659898`, head `947336757bb0a041ed47b7b048c697480f517730`; **8/8 jobs successful** (lint, build/install, coverage, Python 3.9–3.13).
- [x] Workflow `49464062448`, code head `40fff297ff769ea0e7a923ea53d5a3a1caf0ad80`; **8/8 jobs successful** after fixing the unused MCP test variable (lint, build/install, coverage, Python 3.9–3.13).
- [x] Verified candidate test suite on the latest head: **151 passed** on Python 3.13.18; total coverage **92%** (777 statements, 64 missed). LangChain adapter 100%, MCP adapter 91%, CLI 87%, SQLite storage 93%.
- [x] Clean dependency install resolved `pydantic 2.14.4`, `langchain-core 0.3.86`, and MCP SDK `2.3.0`; package build/install and public import passed.
- [x] Concurrent legacy-migration startup, partial-schema rollback, invalid/NULL reservation-state checks, provider-recovery tests, and callable-signature validation are included in the verified candidate suite.
- [x] Earlier recovery-test workflow: `49457369146`, head `ef2577e8e89e4bec480b251490a98344bb41f885`; all 8 jobs successful.
- [x] Workflow `49463888162` exposed one unused local variable in the MCP callable-object test; fixed in `e2c17b8`.
- [x] Earlier candidate head `4dffa95c3fac25a58028a396585c668a24b28f39` passed workflow `49464308211`; **8/8 jobs successful** (lint, build/install, coverage, Python 3.9–3.13). This run includes the README, SECURITY and release-plan documentation clarifications.
- [x] Candidate head `50ea8f3e16b9aca06539289885eab7336849b9e7` passed workflow `49466294236`; **8/8 jobs successful** (lint, build/install, coverage, Python 3.9–3.13). The coverage job reports **180 passed, 92% total coverage** (805 statements, 63 missed). This run includes direct SQLite input-validation tests and in-memory UTC-rollover fixes.
- [x] Candidate head `5d775057a4b9665d5e5b4a941475fba7d258d1a7` passed workflow `49466915581`; **8/8 jobs successful** (lint, build/install, coverage, Python 3.9–3.13). The coverage job reports **181 passed, 92% total coverage** (823 statements, 67 missed). This run includes the 0.3.x SQLite policy-signature compatibility fix and its regression test.
- [x] Candidate head `8d11ff8b2804642a0d6a82511873b87cde2da94a` passed workflow `49471920762` (CI #259); **12/12 jobs successful**. Coverage job reports **186 passed, 92% total coverage** (831 statements, 67 missed). Python 3.9 reports 176 passed and 10 skipped; Python 3.11 reports 186 passed. Lint, wheel build/clean install, and the pinned LangChain Core 0.3.0/1.9.5 × Python 3.11/3.13 compatibility matrix with MCP SDK 2.3.0 passed. This candidate includes the provider-success/local-commit-storage-failure regression test.
- [x] Candidate head `b1cc2b7ee0e79b4c005e1e01ebddd6cc24f40dc7` passed workflow `49472581904` (CI #263); **12/12 jobs successful**. Coverage job reports **187 passed, 92% total coverage** (846 statements, 67 missed). Python 3.9–3.13, lint, wheel build/clean install, and the pinned LangChain Core 0.3.0/1.9.5 × Python 3.11/3.13 compatibility matrix with MCP SDK 2.3.0 passed. This candidate includes rollback of an in-memory reservation if its creation audit event fails, plus a regression test proving the provider is not called and a retry can succeed.
- [x] Candidate head `efa2706da22532119d83315254e8e5f83f155284` passed workflow `49472782893` (CI #265); **12/12 jobs successful**. Coverage reports **187 passed, 92% total coverage** (846 statements, 67 missed). Python 3.9–3.13, lint, clean wheel build/install, and the pinned LangChain Core 0.3.0/1.9.5 × Python 3.11/3.13 compatibility matrix with MCP SDK 2.3.0 passed. This run verifies the release-plan documentation update after the in-memory audit rollback regression.
- [x] Candidate head `6bfb274aec43e7f6d0700a27bc9ec0a048eafa1d` passed workflow `49473260008` (CI #267); **12/12 jobs successful**. Coverage reports **188 passed, 92% total coverage** (846 statements, 65 missed). Python 3.9–3.13, lint, clean wheel build/install, and the pinned LangChain Core 0.3.0/1.9.5 × Python 3.11/3.13 compatibility matrix with MCP SDK 2.3.0 passed. This run includes SQLite fault injection proving a failed uncertainty-audit write leaves the reservation, spend hold and idempotency key pending/occupied until safe operator reconciliation.
- [x] Review final diff for API, compatibility, security and documentation regressions: compared the complete PR branch against `main`, reviewed the public API, storage lifecycle, CLI, LangChain/MCP adapters, security boundary, release metadata and user-facing docs. This is a maintainer-level code review, not an independent formal security audit.
- [x] Pass the pinned LangChain/MCP compatibility matrix: LangChain Core 0.3.0 and 1.9.5 on Python 3.11 and 3.13, with MCP SDK 2.3.0 minimum (MCP 2.0.0 excluded: its Client stdio API is incompatible with the current transport test).

Passing CI is evidence that the checked suite passes; it is not proof of production security or external-provider correctness. Each result applies only to its recorded commit. Any subsequent change creates a new candidate head and requires its own fresh green run before final candidate selection.

## 3. Remaining release blockers

### P0 — External-provider recovery and idempotency

- [x] Verified cross-process duplicate-key serialization: the SQLite test launches eight worker processes against one database with the same idempotency key and asserts exactly one successful protected call, one committed reservation and one budget charge. `BEGIN IMMEDIATE` serializes the reservation transaction and the `(namespace, key_hash)` primary key provides a second uniqueness boundary. This verifies same-host SQLite contention; it does not extend SQLite support to multi-host deployments.
- [x] Complete a boundary-by-boundary review from reservation creation through provider execution and local status commit. Verified that the SQLite reservation, idempotency-key row and creation audit event commit atomically before the provider is called; any failure in that transaction prevents provider execution.
- [x] Verify provider-call exceptions/timeouts and async cancellation leave a conservative `uncertain` hold; if the uncertainty status/audit write fails, the transaction rolls back and the original `pending` hold and key remain. Blind retries remain blocked.
- [x] Verify provider success followed by a local commit failure both before and after the status write: FinGuard raises a state-conflict error, preserves the budget hold/key, and requires operator reconciliation before any retry.
- [x] Verify abrupt process termination immediately after simulated provider success but before the local `committed` transition: restart recovers the `pending` reservation and original key; retry is blocked until provider-side verification and reconciliation.
- [x] Verify audit-write failure during `not_executed` reconciliation rolls back the release and key deletion together; the hold remains until a later verified reconciliation succeeds.
- [x] Map the complete recovery boundaries covered by the tests: reservation/audit atomicity, provider timeout/exception, async cancellation, lost response, crash after external success, local commit failure before/after durable status update, uncertainty-audit failure, and reconciliation-audit failure. This is a code-and-test audit of the documented wrapper path, not a guarantee of exactly-once execution across a network or a formal security audit.
- [x] Test application restart after a simulated provider-success/lost-response window: the `uncertain` hold and original key survive; a blind retry is blocked before reaching the provider. Provider lookup/reconciliation is still required before deciding the next action.
- [x] Test reconciliation of uncertain records, including repeated identical and conflicting operator decisions, in memory and SQLite.
- [x] Verify restart recovery for a process-crash `pending` reservation (the subprocess exits abruptly; the next SQLite-backed instance recovers the hold and original key). The same operator workflow is documented for `pending` and `uncertain` records.
- [x] Document that provider-side idempotency is mandatory for safe retries; FinGuard does not promise distributed exactly-once execution.
- [x] Document the provider-adapter pattern and `get_current_idempotency_key()` limitations, including child-task context inheritance and detached-work caveat.

### P0 — Release quality and compatibility

- [x] Complete static review of public API/error-code stability and optional dependency behavior: exported symbols, stable error-code tests, sync/async wrappers, positional/keyword-only/default binding, context-local idempotency keys, adapter schemas and lazy optional imports were inspected. CI exercises Python 3.9–3.13 and the current LangChain/MCP dependency versions.
- [x] Final compatibility/API stability sign-off on the 0.4.0 candidate: public exports, signatures, reserved idempotency-key behavior, stable error codes, sync/async wrappers, optional dependency boundaries, CLI commands and adapter schemas reviewed; Python 3.9–3.13 and the pinned LangChain/MCP matrix passed. No breaking API change was found in the reviewed public surface.
- [x] Confirm the expanded LangChain range (`langchain-core>=0.3.0,<2.0.0`) using the pinned compatibility matrix; constrain Pydantic to v2 (`pydantic>=2.0.0,<3.0.0`) and verify both adapters against Pydantic 2.14.4.
- [x] Run the complete suite and inspect coverage on the 0.4.0 candidate: 190 passed; 92% coverage (853 statements, 65 missed) on CI #286.
- [x] Review CLI behavior, read-only doctor and migration compatibility; document SQLite online backup/restore, sensitive ledger handling and point-in-time reconciliation, with a backup-integrity regression test.
- [x] Review security-boundary documentation and adapter behavior: LangChain returns protected copies and MCP protects registered dispatch only; direct provider routes, original tool references, database write access and multi-host limits are explicitly outside the boundary. README and SECURITY guidance state these limitations. This is a scope/documentation review, not a formal security audit.

- [x] Review the changelog and release-facing README/SECURITY/CLI documentation against the exported public API and current LangChain/MCP adapters; examples and CLI flags were cross-checked. Final API stability sign-off on the 0.4.0 candidate is recorded above.

### P0 — Prepare and publish 0.4.0

- [x] Add a changelog draft with user-visible changes, migration notes and limitations (`CHANGELOG.md`; explicitly marked Unreleased).
- [x] Set `pyproject.toml` to `0.4.0` on the draft candidate branch after completing the provider-recovery audit and reviewing the current compatibility matrix. This is candidate metadata only; it is not a release or publication.
- [x] Build wheel and source distribution; inspect required package files in both archives; install each into a separate clean environment and verify package metadata plus `finguard.FinGuard` import. CI #286 passed.
- [x] Obtain explicit maintainer approval, mark PR #4 ready, and merge it into `main` (merge commit `b7a163e4cda5535c28ffa1d07d0dcc8198ea47d7`).
- [ ] Obtain separate explicit approval, then create the `v0.4.0` tag/GitHub Release and release notes.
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

**Current decision: MERGED CANDIDATE VERIFIED — NOT RELEASED.** PR #4 is merged and post-merge CI is green. The PyPI workflow no longer publishes automatically when a GitHub Release is published; it requires a manual workflow dispatch with an exact tag and rejects tag/package-version mismatches. Remaining gates: separate explicit approval for the `v0.4.0` tag/GitHub Release, separate explicit approval to run the PyPI workflow, then clean-install verification of the published package.

- [x] Candidate head `fa4c5638717a1064ac07b49404542f1a4c8fe4e6` passed workflow `49473655819` (CI #271); **12/12 jobs successful**. Coverage reports **189 passed, 92% total coverage** (846 statements, 65 missed). Python 3.9–3.13, lint, clean wheel build/install, and the pinned LangChain Core 0.3.0/1.9.5 × Python 3.11/3.13 compatibility matrix with MCP SDK 2.3.0 passed. This candidate includes the reconciliation-audit fault-injection regression test, proving a failed release audit cannot free the budget hold or idempotency key.

- [x] Documentation head `430da98ca1427cac54ed20a4a088b761b63861bd` passed workflow `49473844248` (CI #272); **12/12 jobs successful**. Coverage confirms **189 passed, 92% total coverage** (846 statements, 65 missed). Python 3.9–3.13, lint, clean wheel build/install, and the pinned LangChain/MCP compatibility matrix passed.

- [x] Candidate head `3200a9f73b7dd25bebe964e128de408f55b9bb05` passed workflow `49474021849` (CI #273); **12/12 jobs successful**. Coverage: **189 passed, 92%** (846 statements, 65 missed). Python 3.9–3.13, lint, pinned LangChain/MCP compatibility matrix, wheel and source-distribution build, and clean wheel installation/import passed. This remains a 0.3.0-versioned release-candidate branch; final 0.4.0 artifacts have not yet been built.


- [x] Candidate head `dc1b724192ef2e0e48bb22c12b4d2ec66c44b8c8` passed workflow `49474388250` (CI #275); **12/12 jobs successful**. Python 3.9–3.13, lint, coverage, pinned LangChain/MCP compatibility matrix, wheel and source-distribution build, and clean wheel installation/import passed. This run includes the documented eight-process SQLite same-key concurrency test; it confirms same-host serialization only and does not imply multi-host SQLite support.

- [x] Latest documentation/candidate head `45b99a0cd5c00b04e72a043d5452ee4578751fd4` passed workflow `49474668790` (CI #276); **12/12 jobs successful**. Coverage, Python 3.9–3.13 tests, lint, pinned LangChain/MCP compatibility matrix, wheel + sdist build, and clean wheel installation/import passed. Package metadata is still 0.3.0; this is not final 0.4.0 artifact verification.


- [x] Candidate head `b52f6f8499c0f6151dd5adb071bcdffd5739b0de` passed workflow `49475203233` (CI #279); **12/12 jobs successful**. Coverage reports **190 passed, 92% total coverage** (853 statements, 65 missed). Python 3.9–3.13, lint, pinned LangChain/MCP compatibility matrix, wheel + sdist build, and clean wheel installation/import passed. This candidate includes fail-closed handling for incomplete SQLite schemas while preserving supported legacy migrations.


- [x] Provider-path audit sign-off on branch head before this documentation update: inspected `FinGuard._reserve`, sync/async wrappers, `SQLiteStore.reserve_with_id`, `set_status`, and reconciliation. The invariant is: durable reservation + idempotency key before provider call; never auto-retry an unknown outcome; never release a hold without verified non-execution; after provider success, a failed local commit is treated as success requiring reconciliation. Existing tests cover each listed failure boundary.

- [x] Began the `0.4.0` candidate on branch `hardening/0.4.0-core-audit` by setting package metadata to `0.4.0` in commit `2dcd68ebca2c26a55874ef8c23631c62066ffe60`. This commit requires its own fresh CI run; wheel/sdist inspection and clean installation are still outstanding. PR #4 remains Draft and no tag, merge, or PyPI publication has occurred.

- [x] Historical candidate head `acd6bda40112bf4a0a1c8c4e9b14f594bbc5fd1a` passed workflow `49475695496` (CI #284); **12/12 jobs successful**. The later CI #286 and #288 runs additionally verified archive contents and clean wheel/sdist installs; see the latest evidence above.

- [x] Final candidate workflow `49475855503` (CI #286) passed **12/12 jobs** on head `4a393c6e707f4b6183b84763c3c4e0113d73b2b6`. This run inspected wheel and sdist contents, installed both in separate clean virtual environments, verified `fin-guardrail 0.4.0` metadata and `finguard.FinGuard` import, and passed lint, Python 3.9–3.13, the LangChain/MCP matrix, and coverage (**190 passed; 92%, 853 statements, 65 missed**).

- [x] Documentation/changelog-updated candidate head `dbd05e3d967ca05b7d0c9244c9b459eb209116db` passed CI #288 (`49476081908`), **12/12 jobs**. Coverage: **190 passed; 92% (853 statements, 65 missed)**. The packaging job inspected the 0.4.0 wheel (12 entries) and sdist (30 entries), installed each separately in clean environments, and verified `fin-guardrail 0.4.0` metadata and `finguard.FinGuard` import from the installed environments. Python 3.9–3.13, LangChain/MCP compatibility matrix and lint all passed.
