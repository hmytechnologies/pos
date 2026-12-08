"""Money arithmetic for quotes and sales (D6). Pure functions: no database access.

Line totals round half-up to whole TZS. VAT is taken out of the VAT-inclusive total
of each tax category once, `gross × rate / (100 + rate)`, rounded half-up to 2 dp.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from apps.tax.models import TaxCategory

CENT = Decimal("0.01")
SHILLING = Decimal("1")
ZERO = Decimal("0.00")
HUNDRED = Decimal(100)

_CATEGORY_ORDER = {c: i for i, c in enumerate(TaxCategory.values)}


def line_total(qty: Decimal, unit_price: Decimal) -> Decimal:
    """qty × unit price, rounded half-up to whole TZS, carried with 2 dp."""
    return (qty * unit_price).quantize(SHILLING, ROUND_HALF_UP).quantize(CENT)


def vat_in(gross: Decimal, rate: Decimal) -> Decimal:
    """VAT contained in the VAT-inclusive `gross` at `rate` percent, half-up to 2 dp."""
    if rate == 0:
        return ZERO
    return (gross * rate / (HUNDRED + rate)).quantize(CENT, ROUND_HALF_UP)


@dataclass(frozen=True)
class TaxedAmount:
    """A line's VAT-inclusive total after discounts, with its category and rate."""

    tax_category: str
    rate: Decimal
    amount: Decimal


@dataclass(frozen=True)
class VatGroup:
    tax_category: str
    rate: Decimal
    gross: Decimal
    vat: Decimal


@dataclass(frozen=True)
class Totals:
    subtotal: Decimal
    discount_total: Decimal
    vat: list[VatGroup]
    vat_total: Decimal
    total: Decimal


def totals(lines: Iterable[TaxedAmount]) -> Totals:
    """Sum the lines and extract VAT once per (category, rate).

    Discounts arrive in M9; until then `discount_total` is zero and the total due is
    the subtotal.
    """
    groups: dict[tuple[str, Decimal], Decimal] = {}
    for line in lines:
        key = (line.tax_category, line.rate)
        groups[key] = groups.get(key, ZERO) + line.amount
    vat = [
        VatGroup(tax_category=cat, rate=rate, gross=gross, vat=vat_in(gross, rate))
        for (cat, rate), gross in sorted(
            groups.items(), key=lambda kv: (_CATEGORY_ORDER.get(kv[0][0], 99), kv[0][1])
        )
    ]
    total = sum((g.gross for g in vat), ZERO)
    return Totals(
        subtotal=total,
        discount_total=ZERO,
        vat=vat,
        vat_total=sum((g.vat for g in vat), ZERO),
        total=total,
    )
