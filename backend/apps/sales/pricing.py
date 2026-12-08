"""Money arithmetic for quotes and sales (D6). Pure functions: no database access.

Line totals and discounts are whole TZS; percentages round half-up. A sale discount
is spread over the lines pro rata. VAT is taken out of the VAT-inclusive, discounted
total of each tax category once, `gross × rate / (100 + rate)`, half-up to 2 dp.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from django.db import models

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


class DiscountKind(models.TextChoices):
    PERCENT = "percent", "Percent"
    AMOUNT = "amount", "Amount (TZS)"


def is_whole_tzs(amount: Decimal) -> bool:
    return amount == amount.to_integral_value()


def discount_amount(base: Decimal, kind: str, value: Decimal) -> Decimal:
    """The TZS a discount takes off `base`: a percentage rounds half-up to whole TZS;
    an amount is taken as given (callers check it is whole and not above `base`)."""
    if kind == DiscountKind.PERCENT:
        return (base * value / HUNDRED).quantize(SHILLING, ROUND_HALF_UP).quantize(CENT)
    return value.quantize(CENT)


def discount_pct(base: Decimal, kind: str, value: Decimal) -> Fraction:
    """The discount as an exact percentage of `base`, before any rounding. Limits are
    checked against this, so a 10% discount is 10% even if its TZS amount rounded up."""
    if kind == DiscountKind.PERCENT:
        return Fraction(value)
    if base <= 0:
        return Fraction(100) if value > 0 else Fraction(0)
    return Fraction(value) * 100 / Fraction(base)


def stacked_pct(first: Fraction, second: Fraction) -> Fraction:
    """Percentage off when `second` is taken off what is left after `first`."""
    return first + second - first * second / 100


def spread(discount: Decimal, amounts: Sequence[Decimal]) -> list[Decimal]:
    """Split a whole-TZS `discount` over whole-TZS `amounts` pro rata (D6).

    Each share is rounded down to a whole shilling; the shillings left over go one
    each to the largest amounts (the earlier line on a tie). No share exceeds its
    amount, and the shares add up to `discount` exactly.
    """
    whole = [int(a) for a in amounts]
    total = sum(whole)
    d = int(discount)
    assert is_whole_tzs(discount) and all(is_whole_tzs(a) for a in amounts)
    assert 0 <= d <= total, "the discount is more than the amounts"
    if d == 0:
        return [ZERO for _ in amounts]
    shares = [d * a // total for a in whole]
    leftover = d - sum(shares)
    for i in sorted(range(len(whole)), key=lambda i: (-whole[i], i))[:leftover]:
        shares[i] += 1
    return [Decimal(x).quantize(CENT) for x in shares]


@dataclass(frozen=True)
class TaxedAmount:
    """A line's VAT-inclusive total before discounts, the discounts taken off it, and
    its tax category and rate."""

    tax_category: str
    rate: Decimal
    amount: Decimal
    discount: Decimal = ZERO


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
    """Sum the lines and extract VAT once per (category, rate) from the discounted
    amounts. `subtotal` is before discounts; `total` = `subtotal` − `discount_total`."""
    groups: dict[tuple[str, Decimal], Decimal] = {}
    subtotal = discount_total = ZERO
    for line in lines:
        key = (line.tax_category, line.rate)
        groups[key] = groups.get(key, ZERO) + line.amount - line.discount
        subtotal += line.amount
        discount_total += line.discount
    vat = [
        VatGroup(tax_category=cat, rate=rate, gross=gross, vat=vat_in(gross, rate))
        for (cat, rate), gross in sorted(
            groups.items(), key=lambda kv: (_CATEGORY_ORDER.get(kv[0][0], 99), kv[0][1])
        )
    ]
    total = sum((g.gross for g in vat), ZERO)
    assert total == subtotal - discount_total
    return Totals(
        subtotal=subtotal,
        discount_total=discount_total,
        vat=vat,
        vat_total=sum((g.vat for g in vat), ZERO),
        total=total,
    )
