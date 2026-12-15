# FinGuardrail 0.5.0 — Release Notes

**Status: Released on 2026-12-15.**

- GitHub tag: `v0.5.0`
- GitHub Release: https://github.com/alekseynaumenko835-cell/fin-guardrail/releases/tag/v0.5.0
- PyPI: https://pypi.org/project/fin-guardrail/0.5.0/
- Release commit: `cc3388f877ce4c0e200d83811c99c04e84e79a2f`

## Highlights

FinGuardrail is a deterministic application-level policy layer for financial tools used by AI agents. Version 0.5.0 makes the public product identity and Python API consistent.

- Product brand: **FinGuardrail**.
- Python package import: `finguardrail`.
- Main public class: `FinGuardrail`.
- CLI executable: `fin-guardrail`.
- PyPI distribution remains `fin-guardrail`; the install command is unchanged.
- Existing policy, reservation, idempotency, audit, SQLite, LangChain, and MCP behavior is covered by the release test suite.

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

## Upgrade

The distribution name and installation command do not change:

```bash
python -m pip install --upgrade fin-guardrail
```

Back up any SQLite ledger before upgrading. The rename does not intentionally change the SQLite schema or reservation data format. The CI upgrade-compatibility job installed the published 0.4.0 package, created a real SQLite ledger, then verified that 0.5.0 preserves spend, reservation state, audit history, and idempotency protection.

After upgrading, run:

```bash
fin-guardrail doctor --db ./var/ledger.sqlite3
```

Verify operational records against provider-side transaction history where relevant.

## Compatibility and scope

- Python: 3.9+
- Pydantic: `>=2,<3`
- LangChain integration: optional.
- MCP integration: optional; requires Python 3.11+.
- FinGuardrail is an application-level guardrail, not a sandbox, provider authorization system, or guarantee of exactly-once execution.

## Release verification

The release commit passed all 13 GitHub Actions jobs: Python 3.9–3.13 tests, lint, coverage, wheel/source-distribution build and clean installation, LangChain/MCP compatibility, and the real 0.4.0-to-0.5.0 SQLite upgrade-compatibility check.

The GitHub Release was published and the PyPI publication workflow completed successfully. The version 0.5.0 package is available from the PyPI release page linked above.
