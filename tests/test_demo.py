import runpy
from pathlib import Path


def test_simulated_payment_demo_runs_without_a_real_provider(capsys):
    demo_path = (
        Path(__file__).resolve().parents[1]
        / "examples"
        / "simulated_payment.py"
    )

    runpy.run_path(str(demo_path), run_name="__main__")

    output = capsys.readouterr().out
    assert "Approved payment" in output
    assert "provider idempotency key: invoice-demo-001" in output
    assert "Provider calls actually made: 1" in output
    assert "recipient_not_allowed" in output
    assert "duplicate_idempotency_key" in output
    assert "daily_budget_exceeded" in output
