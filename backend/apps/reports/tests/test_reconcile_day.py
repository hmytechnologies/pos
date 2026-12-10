"""`manage.py reconcile_day`, the check the restore test runs on both databases (M18)."""

import json
from io import StringIO
from typing import Any

import pytest
from django.core.management import CommandError, call_command

from apps.inventory.models import StockBalance
from apps.reports.tests.test_reports import DAY, EVE, day, people  # noqa: F401

pytestmark = pytest.mark.django_db


def run(*args: str) -> dict[str, Any]:
    out = StringIO()
    call_command("reconcile_day", *args, stdout=out)
    result: dict[str, Any] = json.loads(out.getvalue())
    return result


def test_prints_the_days_figures(day):  # noqa: F811
    figures = run("--date", DAY)
    assert figures["date"] == DAY
    # Same figures as the daily summary test: 3 sales made, one voided.
    assert figures["daily_summary"]["sale_count"] == "3"
    assert figures["daily_summary"]["void_count"] == "1"
    assert figures["daily_summary"]["net"] == "8700.00"
    assert figures["sales_detail"]["count"] == 3
    assert figures["sales_detail"]["net"] == "8700.00"
    by_method = {p["method"]: p for p in figures["payments"]}
    assert by_method["cash"]["received"] == "8500.00"
    assert by_method["cash"]["reversed"] == "2500.00"
    assert figures["stock_ledger"] == "balanced"


def test_defaults_to_today_and_digest_tells_days_apart(day):  # noqa: F811
    # The clock is left at 09/12 12:00 EAT.
    assert run()["date"] == DAY
    assert run()["sales_detail"]["digest"] == run("--date", DAY)["sales_detail"]["digest"]
    assert run("--date", EVE)["sales_detail"]["digest"] != run()["sales_detail"]["digest"]


def test_empty_day_reconciles_to_zero(db):
    figures = run("--date", "2026-01-01")
    assert figures["daily_summary"]["net"] == "0.00"
    assert figures["sales_detail"]["count"] == 0


def test_unbalanced_stock_ledger_fails(day):  # noqa: F811
    balance = StockBalance.objects.filter(product=day["a"])
    qty = balance.get().qty
    balance.update(qty=qty + 1)
    with pytest.raises(CommandError, match="stock balance != sum of movements"):
        run("--date", DAY)
    balance.update(qty=qty)  # so the autouse ledger check after the test passes
