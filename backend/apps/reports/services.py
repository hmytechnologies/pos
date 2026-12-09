"""Sales reports, the dashboard and the setup checklist (FR-056..FR-060).

Every sales figure follows the PRD's calculation definitions (D19):

- gross: the VAT-inclusive line totals, before discounts, of every sale made in the
  period, voided later or not;
- discounts: the line and sale discounts of those sales;
- voids: what the voided ones among them came to, after their discounts;
- net: gross − discounts − voids, which is what the sales that stand came to.

A sale counts on the EAT date it was made. Voids are same-day only, so a void always
lands on the same day as its sale.
"""

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db.models import Case, Count, DecimalField, F, Max, Q, QuerySet, Sum, Value, When
from django.db.models.functions import TruncDate

from apps.accounts.models import User
from apps.accounts.permissions import Role
from apps.catalog.models import Product
from apps.core.dates import EAT, eat_day_bounds
from apps.inventory.services import low_stock
from apps.payments.models import Payment
from apps.registers.models import Register
from apps.sales.models import Sale, SaleLine, SaleStatus
from apps.store.models import PaymentMethod, Store
from apps.tax.models import TaxCategory
from apps.tax.services import NoTaxRateError, rate_for

ZERO = Decimal("0.00")
TOP_N = 10
VOIDED = Q(status=SaleStatus.VOIDED)
STANDS = Q(status=SaleStatus.COMPLETED)


def _money_field() -> "DecimalField[Decimal]":
    return DecimalField(max_digits=14, decimal_places=2)


@dataclass(frozen=True)
class SalesFilter:
    date_from: dt.date  # first EAT day, inclusive
    date_to: dt.date  # last EAT day, inclusive
    cashier: int | None = None


def sales_in(f: SalesFilter) -> QuerySet[Sale]:
    """Sales made on the filter's EAT days (by its cashier), voided later or not."""
    start, end = eat_day_bounds(f.date_from, f.date_to)
    sales = Sale.objects.filter(created_at__gte=start, created_at__lt=end)
    if f.cashier is not None:
        sales = sales.filter(cashier_id=f.cashier)
    return sales


@dataclass(frozen=True)
class SalesTotals:
    sale_count: int  # sales made, voided later or not
    void_count: int
    transaction_count: int  # sales that stand: sale_count − void_count
    gross: Decimal
    discounts: Decimal
    voids: Decimal
    net: Decimal
    vat: Decimal  # in net sales


_TOTALS: dict[str, Any] = {
    "sale_count": Count("id"),
    "void_count": Count("id", filter=VOIDED),
    "gross": Sum("subtotal"),
    "discounts": Sum("discount_total"),
    "voids": Sum("total", filter=VOIDED),
    "net": Sum("total", filter=STANDS),
    "vat": Sum("vat_total", filter=STANDS),
}


def _totals(row: dict[str, Any] | None) -> SalesTotals:
    row = row or {}
    sales, voids = row.get("sale_count", 0), row.get("void_count", 0)
    money = {k: row.get(k) or ZERO for k in ("gross", "discounts", "voids", "net", "vat")}
    return SalesTotals(sale_count=sales, void_count=voids, transaction_count=sales - voids, **money)


def sales_totals(f: SalesFilter) -> SalesTotals:
    return _totals(sales_in(f).aggregate(**_TOTALS))


@dataclass(frozen=True)
class DayTotals(SalesTotals):
    date: dt.date


@dataclass(frozen=True)
class DailySummary:
    days: list[DayTotals]  # every day of the range, oldest first, days without sales as 0
    totals: SalesTotals


def daily_summary(f: SalesFilter) -> DailySummary:
    rows: dict[dt.date, dict[str, Any]] = {
        row["day"]: dict(row)
        for row in sales_in(f)
        .annotate(day=TruncDate("created_at", tzinfo=EAT))
        .values("day")
        .annotate(**_TOTALS)
    }
    days = []
    day = f.date_from
    while day <= f.date_to:
        days.append(DayTotals(date=day, **vars(_totals(rows.get(day)))))
        day += dt.timedelta(days=1)
    return DailySummary(days=days, totals=sales_totals(f))


def sales_detail(f: SalesFilter) -> QuerySet[Sale]:
    """The sales behind the daily summary, oldest first. `net` is the sale's total, or 0
    once voided."""
    net = Case(When(STANDS, then=F("total")), default=Value(ZERO), output_field=_money_field())
    return sales_in(f).select_related("cashier").annotate(net=net).order_by("created_at", "id")


@dataclass(frozen=True)
class MethodTotal:
    method: str  # PaymentMethod.Type
    name: str
    sale_count: int  # sales this method paid towards
    received: Decimal  # applied to the sales (cash after change)
    reversed: Decimal  # paid back by their voids
    net: Decimal


