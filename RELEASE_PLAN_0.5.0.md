# FinGuardrail 0.5.0 Release Plan

Status: IN PROGRESS — planning and repository inventory.

## Release objective

Make 0.5.0 the first consistently branded FinGuardrail release. Preserve the financial-policy behavior and operational safeguards already present in 0.4.0 while intentionally migrating the public Python API and CLI.

The published 0.4.0 distribution remains immutable and available. Do not create a tag, GitHub Release, or PyPI publication as part of implementation work.

## Repository baseline

- Repository: `alekseynaumenko835-cell/fin-guardrail`
- Distribution name: `fin-guardrail` (keep unchanged)
- Current main commit at plan creation: `5f63d92ec6a9c9b869d85e2593b8a6c4198a5ff6`
- Current Python package directory: `finguard/`
- Current main public class: `FinGuard`
- Current console command: `finguard`
- Current published version: `0.4.0`
- Working branch: `release/0.5.0-finguardrail`
- README-only PR #5 is open against main; review and decide whether to fold its documentation changes into this release branch.

## Naming decisions to verify before implementation

- Product branding: **FinGuardrail**.
- PyPI distribution: `fin-guardrail` (unchanged).
- Python import candidate: `finguardrail`; verify the exact PyPI project/namespace status before locking it.
- Public class candidate: `FinGuardrail`.
- Console command candidate: `fin-guardrail`.
- Legacy `finguard` import and `finguard` command should not be retained as compatibility aliases in 0.5.0 unless a deliberate migration decision changes this scope.

## Phase 1 — Inventory and API contract

- [x] Confirm the main branch baseline and create the dedicated 0.5.0 branch.
- [x] Inventory package modules, integration adapters, tests, examples, notebook, metadata, CI, and release docs.
- [ ] Verify the candidate import name before committing to it.
- [x] Record the current public exports, core policy fields, CLI commands, integration entry points, and optional-dependency boundaries in API_CONTRACT_0.5.0.md.
- [x] Identify the main old package/import/command references; a complete repository-wide replacement and historical-reference pass remains part of implementation.

## Phase 2 — Public identity migration

- [ ] Rename package directory from `finguard/` to the verified canonical import name.
- [ ] Rename the public class to `FinGuardrail` and update exports and type checks.
- [ ] Rename the CLI entry point and parser program name.
- [ ] Update internal markers, integration bridges, error messages, tests, examples, and notebook.
- [ ] Keep distribution name, repository URL, and historical 0.4.0 release record unchanged.
- [ ] Add explicit migration instructions from `finguard.FinGuard` / `finguard` to the new API.

## Phase 3 — Documentation and metadata

- [ ] Set package version to `0.5.0`.
- [ ] Rewrite README for FinGuardrail and the actual implemented behavior.
- [ ] Update SECURITY, CONTRIBUTING, CHANGELOG, examples, and notebook.
- [ ] Add 0.5.0 release notes and update the living release plan.
- [ ] Ensure documentation distinguishes application-level policy enforcement from provider authorization, sandboxing, and distributed exactly-once guarantees.

## Phase 4 — Regression and packaging verification

- [ ] Update tests for the new package, class, and CLI names.
- [ ] Add checks that the old import and CLI entry point are absent from the 0.5.0 artifacts.
- [ ] Preserve and run all existing core, SQLite recovery, idempotency, audit, CLI, LangChain, and MCP tests.
- [ ] Run Python 3.9–3.13 test matrix and Ruff.
- [ ] Update CI archive inspection and coverage target for the new package path.
- [ ] Build wheel and sdist; inspect both archives.
- [ ] Install both artifacts into clean environments and verify imports, metadata, entry point, and optional integrations.

## Phase 5 — Release candidate and publication gates

- [ ] Open a pull request against main.
- [ ] Review the complete diff for API, compatibility, security, and documentation regressions.
- [ ] Require fresh green CI on the final candidate commit.
- [ ] Prepare final release notes and migration guide.
- [ ] Obtain separate explicit approval before creating tag `v0.5.0` and the GitHub Release.
- [ ] Obtain separate explicit approval before publishing to PyPI.
- [ ] Verify the published package from a clean environment.

## Release decision rule

0.5.0 is ready only when the canonical names are verified, all migration references are intentional, the full CI matrix is green on the final candidate, wheel and sdist install cleanly, and the migration guide accurately describes the breaking API changes.

Implementation work does not authorize publication. No tag, GitHub Release, or PyPI upload without separate explicit approval.
