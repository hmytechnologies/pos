"""D6 money rules, checked against exact rational arithmetic."""

import math
from decimal import Decimal
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from apps.sales.pricing import TaxedAmount, line_total, totals, vat_in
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
