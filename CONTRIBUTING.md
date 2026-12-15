# Contributing to FinGuardrail

Thanks for considering a contribution. Security-sensitive code benefits from careful, reviewable changes.

## Before you start

- Search existing issues and pull requests to avoid duplicate work.
- For a substantial change, open an issue first to discuss the problem and proposed approach.
- For security vulnerabilities, do not open a public issue. Follow [SECURITY.md](SECURITY.md).

## Local setup

FinGuardrail supports Python 3.9+.

```bash
git clone https://github.com/alekseynaumenko835-cell/fin-guardrail.git
cd fin-guardrail
python -m pip install -e ".[test]"
python -m pytest -q
```

## Pull request guidelines

1. Keep changes focused and explain the problem they solve.
2. Add or update tests for behavior changes, especially rejection paths and boundary conditions.
3. Do not weaken a security check merely to make a test pass.
4. Document operational limitations and behavior that callers need to understand.
5. Run the full test suite before submitting.
6. Describe compatibility or API changes clearly in the pull request.

## What makes a useful contribution?

- Reproducible bug reports with a minimal example.
- Tests for edge cases, concurrency, and failure behavior.
- Integrations that remain optional and do not silently bypass policy checks.
- Clear documentation of assumptions, failure modes, and threat boundaries.

By submitting a contribution, you agree that it may be distributed under the project's MIT License.
