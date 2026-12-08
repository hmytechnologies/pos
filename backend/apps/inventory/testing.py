"""Helpers for tests in any app that changes stock."""

from .services import reconcile


def assert_ledger_balanced() -> None:
    """Every product's balance must equal the sum of its movement deltas."""
    bad = reconcile()
    assert not bad, f"Stock balance != sum of movements for (product, branch, balance, sum): {bad}"
