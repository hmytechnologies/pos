"""What a register session took: the X-report while it is open, and the closing summary
frozen when it closes (FR-052, FR-053, fiscal-ready 8).

A session owns the sales made in it and the voids done in it (D16). A sale voided later
still counts in the session that made it; the void, and the cash it paid back, count in
the voider's session, even when the sale was made in an earlier one. Both sets are
fixed once a session closes, so its report never changes afterwards.
"""

from collections import defaultdict
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

from django.db.models import Count, Sum

from apps.payments.models import Payment
from apps.sales.models import Sale, Void
from apps.store.models import PaymentMethod
from apps.tax.models import TaxCategory

from .models import RegisterSession

ZERO = Decimal("0.00")
_CATEGORY_ORDER = {c: i for i, c in enumerate(TaxCategory.values)}


def expected_cash(
    opening_float: Decimal, cash_received: Decimal, change_given: Decimal, cash_voided: Decimal
) -> Decimal:
    """Cash that should be in the drawer (FR-053). `cash_received` is what customers
    handed over, before change."""
    return opening_float + cash_received - change_given - cash_voided


@dataclass(frozen=True)
class MethodTotal:
    method: str  # PaymentMethod.Type
    name: str
    received: Decimal  # applied to this session's sales
    reversed: Decimal  # paid back by voids done in this session
    net: Decimal


@dataclass(frozen=True)
class TaxTotal:
    tax_category: str
    rate: Decimal
    gross: Decimal  # VAT-inclusive, after discounts, of this session's sales
    vat: Decimal
    voided_gross: Decimal  # of the sales voided in this session
    voided_vat: Decimal
    net_gross: Decimal
    net_vat: Decimal


@dataclass(frozen=True)
class SessionReport:
    opening_float: Decimal
    cash_received: Decimal
    change_given: Decimal
    cash_voided: Decimal
    expected_cash: Decimal
    sale_count: int  # sales made in this session, voided later or not
    sales_total: Decimal
    void_count: int  # voids done in this session
    voids_total: Decimal
    net_total: Decimal
    by_method: list[MethodTotal]
    by_tax: list[TaxTotal]

    def as_json(self) -> dict[str, Any]:
        """The report as JSON-safe data, amounts as decimal strings, for the snapshot."""

        def clean(value: Any) -> Any:
            if isinstance(value, Decimal):
                return str(value)
            if isinstance(value, list):
                return [clean(v) for v in value]
            if isinstance(value, dict):
                return {k: clean(v) for k, v in value.items()}
            return value

        data: dict[str, Any] = clean(asdict(self))
        return data


def _money(value: Decimal | None) -> Decimal:
    return ZERO if value is None else value


def session_report(session: RegisterSession) -> SessionReport:
    """Live figures for `session`. Lock the session row first when the result must not
    change before you use it (close does)."""
    sales = Sale.objects.filter(register_session=session)
    voids = Void.objects.filter(register_session=session)
    made = sales.aggregate(n=Count("id"), total=Sum("total"))
    undone = voids.aggregate(n=Count("id"), total=Sum("sale__total"))

    paid_in = {
        row["method"]: row
        for row in Payment.objects.filter(sale__register_session=session, is_reversal=False)
        .values("method")
        .annotate(amount=Sum("amount"), tendered=Sum("tendered"), change=Sum("change_given"))
    }
    paid_back = {
        row["method"]: row
        for row in Payment.objects.filter(sale__void__register_session=session, is_reversal=True)
        .values("method")
        .annotate(amount=Sum("amount"))
    }
    by_method: list[MethodTotal] = []
    cash_received = change_given = cash_voided = ZERO
    for method in PaymentMethod.objects.order_by("id"):
        into, back = paid_in.get(method.pk), paid_back.get(method.pk)
        if into is None and back is None and not method.is_active:
            continue
        received = _money(into and into["amount"])
        reversed_ = _money(back and back["amount"])
        by_method.append(
            MethodTotal(
                method=method.type,
                name=method.name,
                received=received,
                reversed=reversed_,
                net=received - reversed_,
            )
        )
        if method.type == PaymentMethod.Type.CASH:
            cash_received = _money(into and into["tendered"])
            change_given = _money(into and into["change"])
            cash_voided = reversed_

    return SessionReport(
        opening_float=session.opening_float,
        cash_received=cash_received,
        change_given=change_given,
        cash_voided=cash_voided,
        expected_cash=expected_cash(
            session.opening_float, cash_received, change_given, cash_voided
        ),
        sale_count=made["n"],
        sales_total=_money(made["total"]),
        void_count=undone["n"],
        voids_total=_money(undone["total"]),
        net_total=_money(made["total"]) - _money(undone["total"]),
        by_method=by_method,
        by_tax=_by_tax(
            sales.values_list("vat_breakdown", flat=True),
            voids.values_list("sale__vat_breakdown", flat=True),
        ),
    )


def _by_tax(sold: Any, voided: Any) -> list[TaxTotal]:
    """Sum the sales' VAT breakdowns per (category, rate); VAT was already worked out
    per sale and is only added up here (D6)."""
    sums: dict[tuple[str, Decimal], dict[str, Decimal]] = defaultdict(
        lambda: {"gross": ZERO, "vat": ZERO, "voided_gross": ZERO, "voided_vat": ZERO}
    )
    for prefix, breakdowns in (("", sold), ("voided_", voided)):
        for breakdown in breakdowns:
            for group in breakdown:
                row = sums[(group["tax_category"], Decimal(group["rate"]))]
                row[prefix + "gross"] += Decimal(group["gross"])
                row[prefix + "vat"] += Decimal(group["vat"])
    return [
        TaxTotal(
            tax_category=category,
            rate=rate,
            gross=row["gross"],
            vat=row["vat"],
            voided_gross=row["voided_gross"],
            voided_vat=row["voided_vat"],
            net_gross=row["gross"] - row["voided_gross"],
            net_vat=row["vat"] - row["voided_vat"],
        )
        for (category, rate), row in sorted(
            sums.items(), key=lambda kv: (_CATEGORY_ORDER.get(kv[0][0], 99), kv[0][1])
        )
    ]
