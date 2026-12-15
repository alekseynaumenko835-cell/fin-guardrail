# FinGuardrail 0.5.0 Release Plan

Status: IMPLEMENTATION COMPLETE; latest candidate CI passed 13/13 jobs on `e2fa1b0f32e21606eb03344352ad40a7b15fd4f0`, including a real upgrade test from the published 0.4.0 package. Remaining release blockers: final diff review and independent confirmation of the `finguardrail` import namespace.

## Release objective

Make 0.5.0 the first consistently branded FinGuardrail release. Preserve the financial-policy behavior and operational safeguards from 0.4.0 while intentionally migrating the public Python API and CLI.

The published 0.4.0 distribution remains immutable. No tag, GitHub Release, merge to `main`, or PyPI publication is authorized by implementation work.

## Fixed naming decisions

- Product brand: **FinGuardrail**.
- GitHub repository: `alekseynaumenko835-cell/fin-guardrail` (unchanged).
- PyPI distribution: `fin-guardrail` (unchanged).
- Python import: `finguardrail`.
- Public class: `FinGuardrail`.
- Console command: `fin-guardrail`.
- Old `finguard` import and `finguard` executable are intentionally absent from 0.5.0; no aliases.
- Published 0.4.0 remains untouched.

## Phase 1 — Inventory and API contract

- [x] Confirm main baseline and create dedicated branch.
- [ ] Obtain conclusive PyPI namespace availability confirmation for `finguardrail`; public search did not surface a project, but the direct JSON endpoint could not be independently retrieved.
- [x] Record public exports, policy fields, CLI, integrations, and dependency boundaries in `API_CONTRACT_0.5.0.md`.
- [x] Audit original 0.4.0 package modules and identify migration scope.

## Phase 2 — Public identity migration

- [x] Create `finguardrail/` package and remove old `finguard/` source directory from the release branch.
- [x] Rename public class to `FinGuardrail` and update exports/type checks.
- [x] Rename console entry point and parser program name to `fin-guardrail`.
- [x] Update internal markers, integration bridges, tests, examples, and notebook.
- [x] Keep distribution name and repository URL unchanged.
- [x] Add README migration instructions from 0.4.0.

## Phase 3 — Documentation and metadata

- [x] Set package version to `0.5.0`.
- [x] Update README and release-plan link.
- [x] Correct historical 0.4.0 changelog and release-note status.
- [x] Update SECURITY and CONTRIBUTING product references.
- [x] Review release-facing documentation and active source/test files for old branding; remaining `FinGuard`/`finguard` references are confined to the archived 0.4.0 release record and explicit migration instructions.
- [x] Draft `RELEASE_NOTES_0.5.0.md`; it is explicitly marked as a release candidate and not a published release. Final approval still depends on naming verification and final diff review.
- [x] Document that this remains an application-level guardrail, not a sandbox or provider authorization system.

## Phase 4 — Regression and packaging verification

- [x] Migrate tests to new package/class/CLI.
- [x] Run core, SQLite, idempotency, audit, CLI, LangChain, and MCP regression suites.
- [x] Python 3.9–3.13 matrix passed on commit `028dab3944c9afdbe07c7be32b69965f431a0af7`.
- [x] Ruff, coverage, LangChain/MCP compatibility jobs passed on that commit.
- [x] Wheel and sdist build/install passed on that commit.
- [x] Verify explicit archive assertions excluding the legacy package and CLI; the updated workflow passed on commit `c718d8a8863b04ae258fa5897cc4fd1cf6784f7b`.
- [x] Full CI passed on candidate commit `d8b1b5cbfa577ac6fb312f0e3319240c9c37ad62` (12/12 jobs).
- [x] Add a regression test using a manually reconstructed 0.4.0-schema-compatible SQLite fixture.
- [x] Add CI upgrade compatibility: install the published `fin-guardrail==0.4.0` package in an isolated target, create a real SQLite ledger with the 0.4.0 API, then install the 0.5.0 candidate and verify spend, reservation, audit history, and idempotency behavior. The `upgrade-compatibility` job passed.

## Phase 5 — Release candidate and publication gates

- [x] Open draft PR #6 against main.
- [ ] Review complete final diff for API, compatibility, security, and documentation regressions.
- [ ] Obtain conclusive canonical import namespace confirmation.
- [x] Require fresh green CI on the current candidate commit `e2fa1b0f32e21606eb03344352ad40a7b15fd4f0`; all 13 jobs passed, including upgrade compatibility and release-notes validation.
- [x] Prepare draft release notes and migration instructions; final review remains pending.
- [ ] Obtain separate explicit approval before creating tag `v0.5.0` and GitHub Release.
- [ ] Obtain separate explicit approval before publishing to PyPI.
- [ ] Verify the published package from a clean environment.

## Audited compatibility facts

The normalized source comparison of 0.4.0 `finguard/storage.py` against 0.5.0 `finguardrail/storage.py`, after reversing only the package/class-name substitutions, produced no line differences. The same comparison for the core `__init__.py` produced no line differences. This supports that the core implementation and SQLite schema were not otherwise changed. In addition, CI now creates a ledger using the published 0.4.0 package and verifies that the 0.5.0 candidate reads and preserves its data.

## Release decision rule

0.5.0 is ready only when canonical naming is verified, all historical references are intentional, the real 0.4.0-to-0.5.0 database upgrade test passes, the archive excludes legacy package/CLI names, and fresh CI is green on the final candidate. No merge, tag, GitHub Release, or PyPI upload without separate explicit approval.
