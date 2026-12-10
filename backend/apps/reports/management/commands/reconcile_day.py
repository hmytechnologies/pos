"""Print one EAT day's sales figures and check that they reconcile.

The restore test (deploy/restore-test.sh) runs this on the live database and on the
restored copy and compares the output; it is also safe to run on a live system at any
time. Exits non-zero when the day does not reconcile.
"""

import datetime as dt
import hashlib
import json
from decimal import Decimal
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.core.dates import today_eat
from apps.inventory.services import reconcile
from apps.payments.models import Payment
from apps.reports.services import (
    ZERO,
    SalesFilter,
    daily_summary,
    payment_summary,
    sales_detail,
)


def _day(value: str) -> dt.date:
    return dt.date.fromisoformat(value)


def _sales_digest(f: SalesFilter) -> tuple[int, Decimal, str]:
    """Count, net total and a SHA-256 over every sale of the day and its payments, so
    two databases that agree on the digest hold the same sales, not just the same sums."""
    digest = hashlib.sha256()
    count, net = 0, ZERO
    payments: dict[int, list[str]] = {}
    for p in Payment.objects.filter(sale__in=sales_detail(f)).order_by("id"):
        payments.setdefault(p.sale_id, []).append(
            f"{p.method_id}:{p.amount}:{p.tendered}:{p.change_given}:{p.is_reversal}"
        )
    for sale in sales_detail(f):
        count += 1
        net += sale.net  # type: ignore[attr-defined]
        digest.update(
            "|".join(
                [
                    sale.number,
                    sale.status,
                    str(sale.cashier_id),
                    sale.created_at.isoformat(),
                    str(sale.subtotal),
                    str(sale.discount_total),
                    str(sale.vat_total),
                    str(sale.total),
                    *payments.get(sale.pk, []),
                ]
            ).encode()
            + b"\n"
        )
    return count, net, digest.hexdigest()


def day_figures(day: dt.date) -> tuple[dict[str, Any], list[str]]:
    """The day's figures, and what does not reconcile (empty when all is well)."""
    f = SalesFilter(date_from=day, date_to=day)
    summary = daily_summary(f).totals
    count, detail_net, digest = _sales_digest(f)
    methods = payment_summary(f)
    payments_net = sum((m.net for m in methods), ZERO)
    unbalanced = reconcile()

    problems = []
    if count != summary.sale_count:
        problems.append(f"sales detail has {count} sales, daily summary {summary.sale_count}")
    if detail_net != summary.net:
        problems.append(f"sales detail net {detail_net} != daily summary net {summary.net}")
    if payments_net != summary.net:
        problems.append(f"payment summary net {payments_net} != daily summary net {summary.net}")
    if unbalanced:
        problems.append(f"stock balance != sum of movements for {len(unbalanced)} rows")

    figures = {
        "date": day.isoformat(),
        "daily_summary": {k: str(v) for k, v in vars(summary).items()},
        "sales_detail": {"count": count, "net": str(detail_net), "digest": digest},
        "payments": [
            {"method": m.method, "received": str(m.received), "reversed": str(m.reversed)}
            for m in methods
        ],
        "stock_ledger": "unbalanced" if unbalanced else "balanced",
    }
    return figures, problems


class Command(BaseCommand):
    help = "Print a day's sales figures as JSON and fail if they do not reconcile."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--date", type=_day, help="EAT date, YYYY-MM-DD (default: today)")

    def handle(self, *args: Any, **options: Any) -> None:
        figures, problems = day_figures(options["date"] or today_eat())
        self.stdout.write(json.dumps(figures, indent=2, sort_keys=True))
        if problems:
            raise CommandError("Does not reconcile: " + "; ".join(problems))
