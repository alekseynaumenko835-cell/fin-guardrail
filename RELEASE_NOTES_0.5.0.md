# FinGuardrail 0.5.0 — Release Candidate

> **Status:** Draft release notes. Version 0.5.0 has not been merged, tagged, or published. These notes describe the intended breaking rename and must be reviewed before release.

## Highlights

- Rebrand the product from **FinGuard** to **FinGuardrail**.
- Rename the Python import package from `finguard` to `finguardrail`.
- Rename the main public class from `FinGuard` to `FinGuardrail`.
- Rename the command-line executable from `finguard` to `fin-guardrail`.
- Keep the PyPI distribution name `fin-guardrail`; the installation command remains unchanged.
- Preserve the existing financial-policy, reservation, idempotency, audit, SQLite, LangChain, and MCP behavior as covered by the candidate test suite.

## Breaking changes

Update Python imports:

```python
# 0.4.0
from finguard import AgentSecurityPolicy, FinGuard

# 0.5.0
from finguardrail import AgentSecurityPolicy, FinGuardrail
```

Update command-line invocations:

```bash
# 0.4.0
finguard reservations --db ./var/ledger.sqlite3

# 0.5.0
fin-guardrail reservations --db ./var/ledger.sqlite3
```

The old `finguard` import package and `finguard` executable are intentionally not provided as compatibility aliases in 0.5.0.

## Upgrade notes

The distribution name and installation command do not change:

```bash
python -m pip install --upgrade fin-guardrail
```

Before upgrading, back up any SQLite ledger. The rename does not intentionally change the SQLite schema or reservation data format. CI installs the published `fin-guardrail==0.4.0` package in an isolated target, creates a real SQLite ledger using the 0.4.0 API, then installs the 0.5.0 candidate and verifies that spend, reservation state, audit history, and idempotency protection are preserved. Run the new `fin-guardrail doctor --db PATH` command after upgrading and verify the ledger against provider-side records where relevant.

## Compatibility and scope

- Python: 3.9+
- Pydantic: `>=2,<3`
- LangChain integration remains optional.
- MCP integration remains optional and requires Python 3.11+.
- FinGuardrail remains an application-level policy guard, not a sandbox, provider authorization system, or guarantee of exactly-once execution.

## Candidate verification

The latest candidate commit `6d1736cd5494087d0cd780a325643128624226e4` passed all 13 GitHub Actions jobs. This includes the Python 3.9–3.13 test matrix, lint, coverage, wheel/sdist build and clean installation, LangChain/MCP compatibility, and the real 0.4.0-to-0.5.0 SQLite upgrade-compatibility job.

Any later source or workflow changes require a fresh CI run.

## Publication

No merge to `main`, `v0.5.0` tag, GitHub Release, or PyPI upload has been performed.