def payment_summary(f: SalesFilter) -> list[MethodTotal]:
    """Per payment method, what the filter's sales took and what their voids paid back.
    The nets add up to net sales."""
    rows = {
        row["method"]: row
        for row in Payment.objects.filter(sale__in=sales_in(f))
        .values("method")
        .annotate(
            received=Sum("amount", filter=Q(is_reversal=False)),
            reversed=Sum("amount", filter=Q(is_reversal=True)),
            sale_count=Count("sale", distinct=True, filter=Q(is_reversal=False)),
        )
    }
    out = []
    for method in PaymentMethod.objects.order_by("id"):
        row = rows.get(method.pk)
        if row is None and not method.is_active:
            continue
        received = (row and row["received"]) or ZERO
        reversed_ = (row and row["reversed"]) or ZERO
        out.append(
            MethodTotal(
                method=method.type,
                name=method.name,
                sale_count=row["sale_count"] if row else 0,
                received=received,
                reversed=reversed_,
                net=received - reversed_,
            )
        )
    return out


@dataclass(frozen=True)
class TopProduct:
    product: int
    sku: str
    name: str
    unit_code: str
    qty: Decimal
    value: Decimal  # VAT-inclusive, after discounts


def _top_products(f: SalesFilter) -> tuple[list[TopProduct], list[TopProduct]]:
    """The best sellers among the sales that stand, by qty and by value."""
    rows = (
        SaleLine.objects.filter(sale__in=sales_in(f).filter(STANDS))
        .values("product")
        .annotate(
            # The sale-line snapshots (BR-005), not the product's current values.
            sku=Max("sku"),
            name=Max("name"),
            unit=Max("unit_code"),
            sold=Sum("qty"),
            value=Sum(F("line_total") - F("line_discount") - F("sale_discount_share")),
        )
    )

    def top(*order: str) -> list[TopProduct]:
        return [
            TopProduct(
                product=r["product"],
                sku=r["sku"],
                name=r["name"],
                unit_code=r["unit"],
                qty=r["sold"],
                value=r["value"],
            )
            for r in rows.order_by(*order, "name", "product")[:TOP_N]
        ]

    return top("-sold", "-value"), top("-value", "-sold")


@dataclass(frozen=True)
class Dashboard:
    date: dt.date
    totals: SalesTotals
    payment_mix: list[MethodTotal]
    top_by_qty: list[TopProduct]
    top_by_value: list[TopProduct]
    low_stock_count: int


def dashboard(day: dt.date) -> Dashboard:
    """`day`'s figures for the whole store, the same as the daily summary of that day."""
    f = SalesFilter(day, day)
    by_qty, by_value = _top_products(f)
    return Dashboard(
        date=day,
        totals=sales_totals(f),
        payment_mix=payment_summary(f),
        top_by_qty=by_qty,
        top_by_value=by_value,
        low_stock_count=low_stock().count(),
    )


@dataclass(frozen=True)
class ChecklistItem:
    key: str
    title: str
    done: bool
    missing: list[str]  # what is still to do, empty when done


def _store_profile_missing() -> list[str]:
    store = Store.load()
    required = {
        "legal_name": "Legal name",
        "address": "Address",
        "phone": "Phone",
        "tin": "TIN",
    }
    if store.vat_registered:
        required["vrn"] = "VRN"
    return [label for field, label in required.items() if not getattr(store, field).strip()]


def _tax_rates_missing(on: dt.date) -> list[str]:
    jurisdiction = Store.load().jurisdiction
    missing = []
    for category in TaxCategory:
        try:
            rate_for(category.value, jurisdiction, on)
        except NoTaxRateError:
            missing.append(f"{category.label} rate in effect today")
    return missing


def setup_checklist(today: dt.date) -> list[ChecklistItem]:
    """The steps to finish before the store goes live, in the order to do them."""

    def item(key: str, title: str, missing: list[str]) -> ChecklistItem:
        return ChecklistItem(key=key, title=title, done=not missing, missing=missing)

    def need(ok: bool, what: str) -> list[str]:
        return [] if ok else [what]

    return [
        item("store_profile", "Store profile", _store_profile_missing()),
        item("tax_rates", "Tax rates", _tax_rates_missing(today)),
        item(
            "payment_methods",
            "Payment methods",
            need(PaymentMethod.objects.filter(is_active=True).exists(), "An active method"),
        ),
        item(
            "products",
            "Products",
            need(Product.objects.filter(is_active=True).exists(), "At least one active product"),
        ),
        item(
            "users",
            "Users",
            need(
                User.objects.filter(is_active=True).exclude(role=Role.OWNER).exists(),
                "At least one active user besides the owner",
            ),
        ),
        item(
            "registers",
            "Registers",
            need(Register.objects.filter(is_active=True).exists(), "At least one active till"),
        ),
    ]
