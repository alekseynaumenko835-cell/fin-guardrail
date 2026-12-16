import subprocess
import sys
from pathlib import Path

import pytest


def test_mcp_simulated_payment_example_runs_end_to_end():
    try:
        import mcp  # noqa: F401
    except ImportError:
        pytest.skip("MCP SDK v2 is optional")

    project_root = Path(__file__).resolve().parents[1]
    example = project_root / "examples" / "mcp_simulated_payment.py"
    result = subprocess.run(
        [sys.executable, str(example)],
        cwd=str(project_root),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "Protected tool schema: PASS" in result.stdout
    assert "Allowed request: PASS" in result.stdout
    assert "Unapproved recipient rejected: PASS" in result.stdout
    assert "Duplicate idempotency key rejected: PASS" in result.stdout
    assert "Simulated provider called only once: PASS" in result.stdout
