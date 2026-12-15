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

Before upgrading, back up any SQLite ledger. The rename does not intentionally change the SQLite schema or reservation data format. The branch includes a regression test using a manually reconstructed 0.4.0-schema-compatible database fixture; it is not a database file captured from an actual 0.4.0 installation. Run the new `fin-guardrail doctor --db PATH` command after upgrading and verify the ledger against provider-side records where relevant.

## Compatibility and scope

- Python: 3.9+
- Pydantic: `>=2,<3`
- LangChain integration remains optional.
- MCP integration remains optional and requires Python 3.11+.
- FinGuardrail remains an application-level policy guard, not a sandbox, provider authorization system, or guarantee of exactly-once execution.

## Candidate verification

The candidate branch passed all 12 GitHub Actions jobs on commit `d8b1b5cbfa577ac6fb312f0e3319240c9c37ad62`. This includes the Python 3.9–3.13 test matrix, lint, coverage, package build/install, and LangChain/MCP compatibility checks.

This result applies to that commit. Any later source or workflow changes require a fresh CI run.

## Publication

No `v0.5.0` tag, GitHub Release, merge to `main`, or PyPI upload has been performed.
