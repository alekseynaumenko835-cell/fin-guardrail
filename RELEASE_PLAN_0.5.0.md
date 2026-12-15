# FinGuardrail 0.5.0 Release Record

**Status: RELEASED.** Version 0.5.0 is published on GitHub and PyPI.

- Product: **FinGuardrail**
- Repository: https://github.com/alekseynaumenko835-cell/fin-guardrail
- GitHub Release: https://github.com/alekseynaumenko835-cell/fin-guardrail/releases/tag/v0.5.0
- PyPI release: https://pypi.org/project/fin-guardrail/0.5.0/
- Release tag: `v0.5.0`
- Release commit: `cc3388f877ce4c0e200d83811c99c04e84e79a2f`

## Fixed naming decisions

| Surface | Canonical name |
|---|---|
| Product brand | FinGuardrail |
| GitHub repository | `fin-guardrail` (unchanged) |
| PyPI distribution | `fin-guardrail` (unchanged) |
| Python import | `finguardrail` |
| Main public class | `FinGuardrail` |
| CLI | `fin-guardrail` |

The old `finguard` import and `finguard` executable are intentionally absent from 0.5.0. The published 0.4.0 release remains unchanged.

## Release checklist

- [x] Confirm repository, distribution, import, class, and CLI names.
- [x] Implement the breaking public API rename.
- [x] Preserve the PyPI distribution name and SQLite data compatibility.
- [x] Update README migration instructions and examples.
- [x] Build wheel and source distribution.
- [x] Verify clean installations and archive contents.
- [x] Pass Python 3.9–3.13 test matrix.
- [x] Pass lint and coverage jobs.
- [x] Pass LangChain and MCP compatibility jobs.
- [x] Pass real 0.4.0-to-0.5.0 SQLite upgrade-compatibility test.
- [x] Merge release PR #6 into `main`.
- [x] Publish Git tag and GitHub Release `v0.5.0`.
- [x] Publish `fin-guardrail==0.5.0` to PyPI.
- [x] Confirm successful PyPI publication workflow.

## CI evidence

The release commit `cc3388f877ce4c0e200d83811c99c04e84e79a2f` passed all 13 jobs in GitHub Actions:

https://github.com/alekseynaumenko835-cell/fin-guardrail/actions/runs/49644643678

The PyPI publishing workflow completed successfully:

https://github.com/alekseynaumenko835-cell/fin-guardrail/actions/runs/49646097177

## Post-release follow-up

These are maintenance and product-quality tasks, not blockers to the 0.5.0 release:

- [ ] Install the published package in a fresh environment and smoke-test the documented import and CLI.
- [ ] Keep GitHub repository metadata, topics, and social preview aligned with the FinGuardrail positioning.
- [ ] Close or supersede stale documentation-only pull requests after reviewing their diffs.
- [ ] Collect external feedback before selecting the next feature scope.
