"""D6 money rules, checked against exact rational arithmetic."""

import math
from decimal import Decimal
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from apps.sales.pricing import (
    DiscountKind,
    TaxedAmount,
    discount_amount,
    discount_pct,
    line_total,
    spread,
    stacked_pct,
    totals,
    vat_in,
)
from apps.tax.models import TaxCategory

D = Decimal


def half_up(x: Fraction, places: int) -> Decimal:
    """Exact half-up rounding of a non-negative rational."""
    scale = 10**places
    return Decimal(int(math.floor(x * scale + Fraction(1, 2)))) / Decimal(scale)


@pytest.mark.parametrize(
    ("qty", "price", "expected"),
    [
        ("2", "1150", "2300.00"),
        ("0.355", "4500", "1598.00"),  # 1,597.50 rounds half-up to whole TZS
        ("0.5", "1", "1.00"),  # half-up, not banker's rounding
        ("2.5", "1", "3.00"),
        ("1.499", "1", "1.00"),
        ("3", "0", "0.00"),
    ],
)
def test_line_total_rounds_half_up_to_whole_tzs(qty, price, expected):
    assert line_total(D(qty), D(price)) == D(expected)
    assert str(line_total(D(qty), D(price))) == expected


@pytest.mark.parametrize(
    ("gross", "rate", "expected"),
    [
        ("2300.00", "15", "300.00"),  # spec example, Zanzibar standard
        ("1000.00", "18", "152.54"),
        ("1.00", "15", "0.13"),
        ("5000.00", "0", "0.00"),
    ],
)
def test_vat_extracted_from_inclusive_gross(gross, rate, expected):
    assert vat_in(D(gross), D(rate)) == D(expected)


def test_mixed_cart_has_vat_only_on_standard():
    t = totals(
        [
            TaxedAmount(TaxCategory.EXEMPT, D("0"), D("700.00")),
            TaxedAmount(TaxCategory.STANDARD, D("15"), D("1150.00")),
            TaxedAmount(TaxCategory.ZERO_RATED, D("0"), D("500.00")),
            TaxedAmount(TaxCategory.STANDARD, D("15"), D("1150.00")),
        ]
    )
    assert [(g.tax_category, g.gross, g.vat) for g in t.vat] == [
        ("standard", D("2300.00"), D("300.00")),
        ("zero_rated", D("500.00"), D("0.00")),
        ("exempt", D("700.00"), D("0.00")),
    ]
    assert t.total == t.subtotal == D("3500.00")
    assert t.vat_total == D("300.00")


def test_vat_is_taken_once_per_category_not_per_line():
    # Per line, 3 × round(3.00 × 18/118 = 0.4576) = 1.38; per category, round(1.3729) = 1.37.
    t = totals([TaxedAmount(TaxCategory.SPECIAL, D("18"), D("3.00"))] * 3)
    assert t.vat_total == D("1.37")


def test_empty_cart_is_all_zero():
    t = totals([])
    assert (t.subtotal, t.discount_total, t.vat_total, t.total, t.vat) == (
        D("0.00"),
        D("0.00"),
        D("0.00"),
        D("0.00"),
        [],
    )


qtys = st.decimals(min_value=D("0.001"), max_value=D("10000"), places=3)
prices = st.decimals(min_value=D("0"), max_value=D("10000000"), places=2)
rates = st.decimals(min_value=D("0"), max_value=D("100"), places=4)
categories = st.sampled_from(TaxCategory.values)


@given(qty=qtys, price=prices)
def test_line_total_property(qty, price):
    assert line_total(qty, price) == half_up(Fraction(qty) * Fraction(price), 0)


@given(
    lines=st.lists(st.tuples(qtys, prices, categories), max_size=40),
    rate_by_category=st.fixed_dictionaries({c: rates for c in TaxCategory.values}),
)
def test_totals_property(lines, rate_by_category):
    amounts = [
        TaxedAmount(cat, rate_by_category[cat], line_total(qty, price)) for qty, price, cat in lines
    ]
    t = totals(amounts)

    # total = Σ line totals − discounts
    assert t.total == sum((a.amount for a in amounts), D(0)) - t.discount_total
    assert t.subtotal - t.discount_total == t.total
    # one group per category present, each holding exactly its lines
    assert sorted(g.tax_category for g in t.vat) == sorted({a.tax_category for a in amounts})
    for g in t.vat:
        assert g.gross == sum((a.amount for a in amounts if a.tax_category == g.tax_category), D(0))
        # VAT per category = round(gross × r / (100 + r), 2), half-up, exactly
        r = Fraction(g.rate)
        assert g.vat == half_up(Fraction(g.gross) * r / (100 + r), 2)
        assert D(0) <= g.vat <= g.gross
        if g.rate == 0:
            assert g.vat == 0
    assert t.vat_total == sum((g.vat for g in t.vat), D(0))


@pytest.mark.parametrize(
    ("base", "kind", "value", "expected"),
    [
        ("10000.00", DiscountKind.PERCENT, "10", "1000.00"),
        ("1005.00", DiscountKind.PERCENT, "10", "101.00"),  # 100.50 rounds half-up
        ("1004.00", DiscountKind.PERCENT, "10", "100.00"),
        ("999.00", DiscountKind.PERCENT, "100", "999.00"),
        ("5000.00", DiscountKind.AMOUNT, "300", "300.00"),
    ],
)
def test_discount_amount_is_whole_tzs(base, kind, value, expected):
    assert discount_amount(D(base), kind, D(value)) == D(expected)


def test_discount_pct_is_exact_before_rounding():
    assert discount_pct(D("1005"), DiscountKind.PERCENT, D("10")) == 10
    assert discount_pct(D("3000"), DiscountKind.AMOUNT, D("1000")) == Fraction(100, 3)
    assert stacked_pct(Fraction(10), Fraction(10)) == 19


@pytest.mark.parametrize(
    ("discount", "amounts", "expected"),
    [
        ("1000", ["6000", "3000", "1000"], ["600", "300", "100"]),  # exact
        ("100", ["1000", "1000", "1000"], ["34", "33", "33"]),  # leftover to the first tie
        ("2", ["1", "1", "1"], ["1", "1", "0"]),  # never more than a line's amount
        ("10", ["0", "5", "5"], ["0", "5", "5"]),
        ("0", ["100", "200"], ["0", "0"]),
        ("7", ["1", "10", "3"], ["0", "6", "1"]),  # floors 0, 5, 1; leftover 1 → largest
    ],
)
def test_spread_pro_rata_in_whole_tzs(discount, amounts, expected):
    shares = spread(D(discount), [D(a) for a in amounts])
    assert shares == [D(e).quantize(D("0.01")) for e in expected]


def test_totals_take_vat_from_discounted_amounts():
    t = totals(
        [
            TaxedAmount(TaxCategory.STANDARD, D("15"), D("2300.00"), D("230.00")),
            TaxedAmount(TaxCategory.EXEMPT, D("0"), D("700.00"), D("70.00")),
        ]
    )
    assert (t.subtotal, t.discount_total, t.total) == (D("3000.00"), D("300.00"), D("2700.00"))
    assert [(g.tax_category, g.gross, g.vat) for g in t.vat] == [
        ("standard", D("2070.00"), D("270.00")),
        ("exempt", D("630.00"), D("0.00")),
    ]


whole = st.integers(min_value=0, max_value=10**9).map(lambda n: D(n).quantize(D("0.01")))


@given(amounts=st.lists(whole, max_size=40), data=st.data())
def test_spread_property(amounts, data):
    total = int(sum(amounts, D(0)))
    discount = D(data.draw(st.integers(min_value=0, max_value=total)))
    shares = spread(discount, amounts)
    assert sum(shares, D(0)) == discount
    for share, amount in zip(shares, amounts, strict=True):
        assert D(0) <= share <= amount
        assert share == share.to_integral_value()
        # pro rata: within one shilling of the exact share
        if total:
            assert abs(Fraction(share) - Fraction(discount) * Fraction(amount) / total) < 1


@given(
    lines=st.lists(st.tuples(whole, st.integers(0, 100), categories), max_size=40),
    rate_by_category=st.fixed_dictionaries({c: rates for c in TaxCategory.values}),
)
def test_totals_with_discounts_property(lines, rate_by_category):
    amounts = [
        TaxedAmount(cat, rate_by_category[cat], gross, discount_amount(gross, "percent", D(pct)))
        for gross, pct, cat in lines
    ]
    t = totals(amounts)
    # total = Σ line totals − discounts; VAT from the discounted category totals
    assert t.discount_total == sum((a.discount for a in amounts), D(0))
    assert t.total == sum((a.amount for a in amounts), D(0)) - t.discount_total
    for g in t.vat:
        net = sum(
            (a.amount - a.discount for a in amounts if a.tax_category == g.tax_category), D(0)
        )
        assert g.gross == net
        r = Fraction(g.rate)
        assert g.vat == half_up(Fraction(net) * r / (100 + r), 2)
